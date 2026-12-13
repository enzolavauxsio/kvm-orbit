"""Tests cibles unitaires et d'integration (dossiers temporaires et mocks uniquement)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from unittest.mock import patch

import pytest

REVIEW_DIR = Path(__file__).resolve().parent
if str(REVIEW_DIR) not in sys.path:
    sys.path.insert(0, str(REVIEW_DIR))

import deploy_to_vm as dvm  # noqa: E402
import remote_ops as rop  # noqa: E402


def _supports_real_symlinks() -> bool:
    """Detecte si l'hote courant autorise os.symlink (toujours vrai sous Ubuntu, parfois restreint sous Windows)."""
    tmp = Path(tempfile.mkdtemp(prefix="kvm_sym_chk_"))
    try:
        (tmp / "t").mkdir()
        os.symlink("t", tmp / "l", target_is_directory=True)
        return True
    except OSError:
        return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


HAS_REAL_SYMLINKS = _supports_real_symlinks()


class SimulatedLinkBackend:
    """Fallback uniquement sur poste Windows sans privilege SeCreateSymbolicLinkPrivilege.

    Sous Linux/Ubuntu, HAS_REAL_SYMLINKS=True garantit l'usage du vrai PosixLinkBackend.
    """

    def __init__(self, remote_root: Path | None = None) -> None:
        self.remote_root = remote_root
        self._links: dict[str, str] = {}

    def _norm(self, path: Path) -> str:
        return str(path.resolve()) if path.exists() else os.path.abspath(str(path))

    def atomic_symlink(self, target: str, link_path: Path, *, is_dir: bool = True) -> None:
        link_path.parent.mkdir(parents=True, exist_ok=True)
        self._links[self._norm(link_path)] = target
        if not link_path.exists():
            link_path.mkdir(parents=True, exist_ok=True) if is_dir else link_path.write_text("", encoding="utf-8")

    def is_link(self, path: Path) -> bool:
        return self._norm(path) in self._links

    def readlink(self, path: Path) -> str | None:
        return self._links.get(self._norm(path))

    def unlink(self, path: Path) -> None:
        self._links.pop(self._norm(path), None)
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)

    def after_current_switch(self, remote_dir: Path, release_id: str) -> None:
        rel_dir = remote_dir / "releases" / release_id
        for rel_str, _target, is_dir in rop.MANAGED_COMPAT_LINKS:
            src = rel_dir / rel_str
            dst = remote_dir / rel_str
            if not src.exists():
                continue
            if dst.is_dir():
                shutil.rmtree(dst)
            elif dst.exists():
                dst.unlink()
            dst.parent.mkdir(parents=True, exist_ok=True)
            if is_dir and src.is_dir():
                shutil.copytree(src, dst)
            elif src.is_file():
                shutil.copy2(src, dst)


def _make_link_backend(remote_root: Path | None = None):
    if HAS_REAL_SYMLINKS:
        return rop.PosixLinkBackend()
    return SimulatedLinkBackend(remote_root)


