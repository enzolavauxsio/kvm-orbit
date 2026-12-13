#!/usr/bin/env python3
"""Deploiement atomique, verrouille et reversible de KVM Orbit (Backend + Infrastructure + Frontend).

Sous-commandes :
  - install  : premiere installation (cree .env si absent, .venv isole par release, systeme explicite)
  - update   : mise a jour applicative atomique via releases/<id> + bascule symlink `current`
  - rollback : retour atomique a une release precedente (sans jamais restaurer la DB SQLite automatiquement)
  - status   : inspection lecture seule de la release active, des verrous, des services et de la sante HTTP

Compatibilite : Python 3.10+.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tarfile
import time
from typing import Any, Callable, Sequence
import uuid

try:
    import paramiko  # type: ignore
except ImportError:
    paramiko = None  # Permet les tests unitaires / dry-run si paramiko n'est pas encore installe


EXIT_OK = 0
EXIT_DEPLOYMENT_ERROR = 1
EXIT_FRONTEND_BUILD_ERROR = 2
EXIT_PACKAGE_INTEGRITY_ERROR = 3
EXIT_TRANSFER_ERROR = 4
EXIT_REMOTE_ACTIVATION_ERROR = 5
EXIT_HEALTHCHECK_ERROR = 6
EXIT_DEPENDENCY_ERROR = 7
EXIT_LOCK_ERROR = 8
EXIT_SYSTEM_CONFIG_ERROR = 9
EXIT_ROLLBACK_FAILED = 10

EXCLUDED_DIR_NAMES = {
    "node_modules",
    "__pycache__",
    ".venv",
    ".git",
    ".pytest_cache",
    ".vite",
    "logs",
    ".staging",
    "releases",
    "backups",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".db", ".sqlite", ".sqlite3", ".log", ".tsbuildinfo"}
EXCLUDED_FILENAMES = {".env", "tsconfig.tsbuildinfo", ".deploy.lock"}
CRITICAL_REMOTE_PRESERVE = (".env", "backend/kvm_manager.db", "backend/logs")


class DeploymentError(RuntimeError):
    exit_code = EXIT_DEPLOYMENT_ERROR


class FrontendBuildError(DeploymentError):
    exit_code = EXIT_FRONTEND_BUILD_ERROR


class PackageIntegrityError(DeploymentError):
    exit_code = EXIT_PACKAGE_INTEGRITY_ERROR


class TransferError(DeploymentError):
    exit_code = EXIT_TRANSFER_ERROR


class RemoteActivationError(DeploymentError):
    exit_code = EXIT_REMOTE_ACTIVATION_ERROR


class HealthCheckError(DeploymentError):
    exit_code = EXIT_HEALTHCHECK_ERROR


class DependencyInstallError(DeploymentError):
    exit_code = EXIT_DEPENDENCY_ERROR


class ConcurrentDeploymentError(DeploymentError):
    exit_code = EXIT_LOCK_ERROR


class SystemConfigError(DeploymentError):
    exit_code = EXIT_SYSTEM_CONFIG_ERROR


class RollbackFailedError(DeploymentError):
    exit_code = EXIT_ROLLBACK_FAILED


REMOTE_EXIT_MAP: dict[int, type[DeploymentError]] = {
    3: PackageIntegrityError,
    5: RemoteActivationError,
    7: DependencyInstallError,
    8: ConcurrentDeploymentError,
    9: SystemConfigError,
    10: RollbackFailedError,
}


@dataclass
class DeployConfig:
    ssh_host: str
    ssh_port: int = 22
    ssh_user: str = "tp"
    ssh_key_path: str = ""
    ssh_password: str = ""
    libvirt_uri: str = "qemu:///system"
    remote_dir: str = ""
    staging_dir: str = ""

    def __post_init__(self) -> None:
        if not self.remote_dir:
            self.remote_dir = f"/home/{self.ssh_user}/kvm-manager"
        if not self.staging_dir:
            self.staging_dir = f"{self.remote_dir}/.staging"


@dataclass
class ReleaseInfo:
    release_id: str
    tar_sha256: str
    file_count: int
    main_js_asset: str
    main_css_asset: str
    includes_infrastructure: bool
    created_at: str


@dataclass
class CommandResult:
    exit_code: int
    stdout: str
    stderr: str


def mask_secret(value: str) -> str:
    """Masque un secret tout en conservant sa longueur indicative."""
    if not value:
        return "<non defini>"
    if len(value) <= 4:
        return "****"
    return f"{value[:2]}***{value[-2:]} (longueur={len(value)})"


def redact_text(text: str, secrets: Sequence[str]) -> str:
    """Remplace toute occurrence exacte d'un secret connu dans une chaine."""
    cleaned = text
    for sec in secrets:
        if sec and len(sec) >= 3:
            cleaned = cleaned.replace(sec, "***MASQUE***")
    return cleaned


def parse_env_file(env_path: Path) -> dict[str, str]:
    """Parse un fichier .env simple cle=valeur sans dependance externe."""
    values: dict[str, str] = {}
    if not env_path.is_file():
        return values
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
            val = val[1:-1]
        values[key] = val
    return values


def load_deploy_config(
    *,
    project_root: Path,
    env_file: Path | None = None,
    remote_dir: str = "",
    staging_dir: str = "",
) -> DeployConfig:
    """Charge la configuration SSH du poste de deploiement depuis env_file ou os.environ."""
    chosen_env = env_file or (project_root / ".env")
    file_vars = parse_env_file(chosen_env) if chosen_env.is_file() else {}

    def get_val(key: str, default: str = "") -> str:
        if key in os.environ and os.environ[key] != "":
            return os.environ[key]
        return file_vars.get(key, default)

    host = get_val("KVM_SSH_HOST")
    if not host:
        raise DeploymentError(
            f"KVM_SSH_HOST manquant (verifiez les variables d'environnement ou {chosen_env})."
        )
    port_raw = get_val("KVM_SSH_PORT", "22")
    try:
        port = int(port_raw)
    except ValueError as exc:
        raise DeploymentError(f"KVM_SSH_PORT invalide : {port_raw!r}") from exc

    user = get_val("KVM_SSH_USER", "tp")
    return DeployConfig(
        ssh_host=host,
        ssh_port=port,
        ssh_user=user,
        ssh_key_path=get_val("KVM_SSH_KEY_PATH", ""),
        ssh_password=get_val("KVM_SSH_PASSWORD", ""),
        libvirt_uri=get_val("KVM_LIBVIRT_URI", "qemu:///system"),
        remote_dir=remote_dir or f"/home/{user}/kvm-manager",
        staging_dir=staging_dir or "",
    )


def resolve_npm_executable() -> str:
    """Retourne le binaire npm compatible Windows et Linux."""
    found = shutil.which("npm.cmd" if os.name == "nt" else "npm") or shutil.which("npm")
    if not found:
        raise FrontendBuildError("Executable 'npm' introuvable dans le PATH.")
    return found


def verify_dist_bundle(dist_dir: Path) -> tuple[str, str]:
    """Verifie dist/index.html et la presence effective des assets JS/CSS references."""
    index_html = dist_dir / "index.html"
    if not index_html.is_file():
        raise FrontendBuildError(f"Fichier manquant apres build frontend : {index_html}")

    html = index_html.read_text(encoding="utf-8")
    js_matches = re.findall(r'(?:src|href)=["\']/?(assets/[^"\']+\.js)["\']', html)
    css_matches = re.findall(r'(?:src|href)=["\']/?(assets/[^"\']+\.css)["\']', html)
    if not js_matches:
        raise FrontendBuildError("Aucun bundle JS reference dans frontend/dist/index.html.")

    for rel_asset in js_matches + css_matches:
        asset_path = dist_dir / rel_asset
        if not asset_path.is_file() or asset_path.stat().st_size == 0:
            raise FrontendBuildError(f"Asset reference introuvable ou vide : {asset_path}")

    return js_matches[0], (css_matches[0] if css_matches else "")


def build_and_verify_frontend(
    frontend_dir: Path,
    *,
    skip_build: bool = False,
    skip_tests: bool = False,
    dry_run: bool = False,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
) -> tuple[str, str]:
    """Execute npm ci, npm run build, npm test et valide frontend/dist/."""
    pkg = frontend_dir / "package.json"
    lock = frontend_dir / "package-lock.json"
    if not pkg.is_file():
        raise FrontendBuildError(f"package.json introuvable dans {frontend_dir}")

    if dry_run:
        if not skip_build:
            print(f"[DRY-RUN] Frontend ({frontend_dir}) : npm ci && npm run build")
        if not skip_tests:
            print(f"[DRY-RUN] Frontend ({frontend_dir}) : npm test")
        dist_dir = frontend_dir / "dist"
        if dist_dir.is_dir():
            return verify_dist_bundle(dist_dir)
        return "assets/index-simule.js", "assets/index-simule.css"

    exec_fn = runner or subprocess.run
    if not skip_build:
        if not lock.is_file():
            raise FrontendBuildError(
                f"package-lock.json introuvable dans {frontend_dir} (requis pour npm ci)."
            )
        npm_bin = resolve_npm_executable()
        for step_label, cmd in (
            ("npm ci", [npm_bin, "ci"]),
            ("npm run build", [npm_bin, "run", "build"]),
        ):
            res = exec_fn(cmd, cwd=str(frontend_dir), text=True, capture_output=True)
            if res.returncode != 0:
                detail = (res.stderr or res.stdout or "").strip()[-800:]
                raise FrontendBuildError(f"Echec '{step_label}' (code {res.returncode}) :\n{detail}")

    if not skip_tests:
        npm_bin = resolve_npm_executable()
        res = exec_fn([npm_bin, "test"], cwd=str(frontend_dir), text=True, capture_output=True)
        if res.returncode != 0:
            detail = (res.stderr or res.stdout or "").strip()[-800:]
            raise FrontendBuildError(f"Echec tests Vitest 'npm test' (code {res.returncode}) :\n{detail}")

    return verify_dist_bundle(frontend_dir / "dist")