def _make_sample_project(
    root: Path,
    *,
    js_name: str = "index-TEST123.js",
    include_infra: bool = True,
    backend_version: str = "1.0.0",
) -> Path:
    (root / "backend" / "app" / "routers").mkdir(parents=True, exist_ok=True)
    (root / "backend" / "tests").mkdir(parents=True, exist_ok=True)
    (root / "backend" / "logs").mkdir(parents=True, exist_ok=True)
    (root / "backend" / ".venv" / "bin").mkdir(parents=True, exist_ok=True)
    (root / "backend" / "app" / "__pycache__").mkdir(parents=True, exist_ok=True)
    (root / "frontend" / "dist" / "assets").mkdir(parents=True, exist_ok=True)
    (root / "frontend" / "node_modules" / "react").mkdir(parents=True, exist_ok=True)

    (root / ".env").write_text(
        "KVM_SSH_HOST=192.0.2.55\nKVM_SSH_USER=tp\nKVM_SSH_PASSWORD=SuperSecretPass!\nJWT_SECRET_KEY=UltraSecretJwt999\n",
        encoding="utf-8",
    )
    (root / "backend" / "app" / "__init__.py").write_text("", encoding="utf-8")
    (root / "backend" / "app" / "main.py").write_text(f"VERSION = {backend_version!r}\n", encoding="utf-8")
    (root / "backend" / "app" / "routers" / "health.py").write_text("def ok(): return True\n", encoding="utf-8")
    (root / "backend" / "app" / "__pycache__" / "main.cpython-310.pyc").write_bytes(b"\x00\x01")
    (root / "backend" / "requirements.txt").write_text("fastapi>=0.115.0\n", encoding="utf-8")
    (root / "backend" / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n", encoding="utf-8")
    (root / "backend" / "tests" / "test_ok.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    (root / "backend" / "logs" / "kvm_orbit.log").write_text("old log line\n", encoding="utf-8")
    (root / "backend" / "kvm_manager.db").write_text("should-never-be-packaged", encoding="utf-8")

    (root / "frontend" / "package.json").write_text('{"name":"kvm-orbit-frontend"}\n', encoding="utf-8")
    (root / "frontend" / "package-lock.json").write_text('{"lockfileVersion":3}\n', encoding="utf-8")
    (root / "frontend" / "node_modules" / "react" / "index.js").write_text("module.exports = {};\n", encoding="utf-8")
    (root / "frontend" / "dist" / "index.html").write_text(
        f'<html><head><script src="/assets/{js_name}"></script>'
        '<link rel="stylesheet" href="/assets/index-TEST.css"></head><body><div id="root"></div></body></html>\n',
        encoding="utf-8",
    )
    (root / "frontend" / "dist" / "assets" / js_name).write_text("console.log('kvm-orbit');\n", encoding="utf-8")
    (root / "frontend" / "dist" / "assets" / "index-TEST.css").write_text("body{}\n", encoding="utf-8")
    (root / "frontend" / "tsconfig.tsbuildinfo").write_text("{}", encoding="utf-8")

    if include_infra:
        (root / "backend" / "app" / "infrastructure").mkdir(parents=True, exist_ok=True)
        (root / "backend" / "host").mkdir(parents=True, exist_ok=True)
        (root / "frontend" / "src" / "infrastructure").mkdir(parents=True, exist_ok=True)
        (root / "backend" / "app" / "infrastructure" / "__init__.py").write_text("", encoding="utf-8")
        (root / "backend" / "app" / "infrastructure" / "application.py").write_text("app = object()\n", encoding="utf-8")
        (root / "backend" / "host" / "kvm-orbit-network").write_text("#!/usr/bin/python3\nprint('ok')\n", encoding="utf-8")
        (root / "frontend" / "src" / "infrastructure" / "workspace.js").write_text("console.log('infra');\n", encoding="utf-8")
        (root / "frontend" / "src" / "infrastructure" / "workspace.css").write_text(".infra{}\n", encoding="utf-8")

    return root


def _make_venv_runner(*, fail_pip: bool = False, fail_libvirt: bool = False, fail_uvicorn: bool = False):
    """Simule python -m venv, pip install et verification libvirt dans un dossier temporaire."""

    def runner(cmd: list[str], **kwargs):
        joined = " ".join(str(x) for x in cmd)
        if "-m" in cmd and "venv" in cmd:
            venv_dir = Path(cmd[-1])
            bin_dir = venv_dir / ("Scripts" if os.name == "nt" else "bin")
            bin_dir.mkdir(parents=True, exist_ok=True)
            suf = ".exe" if os.name == "nt" else ""
            for exe in (f"python{suf}", f"pip{suf}", f"uvicorn{suf}"):
                (bin_dir / exe).write_text("#!/bin/sh\n", encoding="utf-8")
            (venv_dir / "pyvenv.cfg").write_text("include-system-site-packages = true\n", encoding="utf-8")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if "install" in cmd and "-r" in cmd:
            if fail_pip:
                return subprocess.CompletedProcess(cmd, 1, "", "ERROR: Could not find a version for brokenpkg")
            return subprocess.CompletedProcess(cmd, 0, "Successfully installed deps\n", "")
        if len(cmd) >= 3 and cmd[1] == "-c":
            if fail_libvirt:
                return subprocess.CompletedProcess(cmd, 1, "", "ModuleNotFoundError: No module named 'libvirt'")
            return subprocess.CompletedProcess(
                cmd,
                0,
                json.dumps({"libvirt_version": 8000000, "uvicorn": "0.32.0"}) + "\n",
                "",
            )
        if "--version" in cmd and "uvicorn" in joined:
            if fail_uvicorn:
                return subprocess.CompletedProcess(cmd, 1, "", "uvicorn crashed")
            return subprocess.CompletedProcess(cmd, 0, "Running uvicorn 0.32.0\n", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    return runner


def _make_system_runner(
    *,
    fail_visudo: bool = False,
    fail_pre_nginx: bool = False,
    fail_live_nginx: bool = False,
    fail_reload: bool = False,
):
    """Simule visudo, nginx -t et systemctl sur dossiers temporaires."""
    calls: list[list[str]] = []
    state = {"live_nginx_failed_once": False}

    def runner(cmd: list[str], **kwargs):
        calls.append([str(c) for c in cmd])
        prog = Path(str(cmd[0])).name
        if prog == "visudo":
            if fail_visudo:
                return subprocess.CompletedProcess(cmd, 1, "", "syntax error near line 1")
            return subprocess.CompletedProcess(cmd, 0, "parsed OK\n", "")
        if prog == "nginx":
            if "-c" in cmd and fail_pre_nginx:
                return subprocess.CompletedProcess(cmd, 1, "", "nginx: [emerg] unknown directive")
            if "-c" not in cmd and fail_live_nginx and not state["live_nginx_failed_once"]:
                state["live_nginx_failed_once"] = True
                return subprocess.CompletedProcess(cmd, 1, "", "nginx: configuration file test failed")
            return subprocess.CompletedProcess(cmd, 0, "syntax is ok\n", "")
        if prog == "systemctl":
            if "reload-or-restart" in cmd and fail_reload:
                return subprocess.CompletedProcess(cmd, 1, "", "Job for nginx.service failed")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    return runner, calls


def _make_sys_paths(base: Path) -> rop.SystemPaths:
    return rop.SystemPaths(
        kvm_orbit_service=base / "etc" / "systemd" / "system" / "kvm-orbit.service",
        kvm_orbit_dropin=base / "etc" / "systemd" / "system" / "kvm-orbit.service.d" / "infrastructure.conf",
        forwarding_service=base / "etc" / "systemd" / "system" / "kvm-orbit-forwarding.service",
        nginx_available=base / "etc" / "nginx" / "sites-available" / "kvm-orbit",
        nginx_enabled=base / "etc" / "nginx" / "sites-enabled" / "kvm-orbit",
        nginx_default_enabled=base / "etc" / "nginx" / "sites-enabled" / "default",
        sudoers_file=base / "etc" / "sudoers.d" / "kvm-orbit-network",
        network_helper=base / "usr" / "local" / "sbin" / "kvm-orbit-network",
    )


def _seed_server_release(remote_dir: Path, release_id: str, version: str, js_asset: str, lb) -> Path:
    """Initialise un environnement serveur actif complet avec release V1 + DB + .env + logs."""
    src = _make_sample_project(remote_dir.parent / f"_seed_{release_id}", js_name=js_asset, backend_version=version)
    tar_bytes, _info = dvm.create_release_archive(src, release_id=release_id)
    tar_file = remote_dir.parent / f"{release_id}.tar.gz"
    tar_file.write_bytes(tar_bytes)
    (remote_dir / "backend").mkdir(parents=True, exist_ok=True)
    (remote_dir / "backend" / "logs").mkdir(parents=True, exist_ok=True)
    if not (remote_dir / ".env").exists():
        (remote_dir / ".env").write_text("JWT_SECRET_KEY=server-real-secret\n", encoding="utf-8")
    if not (remote_dir / "backend" / "logs" / "kvm_orbit.log").exists():
        (remote_dir / "backend" / "logs" / "kvm_orbit.log").write_text("keep-me\n", encoding="utf-8")

    rop.prepare_release(
        tar_path=tar_file,
        staged_dir=remote_dir / ".staging" / release_id,
        remote_dir=remote_dir,
        release_id=release_id,
        runner=_make_venv_runner(),
        link_backend=lb,
    )
    rop.activate_release(remote_dir=remote_dir, release_id=release_id, link_backend=lb)
    return remote_dir


class _MockRemoteServerSSH:
    """Pont SSH mocke executant le vrai remote_ops sur tmp_path sans toucher aucun hote reel."""

    def __init__(
        self,
        tmp_root: Path,
        remote_dir: Path,
        sys_paths: rop.SystemPaths,
        *,
        sha_override: str | None = None,
        fail_pip: bool = False,
        fail_libvirt: bool = False,
        fail_service_restart: bool = False,
        fail_live_nginx: bool = False,
        fail_rollback_action: bool = False,
    ) -> None:
        self.tmp_root = tmp_root
        self.remote_dir = remote_dir
        self.sys_paths = sys_paths
        self.lb = _make_link_backend(remote_dir)
        self.sha_override = sha_override
        self.fail_pip = fail_pip
        self.fail_libvirt = fail_libvirt
        self.fail_service_restart = fail_service_restart
        self.fail_live_nginx = fail_live_nginx
        self.fail_rollback_action = fail_rollback_action
        self.tmp_files: dict[str, Path] = {}
        self.sudo_calls: list[str] = []
        self.exec_calls: list[str] = []
        self.closed = False

    def connect(self) -> None:
        return None

    def close(self) -> None:
        self.closed = True

    def _map_tmp(self, remote_path: str) -> Path:
        if remote_path not in self.tmp_files:
            local = self.tmp_root / "mock_tmp" / Path(remote_path).name
            local.parent.mkdir(parents=True, exist_ok=True)
            self.tmp_files[remote_path] = local
        return self.tmp_files[remote_path]

    def put_bytes(self, data: bytes, remote_path: str) -> None:
        p = self._map_tmp(remote_path)
        p.write_bytes(data)

    def _run_remote_ops(self, tokens: list[str]) -> dvm.CommandResult:
        # Tokens : ['python3', '/tmp/kvm-orbit-remote-ops-...', '--action', '<act>', ...]
        ap = argparse_for_dispatch()
        args = ap.parse_args(tokens[2:])
        try:
            if args.action == "acquire-lock":
                out = rop.acquire_deploy_lock(
                    Path(args.remote_dir),
                    lock_id=args.lock_id,
                    release_id=args.release_id,
                    mode=args.mode,
                    ttl_seconds=args.ttl_seconds,
                    force_unlock=args.force_unlock,
                )
            elif args.action == "release-lock":
                out = {"released": rop.release_deploy_lock(Path(args.remote_dir), lock_id=args.lock_id)}
            elif args.action == "prepare":
                tpath = self._map_tmp(args.tar_path)
                out = rop.prepare_release(
                    tar_path=tpath,
                    staged_dir=Path(args.staging_dir) / args.release_id,
                    remote_dir=Path(args.remote_dir),
                    release_id=args.release_id,
                    preserve_remote_infra=args.preserve_remote_infra,
                    keep_releases=args.keep_releases,
                    runner=_make_venv_runner(fail_pip=self.fail_pip, fail_libvirt=self.fail_libvirt),
                    link_backend=self.lb,
                )
            elif args.action == "activate":
                out = rop.activate_release(
                    remote_dir=Path(args.remote_dir),
                    release_id=args.release_id,
                    link_backend=self.lb,
                )
            elif args.action == "rollback":
                if self.fail_rollback_action:
                    raise rop.RemoteOpError("Echec simule du rollback applicatif")
                out = rop.rollback_release(
                    remote_dir=Path(args.remote_dir),
                    target_release_id=args.target_release_id,
                    link_backend=self.lb,
                )
            elif args.action == "prune":
                out = {"removed": rop.prune_old_releases(Path(args.remote_dir), keep_releases=args.keep_releases, link_backend=self.lb)}
            elif args.action == "apply-system":
                payload = json.loads(self._map_tmp(args.system_payload_json).read_text(encoding="utf-8"))
                helper = Path(args.helper_source_path) if args.helper_source_path and Path(args.helper_source_path).is_file() else None
                sys_runner, _ = _make_system_runner(fail_live_nginx=self.fail_live_nginx)
                out = rop.stage_validate_and_apply_system_changes(
                    remote_dir=Path(args.remote_dir),
                    release_id=args.release_id,
                    rendered_templates=payload,
                    helper_source_path=helper,
                    paths=self.sys_paths,
                    runner=sys_runner,
                    link_backend=self.lb,
                )
            elif args.action == "rollback-system":
                sys_runner, _ = _make_system_runner()
                out = rop.rollback_system_changes(
                    Path(args.backup_dir),
                    paths=self.sys_paths,
                    runner=sys_runner,
                    link_backend=self.lb,
                )
            else:
                return dvm.CommandResult(1, "", f"action inconnue: {args.action}")
            return dvm.CommandResult(0, json.dumps(out) + "\n", "")
        except rop.RemoteOpError as exc:
            return dvm.CommandResult(exc.exit_code, "", str(exc))

    def exec_cmd(self, command: str, *, timeout: int = 60, stdin_data: str | None = None) -> dvm.CommandResult:
        self.exec_calls.append(command)
        if "kvm-orbit-remote-ops-" in command and command.startswith("python3 "):
            return self._run_remote_ops(shlex.split(command))
        if command.startswith("df -Pm"):
            return dvm.CommandResult(0, "4096\n", "")
        if command.startswith("test -f ") and "/.env" in command:
            return dvm.CommandResult(0 if (self.remote_dir / ".env").is_file() else 1, "", "")
        if command.startswith("sha256sum "):
            if self.sha_override is not None:
                return dvm.CommandResult(0, self.sha_override + "\n", "")
            tar_token = shlex.split(command.split("|")[0])[1]
            return dvm.CommandResult(0, dvm._sha256_bytes(self._map_tmp(tar_token).read_bytes()) + "\n", "")
        if command.startswith("rm -f "):
            for tok in shlex.split(command)[2:]:
                if tok in self.tmp_files:
                    self.tmp_files[tok].unlink(missing_ok=True)
            return dvm.CommandResult(0, "", "")
        if command.startswith("systemctl cat "):
            return dvm.CommandResult(0, "ExecStart=/path/uvicorn app.infrastructure.application:app\n", "")
        if command.startswith("systemctl is-active"):
            return dvm.CommandResult(0, "active\nactive\n", "")
        if command == "python3 -" and stdin_data and "/api/v1/health" in stdin_data:
            active_id = rop._read_current_release_id(self.remote_dir, self.lb) or ""
            meta = json.loads((self.remote_dir / "release-meta.json").read_text(encoding="utf-8"))
            js_asset = meta.get("main_js_asset", "assets/index-TEST123.js")
            payload = {
                "health_code": 200,
                "health_body": json.dumps({"status": "ok", "release": active_id}),
                "index_code": 200,
                "index_body": f'<script src="/{js_asset}"></script><script src="/infrastructure-assets/workspace.js"></script>',
                "workspace_code": 200,
            }
            return dvm.CommandResult(0, json.dumps(payload) + "\n", "")
        return dvm.CommandResult(0, "", "")

    def sudo_cmd(self, command: str, *, timeout: int = 60) -> dvm.CommandResult:
        self.sudo_calls.append(command)
        if "kvm-orbit-remote-ops-" in command and command.startswith("python3 "):
            return self._run_remote_ops(shlex.split(command))
        if "systemctl restart kvm-orbit.service" in command:
            if self.fail_service_restart and not getattr(self, "_restarted_once", False):
                self._restarted_once = True
                return dvm.CommandResult(1, "", "systemd start-limit-hit: uvicorn exited with code 1")
            return dvm.CommandResult(0, "", "")
        return dvm.CommandResult(0, "", "")


def argparse_for_dispatch():
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--action", required=True)
    p.add_argument("--remote-dir", default="")
    p.add_argument("--staging-dir", default="")
    p.add_argument("--tar-path", default="")
    p.add_argument("--release-id", default="")
    p.add_argument("--target-release-id", default="")
    p.add_argument("--lock-id", default="")
    p.add_argument("--mode", default="update")
    p.add_argument("--ttl-seconds", type=int, default=1800)
    p.add_argument("--force-unlock", action="store_true")
    p.add_argument("--keep-releases", type=int, default=3)
    p.add_argument("--preserve-remote-infra", action="store_true")
    p.add_argument("--pip-find-links", default="")
    p.add_argument("--pip-no-index", action="store_true")
    p.add_argument("--system-payload-json", default="")
    p.add_argument("--helper-source-path", default="")
    p.add_argument("--backup-dir", default="")
    return p


# --- LES 14 TESTS CIBLES ---


def test_secret_masking_and_dry_run_redacts_credentials(tmp_path: Path, capsys):
    project = _make_sample_project(tmp_path / "proj")
    assert dvm.mask_secret("") == "<non defini>"
    assert dvm.mask_secret("FakeTestSecret99") == "Fa***99 (longueur=16)"
    assert "SuperSecretPass!" not in dvm.redact_text("pw=SuperSecretPass!", ["SuperSecretPass!"])

    with patch.object(dvm, "SSHRemoteClient") as ssh_cls:
        rc = dvm.main(["update", "--dry-run", "--project-root", str(project), "--support-dir", str(REVIEW_DIR / "support")])
        assert rc == 0
        ssh_cls.assert_not_called()

    out = capsys.readouterr().out
    assert "SIMULATION DEPLOIEMENT KVM ORBIT" in out
    assert "SuperSecretPass!" not in out
    assert "UltraSecretJwt999" not in out
    assert "bascule symlink current" in out
    assert "app.infrastructure.application:app" in out


def test_release_archive_contents_manifest_and_exclusions(tmp_path: Path):
    project = _make_sample_project(tmp_path / "proj")
    tar_bytes, info = dvm.create_release_archive(project, release_id="rel-001")
    assert info.includes_infrastructure is True
    assert info.main_js_asset == "assets/index-TEST123.js"

    tar_file = tmp_path / "pkg.tar.gz"
    tar_file.write_bytes(tar_bytes)
    extract_dir = tmp_path / "extracted"
    extract_dir.mkdir()
    rop.safe_extract_tar(tar_file, extract_dir)

    with tarfile.open(tar_file, "r:gz") as tf:
        names = set(tf.getnames())

    assert "backend/app/main.py" in names
    assert "backend/app/infrastructure/application.py" in names
    assert "backend/host/kvm-orbit-network" in names
    assert "frontend/dist/index.html" in names
    assert "frontend/src/infrastructure/workspace.js" in names
    assert "MANIFEST.sha256" in names
    for forbidden in names:
        assert "node_modules" not in forbidden
        assert "__pycache__" not in forbidden
        assert not forbidden.endswith((".env", ".db", ".log", ".tsbuildinfo"))

    assert rop.verify_manifest_and_syntax(extract_dir) == info.file_count


def test_missing_infrastructure_aborts_unless_explicit_flag(tmp_path: Path):
    project = _make_sample_project(tmp_path / "proj", include_infra=False)
    with pytest.raises(dvm.PackageIntegrityError):
        dvm.create_release_archive(project)
    tar_bytes, info = dvm.create_release_archive(project, allow_preserve_remote_infra=True)
    assert len(tar_bytes) > 0 and info.includes_infrastructure is False


def test_frontend_build_failure_aborts_before_ssh(tmp_path: Path, monkeypatch):
    project = _make_sample_project(tmp_path / "proj")
    monkeypatch.setattr(dvm, "resolve_npm_executable", lambda: "npm")

    def failing_runner(cmd, **kwargs):
        if "build" in cmd:
            return subprocess.CompletedProcess(cmd, 1, "", "TS2304: Broken component")
        return subprocess.CompletedProcess(cmd, 0, "ok", "")

    with patch("subprocess.run", side_effect=failing_runner):
        with patch.object(dvm, "SSHRemoteClient") as ssh_cls:
            rc = dvm.main(["update", "--project-root", str(project), "--support-dir", str(REVIEW_DIR / "support")])
            assert rc == dvm.EXIT_FRONTEND_BUILD_ERROR
            ssh_cls.assert_not_called()


def test_incomplete_transfer_sha256_mismatch_aborts_cleanly(tmp_path: Path):
    project = _make_sample_project(tmp_path / "proj")
    remote_dir = tmp_path / "srv"
    lb = _make_link_backend(remote_dir)
    _seed_server_release(remote_dir, "rel-v1", "1.0.0", "index-V1.js", lb)
    ssh = _MockRemoteServerSSH(tmp_path, remote_dir, _make_sys_paths(tmp_path), sha_override="0000badsha")

    with patch.object(dvm, "SSHRemoteClient", return_value=ssh):
        rc = dvm.main(
            [
                "update",
                "--project-root",
                str(project),
                "--support-dir",
                str(REVIEW_DIR / "support"),
                "--remote-dir",
                str(remote_dir),
                "--skip-frontend-build",
                "--skip-frontend-tests",
            ]
        )
    assert rc == dvm.EXIT_TRANSFER_ERROR
    assert "1.0.0" in (remote_dir / "backend" / "app" / "main.py").read_text(encoding="utf-8")
    assert not (remote_dir / ".deploy.lock").exists()


def test_backend_dependency_install_failure_keeps_active_release(tmp_path: Path):
    project = _make_sample_project(tmp_path / "proj", backend_version="2.0.0", js_name="index-V2.js")
    remote_dir = tmp_path / "srv"
    lb = _make_link_backend(remote_dir)
    _seed_server_release(remote_dir, "rel-v1", "1.0.0", "index-V1.js", lb)

    for fail_kwargs in ({"fail_pip": True}, {"fail_libvirt": True}):
        ssh = _MockRemoteServerSSH(tmp_path, remote_dir, _make_sys_paths(tmp_path), **fail_kwargs)
        with patch.object(dvm, "SSHRemoteClient", return_value=ssh):
            rc = dvm.main(
                [
                    "update",
                    "--project-root",
                    str(project),
                    "--support-dir",
                    str(REVIEW_DIR / "support"),
                    "--remote-dir",
                    str(remote_dir),
                    "--skip-frontend-build",
                    "--skip-frontend-tests",
                ]
            )
        assert rc == dvm.EXIT_DEPENDENCY_ERROR
        assert "1.0.0" in (remote_dir / "backend" / "app" / "main.py").read_text(encoding="utf-8")
        assert lb.readlink(remote_dir / "current") == "releases/rel-v1"
        assert [d.name for d in (remote_dir / "releases").iterdir() if d.is_dir()] == ["rel-v1"]
        assert not (remote_dir / ".deploy.lock").exists()


def test_backend_per_release_venv_and_libvirt_verification(tmp_path: Path):
    project = _make_sample_project(tmp_path / "proj", backend_version="2.0.0", js_name="index-V2.js")
    tar_bytes, info = dvm.create_release_archive(project, release_id="rel-venv-2")
    tar_file = tmp_path / "pkg.tar.gz"
    tar_file.write_bytes(tar_bytes)
    remote_dir = tmp_path / "srv"
    lb = _make_link_backend(remote_dir)

    seen_cmds: list[list[str]] = []
    base_runner = _make_venv_runner()

    def spy_runner(cmd, **kwargs):
        seen_cmds.append([str(c) for c in cmd])
        return base_runner(cmd, **kwargs)

    prep = rop.prepare_release(
        tar_path=tar_file,
        staged_dir=remote_dir / ".staging" / "rel-venv-2",
        remote_dir=remote_dir,
        release_id="rel-venv-2",
        runner=spy_runner,
        link_backend=lb,
    )
    assert Path(prep["venv_info"]["venv_dir"]) == remote_dir / "releases" / "rel-venv-2" / "backend" / ".venv"
    assert any("--system-site-packages" in c for c in seen_cmds)
    assert any("-c" in c and "import libvirt" in c[2] and "app.infrastructure.application" in c[2] for c in seen_cmds)


def test_atomic_activation_and_rollback_preserves_persistent_data(tmp_path: Path):
    remote_dir = tmp_path / "srv"
    lb = _make_link_backend(remote_dir)

    # 1. Installation historique sans `current` (repertoires reels comme sur Ubuntu avant migration)
    (remote_dir / "backend" / "app" / "infrastructure").mkdir(parents=True)
    (remote_dir / "backend" / ".venv" / "bin").mkdir(parents=True)
    (remote_dir / "backend" / "logs").mkdir(parents=True)
    (remote_dir / "frontend" / "dist" / "assets").mkdir(parents=True)
    (remote_dir / "frontend" / "src" / "infrastructure").mkdir(parents=True)
    (remote_dir / ".env").write_text("JWT_SECRET_KEY=real-server-secret\n", encoding="utf-8")
    (remote_dir / "backend" / "logs" / "kvm_orbit.log").write_text("keep-me\n", encoding="utf-8")
    (remote_dir / "backend" / "app" / "main.py").write_text("VERSION='1.0'\n", encoding="utf-8")
    (remote_dir / "backend" / "app" / "infrastructure" / "application.py").write_text("app='v1'\n", encoding="utf-8")
    (remote_dir / "frontend" / "dist" / "index.html").write_text("<script src='/assets/index-V1.js'></script>", encoding="utf-8")
    (remote_dir / "frontend" / "dist" / "assets" / "index-V1.js").write_text("v1", encoding="utf-8")
    (remote_dir / "frontend" / "src" / "infrastructure" / "workspace.js").write_text("v1", encoding="utf-8")
    (remote_dir / "release-meta.json").write_text(json.dumps({"release_id": "rel-legacy-v1"}), encoding="utf-8")

    db_path = remote_dir / "backend" / "kvm_manager.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE vms (name TEXT PRIMARY KEY)")
    conn.execute("INSERT INTO vms VALUES ('deb13')")
    conn.commit()
    conn.close()

    # 2. Preparation V2 + migration atomique depuis l'etat historique
    src_v2 = _make_sample_project(tmp_path / "src_v2", js_name="index-V2.js", backend_version="2.0.0")
    tar_v2, _ = dvm.create_release_archive(src_v2, release_id="rel-v2")
    tfile = tmp_path / "v2.tar.gz"
    tfile.write_bytes(tar_v2)
    prep = rop.prepare_release(
        tar_path=tfile,
        staged_dir=remote_dir / ".staging" / "rel-v2",
        remote_dir=remote_dir,
        release_id="rel-v2",
        runner=_make_venv_runner(),
        link_backend=lb,
    )
    assert Path(prep["db_backup"]).is_file()

    act = rop.activate_release(remote_dir=remote_dir, release_id="rel-v2", link_backend=lb)
    assert act["legacy_migrated"] is True
    assert act["previous_release_id"] == "rel-legacy-v1"
    assert lb.readlink(remote_dir / "current") == "releases/rel-v2"
    assert (remote_dir / "releases" / "rel-legacy-v1" / "backend" / "app" / "main.py").is_file()

    # Simule une nouvelle donnee creee APRES activation de la V2
    conn2 = sqlite3.connect(str(db_path))
    conn2.execute("INSERT INTO vms VALUES ('nouvelle-vm-v2')")
    conn2.commit()
    conn2.close()

    # 3. Rollback vers V1 : code + .venv basculent, mais la DB garde la donnee V2!
    rb = rop.rollback_release(remote_dir=remote_dir, link_backend=lb)
    assert rb["release_id"] == "rel-legacy-v1"
    assert lb.readlink(remote_dir / "current") == "releases/rel-legacy-v1"
    assert "1.0" in (remote_dir / "backend" / "app" / "main.py").read_text(encoding="utf-8")
    assert "real-server-secret" in (remote_dir / ".env").read_text(encoding="utf-8")
    assert (remote_dir / "backend" / "logs" / "kvm_orbit.log").read_text(encoding="utf-8") == "keep-me\n"

    conn3 = sqlite3.connect(str(db_path))
    rows = sorted(r[0] for r in conn3.execute("SELECT name FROM vms").fetchall())
    conn3.close()
    assert rows == ["deb13", "nouvelle-vm-v2"]


def test_interrupted_activation_restores_previous_version(tmp_path: Path):
    # Cas A : interruption pendant la bascule de symlink current
    remote_dir = tmp_path / "srv_a"
    lb = _make_link_backend(remote_dir)
    _seed_server_release(remote_dir, "rel-v1", "1.0.0", "index-V1.js", lb)

    src_v2 = _make_sample_project(tmp_path / "src_v2", js_name="index-V2.js", backend_version="2.0.0")
    tar_v2, _ = dvm.create_release_archive(src_v2, release_id="rel-v2")
    tfile = tmp_path / "v2.tar.gz"
    tfile.write_bytes(tar_v2)
    rop.prepare_release(
        tar_path=tfile,
        staged_dir=remote_dir / ".staging" / "rel-v2",
        remote_dir=remote_dir,
        release_id="rel-v2",
        runner=_make_venv_runner(),
        link_backend=lb,
    )

    def crash_after_switch(stage: str) -> None:
        if stage == "after_current_switch":
            raise OSError("EIO simule apres bascule current")

    with pytest.raises(rop.RemoteOpError, match="Retour arriere atomique"):
        rop.activate_release(remote_dir=remote_dir, release_id="rel-v2", link_backend=lb, fault_hook=crash_after_switch)
    assert lb.readlink(remote_dir / "current") == "releases/rel-v1"
    assert "1.0.0" in (remote_dir / "backend" / "app" / "main.py").read_text(encoding="utf-8")

    # Cas B : interruption en pleine migration legacy
    leg = tmp_path / "srv_legacy"
    lb2 = _make_link_backend(leg)
    (leg / "backend" / "app" / "infrastructure").mkdir(parents=True)
    (leg / "backend" / "app" / "main.py").write_text("LEGACY_V0\n", encoding="utf-8")
    (leg / "frontend" / "dist").mkdir(parents=True)
    (leg / "frontend" / "dist" / "index.html").write_text("legacy", encoding="utf-8")
    tar_v2b, _ = dvm.create_release_archive(src_v2, release_id="rel-v2")
    tf2 = tmp_path / "v2b.tar.gz"
    tf2.write_bytes(tar_v2b)
    rop.prepare_release(
        tar_path=tf2,
        staged_dir=leg / ".staging" / "rel-v2",
        remote_dir=leg,
        release_id="rel-v2",
        runner=_make_venv_runner(),
        link_backend=lb2,
    )

    with pytest.raises(rop.RemoteOpError, match="integralement restaure"):
        rop.activate_release(
            remote_dir=leg,
            release_id="rel-v2",
            link_backend=lb2,
            fault_hook=lambda s: (_ for _ in ()).throw(RuntimeError("panne migration")) if s == "during_legacy_migration" else None,
        )
    assert not (leg / "current").exists()
    assert "LEGACY_V0" in (leg / "backend" / "app" / "main.py").read_text(encoding="utf-8")


def test_invalid_system_config_aborts_before_modifying_live_files(tmp_path: Path):
    sys_paths = _make_sys_paths(tmp_path)
    sys_paths.kvm_orbit_service.parent.mkdir(parents=True, exist_ok=True)
    sys_paths.kvm_orbit_service.write_text("ORIG_SERVICE\n", encoding="utf-8")
    sys_paths.sudoers_file.parent.mkdir(parents=True, exist_ok=True)
    sys_paths.sudoers_file.write_text("ORIG_SUDOERS\n", encoding="utf-8")

    cfg = dvm.DeployConfig(ssh_host="192.0.2.10", ssh_user="tp", remote_dir="/home/tp/kvm-manager")
    rendered = dvm.render_support_templates(REVIEW_DIR / "support", cfg)

    # 1. Drop-in detournant ExecStart vers app.main:app
    bad_dropin = dict(rendered)
    bad_dropin["infrastructure_conf"] = "[Service]\nExecStart=\nExecStart=/usr/bin/uvicorn app.main:app\n"
    runner_ok, _ = _make_system_runner()
    with pytest.raises(rop.SystemConfigOpError, match="app.infrastructure.application:app"):
        rop.stage_validate_and_apply_system_changes(
            remote_dir=tmp_path / "srv",
            release_id="r1",
            rendered_templates=bad_dropin,
            paths=sys_paths,
            runner=runner_ok,
            link_backend=_make_link_backend(),
        )
    assert sys_paths.kvm_orbit_service.read_text(encoding="utf-8") == "ORIG_SERVICE\n"

    # 2. Syntaxe sudoers invalide -> visudo -cf echoue avant toute ecriture
    runner_visudo_ko, _ = _make_system_runner(fail_visudo=True)
    with pytest.raises(rop.SystemConfigOpError, match="visudo"):
        rop.stage_validate_and_apply_system_changes(
            remote_dir=tmp_path / "srv",
            release_id="r2",
            rendered_templates=rendered,
            paths=sys_paths,
            runner=runner_visudo_ko,
            link_backend=_make_link_backend(),
        )
    assert sys_paths.sudoers_file.read_text(encoding="utf-8") == "ORIG_SUDOERS\n"


def test_system_apply_failure_restores_units_dropin_nginx_sudoers_and_helper(tmp_path: Path):
    sys_paths = _make_sys_paths(tmp_path)
    lb = _make_link_backend(tmp_path)
    for p in (
        sys_paths.kvm_orbit_service,
        sys_paths.forwarding_service,
        sys_paths.nginx_available,
        sys_paths.nginx_enabled,
        sys_paths.nginx_default_enabled,
        sys_paths.sudoers_file,
        sys_paths.network_helper,
    ):
        p.parent.mkdir(parents=True, exist_ok=True)

    sys_paths.kvm_orbit_service.write_text("OLD_UNIT\n", encoding="utf-8")
    sys_paths.forwarding_service.write_text("OLD_FWD\n", encoding="utf-8")
    sys_paths.nginx_available.write_text("OLD_NGINX\n", encoding="utf-8")
    lb.atomic_symlink(str(sys_paths.nginx_available), sys_paths.nginx_enabled, is_dir=False)
    lb.atomic_symlink("/etc/nginx/sites-available/default", sys_paths.nginx_default_enabled, is_dir=False)
    sys_paths.sudoers_file.write_text("OLD_SUDOERS\n", encoding="utf-8")
    sys_paths.network_helper.write_text("OLD_HELPER\n", encoding="utf-8")
    # Remarque : infrastructure.conf n'existait PAS avant -> doit etre supprime lors du rollback!

    new_helper = tmp_path / "new_helper.py"
    new_helper.write_text("#!/usr/bin/python3\nprint('NEW_HELPER')\n", encoding="utf-8")

    cfg = dvm.DeployConfig(ssh_host="192.0.2.10", ssh_user="tp", remote_dir="/home/tp/kvm-manager")
    rendered = dvm.render_support_templates(REVIEW_DIR / "support", cfg)
    runner_fail, _ = _make_system_runner(fail_live_nginx=True)

    with pytest.raises(rop.SystemConfigOpError, match="Configuration systeme precedente restauree"):
        rop.stage_validate_and_apply_system_changes(
            remote_dir=tmp_path / "srv",
            release_id="r-sys",
            rendered_templates=rendered,
            helper_source_path=new_helper,
            paths=sys_paths,
            runner=runner_fail,
            link_backend=lb,
        )

    assert sys_paths.kvm_orbit_service.read_text(encoding="utf-8") == "OLD_UNIT\n"
    assert sys_paths.forwarding_service.read_text(encoding="utf-8") == "OLD_FWD\n"
    assert sys_paths.nginx_available.read_text(encoding="utf-8") == "OLD_NGINX\n"
    assert sys_paths.sudoers_file.read_text(encoding="utf-8") == "OLD_SUDOERS\n"
    assert sys_paths.network_helper.read_text(encoding="utf-8") == "OLD_HELPER\n"
    assert not sys_paths.kvm_orbit_dropin.exists()
    assert lb.readlink(sys_paths.nginx_default_enabled) == "/etc/nginx/sites-available/default"


def test_failed_service_restart_triggers_full_rollback(tmp_path: Path, monkeypatch):
    project = _make_sample_project(tmp_path / "proj", backend_version="2.0.0", js_name="index-V2.js")
    remote_dir = tmp_path / "srv"
    sys_paths = _make_sys_paths(tmp_path)
    lb = _make_link_backend(remote_dir)
    _seed_server_release(remote_dir, "rel-v1", "1.0.0", "index-V1.js", lb)

    sys_paths.kvm_orbit_service.parent.mkdir(parents=True, exist_ok=True)
    sys_paths.kvm_orbit_service.write_text("OLD_UNIT_BEFORE_UPDATE\n", encoding="utf-8")
    sys_paths.sudoers_file.parent.mkdir(parents=True, exist_ok=True)
    sys_paths.sudoers_file.write_text("OLD_SUDOERS_BEFORE_UPDATE\n", encoding="utf-8")

    monkeypatch.setattr(dvm.time, "sleep", lambda *_a, **_kw: None)
    ssh = _MockRemoteServerSSH(tmp_path, remote_dir, sys_paths, fail_service_restart=True)
    ssh.lb = lb

    with patch.object(dvm, "SSHRemoteClient", return_value=ssh):
        rc = dvm.main(
            [
                "update",
                "--apply-system-changes",
                "--project-root",
                str(project),
                "--support-dir",
                str(REVIEW_DIR / "support"),
                "--remote-dir",
                str(remote_dir),
                "--skip-frontend-build",
                "--skip-frontend-tests",
            ]
        )
    assert rc == dvm.EXIT_REMOTE_ACTIVATION_ERROR
    assert lb.readlink(remote_dir / "current") == "releases/rel-v1"
    assert "1.0.0" in (remote_dir / "backend" / "app" / "main.py").read_text(encoding="utf-8")
    assert sys_paths.kvm_orbit_service.read_text(encoding="utf-8") == "OLD_UNIT_BEFORE_UPDATE\n"
    assert sys_paths.sudoers_file.read_text(encoding="utf-8") == "OLD_SUDOERS_BEFORE_UPDATE\n"
    assert not (remote_dir / ".deploy.lock").exists()


def test_failed_healthcheck_triggers_full_rollback_and_reports_rollback_failure(tmp_path: Path, monkeypatch, capsys):
    project = _make_sample_project(tmp_path / "proj", backend_version="2.0.0", js_name="index-V2.js")
    monkeypatch.setattr(dvm.time, "sleep", lambda *_a, **_kw: None)

    def fail_first_health(*_a, **kwargs):
        if kwargs.get("retries", 10) == 10:
            raise dvm.HealthCheckError("HTTP 503 sur /api/v1/health")
        return {"services": ["active", "active"], "health": {"status": "ok"}}

    # 1. Rollback automatique reussi sur echec healthcheck
    remote_dir = tmp_path / "srv1"
    lb1 = _make_link_backend(remote_dir)
    _seed_server_release(remote_dir, "rel-v1", "1.0.0", "index-V1.js", lb1)
    ssh1 = _MockRemoteServerSSH(tmp_path, remote_dir, _make_sys_paths(tmp_path / "sys1"))
    ssh1.lb = lb1

    with patch.object(dvm, "SSHRemoteClient", return_value=ssh1):
        with patch.object(dvm, "check_remote_health", side_effect=fail_first_health):
            rc1 = dvm.main(
                [
                    "update",
                    "--project-root",
                    str(project),
                    "--support-dir",
                    str(REVIEW_DIR / "support"),
                    "--remote-dir",
                    str(remote_dir),
                    "--skip-frontend-build",
                    "--skip-frontend-tests",
                ]
            )
    assert rc1 == dvm.EXIT_HEALTHCHECK_ERROR
    assert lb1.readlink(remote_dir / "current") == "releases/rel-v1"
    assert "Retour arriere automatique effectue avec succes" in capsys.readouterr().err

    # 2. Echec explicite signale si le rollback lui-meme echoue
    remote_dir2 = tmp_path / "srv2"
    lb2 = _make_link_backend(remote_dir2)
    _seed_server_release(remote_dir2, "rel-v1", "1.0.0", "index-V1.js", lb2)
    ssh2 = _MockRemoteServerSSH(
        tmp_path,
        remote_dir2,
        _make_sys_paths(tmp_path / "sys2"),
        fail_rollback_action=True,
    )
    ssh2.lb = lb2

    with patch.object(dvm, "SSHRemoteClient", return_value=ssh2):
        with patch.object(dvm, "check_remote_health", side_effect=fail_first_health):
            rc2 = dvm.main(
                [
                    "update",
                    "--project-root",
                    str(project),
                    "--support-dir",
                    str(REVIEW_DIR / "support"),
                    "--remote-dir",
                    str(remote_dir2),
                    "--skip-frontend-build",
                    "--skip-frontend-tests",
                ]
            )
    assert rc2 == dvm.EXIT_ROLLBACK_FAILED
    assert "echec du retour arriere automatique" in capsys.readouterr().err


def test_concurrent_deployment_blocked_by_lock(tmp_path: Path):
    project = _make_sample_project(tmp_path / "proj", backend_version="2.0.0", js_name="index-V2.js")
    remote_dir = tmp_path / "srv"
    lb = _make_link_backend(remote_dir)
    _seed_server_release(remote_dir, "rel-v1", "1.0.0", "index-V1.js", lb)

    # Premier deploiement detient le verrou actif
    holder = rop.acquire_deploy_lock(remote_dir, lock_id="deploy-A", release_id="rel-A", mode="update")
    assert (remote_dir / ".deploy.lock").is_file()

    ssh = _MockRemoteServerSSH(tmp_path, remote_dir, _make_sys_paths(tmp_path))
    with patch.object(dvm, "SSHRemoteClient", return_value=ssh):
        rc = dvm.main(
            [
                "update",
                "--project-root",
                str(project),
                "--support-dir",
                str(REVIEW_DIR / "support"),
                "--remote-dir",
                str(remote_dir),
                "--skip-frontend-build",
                "--skip-frontend-tests",
            ]
        )
    assert rc == dvm.EXIT_LOCK_ERROR
    # Le second deploiement refuse ne doit JAMAIS supprimer le verrou du premier !
    assert (remote_dir / ".deploy.lock").is_file()
    assert json.loads((remote_dir / ".deploy.lock").read_text(encoding="utf-8"))["lock_id"] == holder["lock_id"]
    assert "1.0.0" in (remote_dir / "backend" / "app" / "main.py").read_text(encoding="utf-8")

    # Un autre lock_id ne peut pas liberer le verrou de deploy-A ; seul deploy-A le libere
    assert rop.release_deploy_lock(remote_dir, lock_id="autre-id") is False
    assert rop.release_deploy_lock(remote_dir, lock_id="deploy-A") is True
    assert not (remote_dir / ".deploy.lock").exists()