def should_exclude_path(rel_path: Path) -> bool:
    """Retourne True si un fichier ou repertoire doit etre strictement exclu du paquet."""
    for part in rel_path.parts:
        if part in EXCLUDED_DIR_NAMES or part.startswith(".env"):
            return True
    if rel_path.name in EXCLUDED_FILENAMES or rel_path.name.startswith(".env."):
        return True
    if rel_path.suffix.lower() in EXCLUDED_SUFFIXES:
        return True
    return False


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def create_release_archive(
    project_root: Path,
    *,
    allow_preserve_remote_infra: bool = False,
    release_id: str | None = None,
) -> tuple[bytes, ReleaseInfo]:
    """Empaquette backend, dist frontend et ressources Infrastructure avec MANIFEST.sha256."""
    required_core = [
        project_root / "backend" / "app" / "main.py",
        project_root / "backend" / "requirements.txt",
        project_root / "frontend" / "dist" / "index.html",
    ]
    for req in required_core:
        if not req.is_file():
            raise PackageIntegrityError(f"Fichier requis manquant pour le packaging : {req}")

    main_js, main_css = verify_dist_bundle(project_root / "frontend" / "dist")

    infra_app = project_root / "backend" / "app" / "infrastructure" / "application.py"
    infra_js = project_root / "frontend" / "src" / "infrastructure" / "workspace.js"
    has_local_infra = infra_app.is_file() and infra_js.is_file()

    if not has_local_infra and not allow_preserve_remote_infra:
        raise PackageIntegrityError(
            "Extension Infrastructure manquante dans les sources locales "
            "(backend/app/infrastructure/application.py et frontend/src/infrastructure/workspace.js). "
            "Le serveur utilise app.infrastructure.application:app. Integrez ces sources ou passez "
            "--allow-preserve-remote-infra explicitement."
        )

    include_roots = [
        "backend/app",
        "backend/requirements.txt",
        "backend/pytest.ini",
        "backend/tests",
        "backend/host",
        "frontend/dist",
        "frontend/src/infrastructure",
    ]

    rel_files: list[tuple[str, bytes]] = []
    for rel_str in include_roots:
        target = project_root / rel_str
        if not target.exists():
            continue
        if target.is_file():
            rel = target.relative_to(project_root)
            if not should_exclude_path(rel):
                rel_files.append((rel.as_posix(), target.read_bytes()))
        elif target.is_dir():
            for fp in sorted(target.rglob("*")):
                if not fp.is_file():
                    continue
                rel = fp.relative_to(project_root)
                if should_exclude_path(rel):
                    continue
                rel_files.append((rel.as_posix(), fp.read_bytes()))

    if not rel_files:
        raise PackageIntegrityError("Archive vide : aucun fichier collectable.")

    rel_id = release_id or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    manifest_lines = [f"{_sha256_bytes(data)}  {arcname}" for arcname, data in rel_files]
    manifest_bytes = ("\n".join(manifest_lines) + "\n").encode("utf-8")

    meta = {
        "release_id": rel_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "includes_infrastructure": has_local_infra,
        "preserve_remote_infra": not has_local_infra,
        "main_js_asset": main_js,
        "main_css_asset": main_css,
        "file_count": len(rel_files),
    }

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for arcname, data in rel_files:
            info = tarfile.TarInfo(name=arcname)
            info.size = len(data)
            info.mtime = int(time.time())
            info.mode = 0o755 if arcname.startswith("backend/host/") and "network" in arcname else 0o644
            tar.addfile(info, io.BytesIO(data))

        for extra_name, extra_bytes in (
            ("MANIFEST.sha256", manifest_bytes),
            ("release-meta.json", (json.dumps(meta, indent=2) + "\n").encode("utf-8")),
        ):
            info = tarfile.TarInfo(name=extra_name)
            info.size = len(extra_bytes)
            info.mtime = int(time.time())
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(extra_bytes))

    tar_bytes = buf.getvalue()
    tar_sha = _sha256_bytes(tar_bytes)
    return tar_bytes, ReleaseInfo(
        release_id=rel_id,
        tar_sha256=tar_sha,
        file_count=len(rel_files),
        main_js_asset=main_js,
        main_css_asset=main_css,
        includes_infrastructure=has_local_infra,
        created_at=meta["created_at"],
    )


class SSHRemoteClient:
    """Encapsule les appels SSH/SFTP Paramiko avec nettoyage deterministe."""

    def __init__(self, cfg: DeployConfig) -> None:
        self.cfg = cfg
        self._client: Any = None

    def connect(self) -> None:
        if paramiko is None:
            raise DeploymentError("Le paquet 'paramiko' est requis pour se connecter en SSH.")
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        kwargs: dict[str, Any] = {
            "hostname": self.cfg.ssh_host,
            "port": self.cfg.ssh_port,
            "username": self.cfg.ssh_user,
            "timeout": 15,
        }
        if self.cfg.ssh_key_path:
            kwargs["key_filename"] = self.cfg.ssh_key_path
        if self.cfg.ssh_password:
            kwargs["password"] = self.cfg.ssh_password
        try:
            client.connect(**kwargs)
            self._client = client
        except Exception as exc:
            raise TransferError(f"Connexion SSH impossible vers {self.cfg.ssh_user}@{self.cfg.ssh_host}: {exc}") from exc

    def close(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            finally:
                self._client = None

    def exec_cmd(self, command: str, *, timeout: int = 60, stdin_data: str | None = None) -> CommandResult:
        if self._client is None:
            raise TransferError("Session SSH non connectee.")
        chan_stdin, stdout, stderr = self._client.exec_command(command, timeout=timeout)
        if stdin_data is not None:
            chan_stdin.write(stdin_data)
            chan_stdin.flush()
            chan_stdin.channel.shutdown_write()
        rc = stdout.channel.recv_exit_status()
        out_txt = stdout.read().decode("utf-8", errors="replace")
        err_txt = stderr.read().decode("utf-8", errors="replace")
        return CommandResult(exit_code=rc, stdout=out_txt, stderr=err_txt)

    def sudo_cmd(self, command: str, *, timeout: int = 60) -> CommandResult:
        pw = self.cfg.ssh_password
        if pw:
            wrapped = f"sudo -S -p '' bash -lc {shlex.quote(command)}"
            return self.exec_cmd(wrapped, timeout=timeout, stdin_data=pw + "\n")
        return self.exec_cmd(f"sudo -n bash -lc {shlex.quote(command)}", timeout=timeout)

    def put_bytes(self, data: bytes, remote_path: str) -> None:
        if self._client is None:
            raise TransferError("Session SSH non connectee.")
        try:
            sftp = self._client.open_sftp()
            try:
                sftp.putfo(io.BytesIO(data), remote_path)
            finally:
                sftp.close()
        except Exception as exc:
            raise TransferError(f"Echec transfert SFTP vers {remote_path} : {exc}") from exc


def render_support_templates(support_dir: Path, cfg: DeployConfig) -> dict[str, str]:
    """Charge et rend les templates systeme explicites depuis support/."""
    files = {
        "kvm_orbit_service": support_dir / "kvm-orbit.service.template",
        "infrastructure_conf": support_dir / "kvm-orbit-infrastructure.conf.template",
        "forwarding_service": support_dir / "kvm-orbit-forwarding.service.template",
        "nginx_conf": support_dir / "kvm-orbit-nginx.conf.template",
        "sudoers": support_dir / "kvm-orbit-network.sudoers.template",
    }
    rendered: dict[str, str] = {}
    for key, fp in files.items():
        if not fp.is_file():
            raise DeploymentError(f"Template systeme manquant : {fp}")
        content = fp.read_text(encoding="utf-8")
        content = content.replace("__USER__", cfg.ssh_user).replace("__REMOTE_DIR__", cfg.remote_dir)
        rendered[key] = content
    return rendered


def check_remote_health(
    ssh: Any,
    *,
    expected_js_asset: str = "",
    require_infra: bool = True,
    retries: int = 10,
    delay_seconds: float = 2.0,
) -> dict[str, Any]:
    """Execute le controle de sante post-activation sur le serveur distant."""
    probe_script = (
        "import json, urllib.request\n"
        "def fetch(url):\n"
        "    with urllib.request.urlopen(url, timeout=4) as r:\n"
        "        return r.status, r.read().decode('utf-8', 'replace')\n"
        "h_code, h_body = fetch('http://127.0.0.1:8000/api/v1/health')\n"
        "i_code, i_body = fetch('http://127.0.0.1:8000/')\n"
        "w_code, _ = fetch('http://127.0.0.1:8000/infrastructure-assets/workspace.js')\n"
        "print(json.dumps({'health_code': h_code, 'health_body': h_body, "
        "'index_code': i_code, 'index_body': i_body, 'workspace_code': w_code}))\n"
    )
    last_reason = "controle non execute"
    for attempt in range(1, retries + 1):
        svc_res = ssh.exec_cmd("systemctl is-active kvm-orbit.service nginx")
        states = [s.strip() for s in svc_res.stdout.splitlines() if s.strip()]
        if svc_res.exit_code != 0 or states != ["active", "active"]:
            last_reason = f"Services systemd non actifs : {states or svc_res.stderr.strip()}"
        else:
            http_res = ssh.exec_cmd("python3 -", stdin_data=probe_script)
            if http_res.exit_code != 0:
                last_reason = f"Sonde HTTP locale echouee : {http_res.stderr.strip() or http_res.stdout.strip()}"
            else:
                try:
                    data = json.loads(http_res.stdout.strip())
                    health_json = json.loads(data["health_body"])
                    index_html = data["index_body"]
                    if data["health_code"] != 200 or health_json.get("status") != "ok":
                        last_reason = f"/api/v1/health invalide : {data['health_body']}"
                    elif data["index_code"] != 200:
                        last_reason = f"/ HTTP {data['index_code']}"
                    elif expected_js_asset and expected_js_asset not in index_html:
                        last_reason = f"Bundle attendu absent de index.html : {expected_js_asset}"
                    elif require_infra and "/infrastructure-assets/workspace.js" not in index_html:
                        last_reason = "Injection /infrastructure-assets/workspace.js absente de index.html"
                    elif require_infra and data["workspace_code"] != 200:
                        last_reason = f"/infrastructure-assets/workspace.js HTTP {data['workspace_code']}"
                    else:
                        return {
                            "services": states,
                            "health": health_json,
                            "expected_js_present": bool(not expected_js_asset or expected_js_asset in index_html),
                            "infra_injected": "/infrastructure-assets/workspace.js" in index_html,
                            "attempt": attempt,
                        }
                except Exception as exc:
                    last_reason = f"Reponse sante illisible : {exc}"

        if attempt < retries:
            time.sleep(delay_seconds)

    journal = ssh.exec_cmd("journalctl -u kvm-orbit.service -n 35 --no-pager || true")
    raise HealthCheckError(
        f"Echec du controle de sante apres {retries} tentatives : {last_reason}\n"
        f"--- Journaux recents kvm-orbit.service ---\n{journal.stdout.strip()}"
    )


def _invoke_remote_op(
    ssh: Any,
    remote_ops_path: str,
    action: str,
    args_list: Sequence[str],
    *,
    use_sudo: bool = False,
    timeout: int = 120,
) -> dict[str, Any]:
    """Execute remote_ops.py sur le serveur distant et traduit ses codes de retour."""
    cmd_parts = ["python3", shlex.quote(remote_ops_path), "--action", shlex.quote(action)]
    cmd_parts.extend(shlex.quote(a) for a in args_list)
    cmd = " ".join(cmd_parts)
    res = ssh.sudo_cmd(cmd, timeout=timeout) if use_sudo else ssh.exec_cmd(cmd, timeout=timeout)
    if res.exit_code != 0:
        err_cls = REMOTE_EXIT_MAP.get(res.exit_code, RemoteActivationError)
        detail = (res.stderr or res.stdout or "").strip()
        raise err_cls(f"Action distante '{action}' echouee (code {res.exit_code}) : {detail}")
    out_lines = [line for line in res.stdout.strip().splitlines() if line.strip()]
    if not out_lines:
        return {}
    try:
        return json.loads(out_lines[-1])
    except Exception:
        return {"raw": out_lines[-1]}


def _bootstrap_initial_server_env(ssh: Any, cfg: DeployConfig) -> None:
    """Cree .env (avec secret JWT aleatoire) uniquement s'il n'existe pas encore."""
    bootstrap_cmd = f"""
set -e
mkdir -p {shlex.quote(cfg.remote_dir + '/backend/logs')}
if [ ! -f {shlex.quote(cfg.remote_dir + '/.env')} ]; then
  JWT_RAND=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
  cat > {shlex.quote(cfg.remote_dir + '/.env')} <<EOF
KVM_DRIVER=libvirt
KVM_LIBVIRT_URI={cfg.libvirt_uri}
JWT_SECRET_KEY=$JWT_RAND
JWT_EXPIRE_MINUTES=480
DATABASE_URL=sqlite:///{cfg.remote_dir}/backend/kvm_manager.db
LOG_LEVEL=INFO
TELEMETRY_INTERVAL_SECONDS=5
CORS_ORIGINS=*
EOF
  chmod 0600 {shlex.quote(cfg.remote_dir + '/.env')}
  echo "ENV_CREATED"
else
  echo "ENV_PRESERVED"
fi
"""
    res = ssh.exec_cmd(bootstrap_cmd, timeout=60)
    if res.exit_code != 0:
        raise RemoteActivationError(f"Echec initialisation .env serveur : {res.stderr or res.stdout}")


def _warn_if_systemd_entrypoint_diverges(ssh: Any) -> None:
    """Controle non destructif de ExecStart effectif lors d'un update sans --apply-system-changes."""
    res = ssh.exec_cmd("systemctl cat kvm-orbit.service 2>/dev/null || true", timeout=15)
    if res.exit_code != 0 or not res.stdout.strip():
        return
    if "ExecStart=" in res.stdout and "app.infrastructure.application:app" not in res.stdout:
        print(
            "AVERTISSEMENT : l'unite active kvm-orbit.service (ou son drop-in) ne mentionne pas "
            "app.infrastructure.application:app. Verifiez infrastructure.conf ou utilisez --apply-system-changes.",
            file=sys.stderr,
        )


def _perform_full_auto_rollback(
    *,
    ssh: Any,
    remote_ops_path: str,
    cfg: DeployConfig,
    previous_release_id: str | None,
    system_backup_dir: str | None,
    original_exc: Exception,
) -> None:
    """Execute le retour arriere applicatif + systeme + service et signale explicitement tout echec."""
    rb_errors: list[str] = []
    rolled_parts: list[str] = []

    if system_backup_dir:
        try:
            _invoke_remote_op(
                ssh,
                remote_ops_path,
                "rollback-system",
                ["--backup-dir", system_backup_dir],
                use_sudo=True,
                timeout=60,
            )
            rolled_parts.append("configuration systeme")
        except Exception as exc:
            rb_errors.append(f"restauration systeme echouee: {exc}")

    if previous_release_id:
        try:
            _invoke_remote_op(
                ssh,
                remote_ops_path,
                "rollback",
                ["--remote-dir", cfg.remote_dir, "--target-release-id", str(previous_release_id)],
                timeout=60,
            )
            rolled_parts.append(f"release '{previous_release_id}'")
        except Exception as exc:
            rb_errors.append(f"restauration release '{previous_release_id}' echouee: {exc}")

    rs_rb = ssh.sudo_cmd("systemctl restart kvm-orbit.service", timeout=45)
    if rs_rb.exit_code != 0:
        rb_errors.append(f"redemarrage service post-rollback echoue: {rs_rb.stderr or rs_rb.stdout}")
    else:
        try:
            check_remote_health(ssh, retries=5, delay_seconds=1.0)
            rolled_parts.append("controle sante post-rollback OK")
        except Exception as h_exc:
            rb_errors.append(f"sante post-rollback KO: {h_exc}")

    if rb_errors:
        raise RollbackFailedError(
            f"ECHEC CRITIQUE : erreur initiale ({original_exc}) ET echec du retour arriere automatique "
            f"({' ; '.join(rb_errors)}). Base SQLite laissee intacte pour eviter toute perte de donnees."
        ) from original_exc

    summary = ", ".join(rolled_parts) if rolled_parts else "etat precedent"
    raise type(original_exc)(
        f"{original_exc}\nRetour arriere automatique effectue avec succes ({summary}). "
        f"Base SQLite preservee."
    ) from original_exc


def print_dry_run_plan(
    *,
    mode: str,
    cfg: DeployConfig,
    project_root: Path,
    support_dir: Path,
    args: argparse.Namespace,
    main_js: str,
) -> None:
    """Affiche le plan complet de simulation avec masquage des secrets."""
    secrets = [cfg.ssh_password]
    lines = [
        "=== SIMULATION DEPLOIEMENT KVM ORBIT (--dry-run) ===",
        f"Mode                   : {mode}",
        f"Sources locales        : {project_root}",
        f"Cible SSH              : {cfg.ssh_user}@{cfg.ssh_host}:{cfg.ssh_port}",
        f"Authentification SSH   : cle={cfg.ssh_key_path or '<aucune>'}, mot_de_passe={mask_secret(cfg.ssh_password)}",
        f"Repertoire application : {cfg.remote_dir}",
        f"Repertoire staging     : {cfg.staging_dir}/<release_id>",
        f"Verrou concurrence     : {cfg.remote_dir}/.deploy.lock (O_CREAT|O_EXCL, TTL={getattr(args, 'lock_ttl_seconds', 1800)}s)",
        "Activation atomique    : releases/<release_id>/ + bascule symlink current (aucun rmtree actif)",
        "Dependances backend    : venv isole (--system-site-packages) + pip install + check libvirt avant bascule",
        "Entree ASGI cible      : app.infrastructure.application:app (unite + drop-in infrastructure.conf)",
        f"Frontend build         : {'IGNORE (--skip-frontend-build)' if getattr(args, 'skip_frontend_build', False) else 'npm ci && npm run build'}",
        f"Tests frontend Vitest  : {'IGNORES (--skip-frontend-tests)' if getattr(args, 'skip_frontend_tests', False) else 'npm test'}",
        f"Bundle JS attendu      : {main_js}",
        f"Preservation infra dist: {'OUI (--allow-preserve-remote-infra)' if getattr(args, 'allow_preserve_remote_infra', False) else 'NON (bundle local complet requis)'}",
        f"Changements systeme    : {'APPLIQUES (--apply-system-changes) avec backup/validation/rollback' if getattr(args, 'apply_system_changes', False) else 'AUCUN (unites systemd/drop-in/nginx/sudoers intactes)'}",
        "Elements preserves     : " + ", ".join(CRITICAL_REMOTE_PRESERVE) + ", VMs, disques, pools, reseaux",
        "Controle sante final   : services systemd + /api/v1/health + / + /infrastructure-assets/workspace.js",
        f"Rollback auto si echec : {'NON (--no-auto-rollback)' if getattr(args, 'no_auto_rollback', False) else 'OUI (activation, systeme, redemarrage, sante ; DB jamais restauree auto)'}",
    ]
    if getattr(args, "apply_system_changes", False):
        lines.append(f"Templates systeme      : {support_dir}")
    print(redact_text("\n".join(lines), secrets))


def run_deploy(args: argparse.Namespace) -> int:
    """Point d'entree metier des sous-commandes install, update, rollback et status."""
    project_root = Path(args.project_root).resolve()
    support_dir = Path(args.support_dir).resolve()
    env_file = Path(args.env_file).resolve() if args.env_file else None
    cfg = load_deploy_config(
        project_root=project_root,
        env_file=env_file,
        remote_dir=args.remote_dir or "",
        staging_dir=args.staging_dir or "",
    )

    remote_ops_local = Path(__file__).resolve().parent / "remote_ops.py"
    if not remote_ops_local.is_file():
        raise DeploymentError(f"Module serveur manquant : {remote_ops_local}")

    if args.command == "status":
        if args.dry_run:
            print(f"[DRY-RUN] Verification lecture seule sur {cfg.ssh_user}@{cfg.ssh_host}:{cfg.remote_dir}")
            return EXIT_OK
        ssh = SSHRemoteClient(cfg)
        ssh.connect()
        try:
            meta_res = ssh.exec_cmd(f"cat {shlex.quote(cfg.remote_dir + '/release-meta.json')} 2>/dev/null || echo '{{}}'")
            rel_res = ssh.exec_cmd(f"ls -1 {shlex.quote(cfg.remote_dir + '/releases')} 2>/dev/null || true")
            lock_res = ssh.exec_cmd(f"cat {shlex.quote(cfg.remote_dir + '/.deploy.lock')} 2>/dev/null || true")
            df_res = ssh.exec_cmd(f"df -h {shlex.quote(cfg.remote_dir)}")
            health = check_remote_health(ssh, retries=1)
            print("RELEASE_ACTUELLE:", meta_res.stdout.strip())
            print("RELEASES_ROLLBACK:", [x for x in rel_res.stdout.splitlines() if x.strip()])
            print("VERROU:", lock_res.stdout.strip() or "<aucun>")
            print("SANTE:", json.dumps(health))
            print(df_res.stdout.strip())
            return EXIT_OK
        finally:
            ssh.close()

    if args.command == "rollback":
        if args.dry_run:
            print(
                f"[DRY-RUN] Verrouillage + rollback atomique de {cfg.remote_dir} "
                f"vers release='{args.to or '<precedente>'}' + redemarrage kvm-orbit.service + healthcheck "
                "(base SQLite preservee)"
            )
            return EXIT_OK
        ssh = SSHRemoteClient(cfg)
        ssh.connect()
        op_token = uuid.uuid4().hex[:10]
        remote_ops_path = f"/tmp/kvm-orbit-remote-ops-{op_token}.py"
        lock_id = f"rb-{op_token}"
        lock_acquired = False
        try:
            if args.list:
                rel_res = ssh.exec_cmd(f"ls -1r {shlex.quote(cfg.remote_dir + '/releases')} 2>/dev/null || true")
                print("RELEASES DISPONIBLES :", [x for x in rel_res.stdout.splitlines() if x.strip()])
                return EXIT_OK

            ssh.put_bytes(remote_ops_local.read_bytes(), remote_ops_path)
            _invoke_remote_op(
                ssh,
                remote_ops_path,
                "acquire-lock",
                [
                    "--remote-dir",
                    cfg.remote_dir,
                    "--lock-id",
                    lock_id,
                    "--release-id",
                    args.to or "rollback",
                    "--mode",
                    "rollback",
                    "--ttl-seconds",
                    str(args.lock_ttl_seconds),
                    *(["--force-unlock"] if args.force_unlock else []),
                ],
                timeout=30,
            )
            lock_acquired = True

            restored = _invoke_remote_op(
                ssh,
                remote_ops_path,
                "rollback",
                ["--remote-dir", cfg.remote_dir, "--target-release-id", args.to or ""],
                timeout=60,
            )
            rs = ssh.sudo_cmd("systemctl restart kvm-orbit.service", timeout=45)
            if rs.exit_code != 0:
                raise RemoteActivationError(f"Impossible de redemarrer kvm-orbit.service : {rs.stderr or rs.stdout}")
            health = check_remote_health(ssh, expected_js_asset=str(restored.get("main_js_asset", "")))
            print("ROLLBACK OK :", json.dumps({"restored": restored, "health": health}))
            print(
                "AVERTISSEMENT : la base SQLite n'est jamais restauree automatiquement pour eviter toute perte "
                "de donnees. En cas d'evolution incompatible de schema, restaurez manuellement depuis backups/."
            )
            return EXIT_OK
        finally:
            if lock_acquired:
                try:
                    _invoke_remote_op(
                        ssh,
                        remote_ops_path,
                        "release-lock",
                        ["--remote-dir", cfg.remote_dir, "--lock-id", lock_id],
                        timeout=20,
                    )
                except Exception:
                    pass
            ssh.exec_cmd(f"rm -f {shlex.quote(remote_ops_path)}")
            ssh.close()

    # Commandes install / update
    frontend_dir = project_root / "frontend"
    main_js, _ = build_and_verify_frontend(
        frontend_dir,
        skip_build=args.skip_frontend_build,
        skip_tests=args.skip_frontend_tests,
        dry_run=args.dry_run,
    )

    if args.dry_run:
        print_dry_run_plan(
            mode=args.command,
            cfg=cfg,
            project_root=project_root,
            support_dir=support_dir,
            args=args,
            main_js=main_js,
        )
        return EXIT_OK

    tar_bytes, release_info = create_release_archive(
        project_root,
        allow_preserve_remote_infra=args.allow_preserve_remote_infra,
    )

    rendered_templates: dict[str, str] | None = None
    if args.apply_system_changes:
        rendered_templates = render_support_templates(support_dir, cfg)

    ssh = SSHRemoteClient(cfg)
    ssh.connect()
    op_token = f"{release_info.release_id}-{uuid.uuid4().hex[:8]}"
    remote_ops_path = f"/tmp/kvm-orbit-remote-ops-{op_token}.py"
    remote_tar = f"/tmp/kvm-orbit-{release_info.release_id}.tar.gz"
    remote_sys_json = f"/tmp/kvm-orbit-system-{release_info.release_id}.json"
    lock_id = f"{args.command}-{op_token}"
    lock_acquired = False

    try:
        # 1. Verrouillage atomique distant avant toute ecriture
        ssh.put_bytes(remote_ops_local.read_bytes(), remote_ops_path)
        _invoke_remote_op(
            ssh,
            remote_ops_path,
            "acquire-lock",
            [
                "--remote-dir",
                cfg.remote_dir,
                "--lock-id",
                lock_id,
                "--release-id",
                release_info.release_id,
                "--mode",
                args.command,
                "--ttl-seconds",
                str(args.lock_ttl_seconds),
                *(["--force-unlock"] if args.force_unlock else []),
            ],
            timeout=30,
        )
        lock_acquired = True

        # 2. Preflight disque + presence .env si mode=update
        df_res = ssh.exec_cmd(
            f"df -Pm {shlex.quote(os.path.dirname(cfg.remote_dir))} | tail -n 1 | awk '{{print $4}}'"
        )
        if df_res.exit_code == 0 and df_res.stdout.strip().isdigit():
            free_mb = int(df_res.stdout.strip())
            if free_mb < args.min_free_mb:
                raise TransferError(
                    f"Espace disque insuffisant sur le serveur ({free_mb} Mo disponibles < seuil {args.min_free_mb} Mo)."
                )

        if args.command == "update":
            env_chk = ssh.exec_cmd(f"test -f {shlex.quote(cfg.remote_dir + '/.env')}")
            if env_chk.exit_code != 0:
                raise RemoteActivationError(
                    f"{cfg.remote_dir}/.env introuvable. Utilisez 'install' pour une premiere installation."
                )

        # 3. Transfert SFTP et controle SHA-256
        ssh.put_bytes(tar_bytes, remote_tar)
        sha_res = ssh.exec_cmd(f"sha256sum {shlex.quote(remote_tar)} | awk '{{print $1}}'")
        remote_sha = sha_res.stdout.strip()
        if sha_res.exit_code != 0 or remote_sha != release_info.tar_sha256:
            ssh.exec_cmd(f"rm -f {shlex.quote(remote_tar)}")
            raise TransferError(
                f"Transfert corrompu ou interrompu pour {remote_tar} "
                f"(attendu {release_info.tar_sha256}, recu {remote_sha or '<vide>'})."
            )

        # 4. Preparation hors-ligne de la nouvelle release (venv isole + libvirt + backup DB)
        prep_args = [
            "--tar-path",
            remote_tar,
            "--staging-dir",
            cfg.staging_dir,
            "--remote-dir",
            cfg.remote_dir,
            "--release-id",
            release_info.release_id,
            "--keep-releases",
            str(args.keep_releases),
        ]
        if args.allow_preserve_remote_infra:
            prep_args.append("--preserve-remote-infra")
        if args.pip_find_links:
            prep_args.extend(["--pip-find-links", args.pip_find_links])
        if args.pip_no_index:
            prep_args.append("--pip-no-index")

        prep_res = _invoke_remote_op(ssh, remote_ops_path, "prepare", prep_args, timeout=300)

        # 5. Initialisation .env si install (avant activation)
        if args.command == "install":
            _bootstrap_initial_server_env(ssh, cfg)

        # 6. Bascule atomique puis changements systeme / redemarrage / sante sous rollback etendu
        activated = False
        previous_release_id: str | None = None
        system_backup_dir: str | None = None

        activation = _invoke_remote_op(
            ssh,
            remote_ops_path,
            "activate",
            ["--remote-dir", cfg.remote_dir, "--release-id", release_info.release_id],
            timeout=90,
        )
        activated = True
        previous_release_id = activation.get("previous_release_id")

        try:
            if rendered_templates is not None:
                ssh.put_bytes(json.dumps(rendered_templates).encode("utf-8"), remote_sys_json)
                helper_src = f"{cfg.remote_dir}/releases/{release_info.release_id}/backend/host/kvm-orbit-network"
                sys_res = _invoke_remote_op(
                    ssh,
                    remote_ops_path,
                    "apply-system",
                    [
                        "--remote-dir",
                        cfg.remote_dir,
                        "--release-id",
                        release_info.release_id,
                        "--system-payload-json",
                        remote_sys_json,
                        "--helper-source-path",
                        helper_src,
                    ],
                    use_sudo=True,
                    timeout=90,
                )
                system_backup_dir = sys_res.get("system_backup_dir")
            else:
                _warn_if_systemd_entrypoint_diverges(ssh)

            rs = ssh.sudo_cmd("systemctl restart kvm-orbit.service", timeout=45)
            if rs.exit_code != 0:
                raise RemoteActivationError(
                    f"Echec redemarrage kvm-orbit.service : {rs.stderr or rs.stdout}"
                )

            health = check_remote_health(ssh, expected_js_asset=release_info.main_js_asset)
        except (RemoteActivationError, SystemConfigError, HealthCheckError) as exc:
            if not args.no_auto_rollback and (previous_release_id or system_backup_dir):
                _perform_full_auto_rollback(
                    ssh=ssh,
                    remote_ops_path=remote_ops_path,
                    cfg=cfg,
                    previous_release_id=previous_release_id if activated else None,
                    system_backup_dir=system_backup_dir,
                    original_exc=exc,
                )
            raise

        # 7. Nettoyage des anciennes releases uniquement apres sante confirmee
        _invoke_remote_op(
            ssh,
            remote_ops_path,
            "prune",
            ["--remote-dir", cfg.remote_dir, "--keep-releases", str(args.keep_releases)],
            timeout=60,
        )

        print(
            json.dumps(
                {
                    "status": "ok",
                    "mode": args.command,
                    "preparation": prep_res,
                    "release": activation,
                    "system_backup_dir": system_backup_dir,
                    "tar_sha256": release_info.tar_sha256,
                    "health": health,
                },
                indent=2,
            )
        )
        return EXIT_OK
    finally:
        if lock_acquired:
            try:
                _invoke_remote_op(
                    ssh,
                    remote_ops_path,
                    "release-lock",
                    ["--remote-dir", cfg.remote_dir, "--lock-id", lock_id],
                    timeout=20,
                )
            except Exception:
                pass
        ssh.exec_cmd(
            f"rm -f {shlex.quote(remote_tar)} {shlex.quote(remote_sys_json)} {shlex.quote(remote_ops_path)}"
        )
        ssh.close()


def build_parser() -> argparse.ArgumentParser:
    default_root = Path(__file__).resolve().parents[1]
    default_support = Path(__file__).resolve().parent / "support"

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--project-root", default=str(default_root), help="Racine du projet KVM Orbit.")
    common.add_argument("--support-dir", default=str(default_support), help="Repertoire des templates systeme.")
    common.add_argument("--env-file", default="", help="Fichier .env de connexion SSH (defaut: <project-root>/.env).")
    common.add_argument("--remote-dir", default="", help="Repertoire cible sur le serveur Ubuntu.")
    common.add_argument("--staging-dir", default="", help="Repertoire de staging temporaire distant.")
    common.add_argument("--lock-ttl-seconds", type=int, default=1800, help="Expiration du verrou de deploiement (s).")
    common.add_argument("--force-unlock", action="store_true", help="Force l'acquisition si un verrou bloque.")
    common.add_argument("--dry-run", action="store_true", help="Mode simulation sans modification locale ni distante.")

    parser = argparse.ArgumentParser(description="Deploiement atomique et reversible KVM Orbit.")
    sub = parser.add_subparsers(dest="command", required=True)

    for cmd_name in ("install", "update"):
        p = sub.add_parser(cmd_name, parents=[common])
        p.add_argument("--min-free-mb", type=int, default=300, help="Espace libre minimal requis sur le serveur (Mo).")
        p.add_argument("--keep-releases", type=int, default=3, help="Nombre de releases precedentes a conserver.")
        p.add_argument("--skip-frontend-build", action="store_true", help="Ignore npm ci && npm run build.")
        p.add_argument("--skip-frontend-tests", action="store_true", help="Ignore npm test.")
        p.add_argument(
            "--allow-preserve-remote-infra",
            action="store_true",
            help="Autorise l'absence locale de infrastructure/ en preservant celle du serveur.",
        )
        p.add_argument(
            "--apply-system-changes",
            action="store_true",
            help="Valide, sauvegarde puis installe explicitement systemd, drop-in infrastructure.conf, nginx, sudoers et helper.",
        )
        p.add_argument(
            "--no-auto-rollback",
            action="store_true",
            help="Desactive le retour arriere automatique en cas d'echec post-activation.",
        )
        p.add_argument("--pip-find-links", default="", help="Repertoire local de wheels sur le serveur (optionnel).")
        p.add_argument("--pip-no-index", action="store_true", help="Passe --no-index a pip (avec --pip-find-links).")

    p_rb = sub.add_parser("rollback", parents=[common])
    p_rb.add_argument("--to", default="", help="Identifiant exact de la release a restaurer.")
    p_rb.add_argument("--list", action="store_true", help="Liste les releases de rollback disponibles.")

    sub.add_parser("status", parents=[common])
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run_deploy(args)
    except DeploymentError as exc:
        print(f"ERREUR DEPLOIEMENT ({exc.exit_code}) : {exc}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
