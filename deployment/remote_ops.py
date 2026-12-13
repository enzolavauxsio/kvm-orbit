#!/usr/bin/env python3
"""Moteur serveur autonome (stdlib uniquement) pour KVM Orbit.

Ce module s'execute :
  - directement cote serveur Ubuntu via `python3 /tmp/kvm-orbit-remote-ops-*.py --action ...`
  - directement dans les tests unitaires/integration sur `tmp_path` et mocks.

Compatibilite : Python 3.10+.
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import py_compile
import shlex
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import time
from typing import Any, Callable, Protocol, Sequence
import uuid


EXIT_OK = 0
EXIT_INTEGRITY_ERROR = 3
EXIT_REMOTE_ACTIVATION_ERROR = 5
EXIT_DEPENDENCY_ERROR = 7
EXIT_LOCK_ERROR = 8
EXIT_SYSTEM_CONFIG_ERROR = 9
EXIT_ROLLBACK_FAILED = 10


class RemoteOpError(RuntimeError):
    exit_code = EXIT_REMOTE_ACTIVATION_ERROR


class IntegrityOpError(RemoteOpError):
    exit_code = EXIT_INTEGRITY_ERROR


class DependencyOpError(RemoteOpError):
    exit_code = EXIT_DEPENDENCY_ERROR


class LockOpError(RemoteOpError):
    exit_code = EXIT_LOCK_ERROR


class SystemConfigOpError(RemoteOpError):
    exit_code = EXIT_SYSTEM_CONFIG_ERROR


class RollbackFailedOpError(RemoteOpError):
    exit_code = EXIT_ROLLBACK_FAILED


class LinkBackend(Protocol):
    """Interface d'operations sur liens symboliques (POSIX reel en production)."""

    def atomic_symlink(self, target: str, link_path: Path, *, is_dir: bool = True) -> None: ...

    def is_link(self, path: Path) -> bool: ...

    def readlink(self, path: Path) -> str | None: ...

    def unlink(self, path: Path) -> None: ...

    def after_current_switch(self, remote_dir: Path, release_id: str) -> None: ...


class PosixLinkBackend:
    """Backend POSIX reel utilisant os.symlink + os.replace pour bascule atomique."""

    def atomic_symlink(self, target: str, link_path: Path, *, is_dir: bool = True) -> None:
        link_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_link = link_path.parent / f".{link_path.name}.tmp.{uuid.uuid4().hex[:8]}"
        tmp_link.unlink(missing_ok=True)
        try:
            os.symlink(target, tmp_link, target_is_directory=is_dir)
            os.replace(tmp_link, link_path)
        except Exception:
            if tmp_link.is_symlink() or tmp_link.exists():
                tmp_link.unlink(missing_ok=True)
            raise

    def is_link(self, path: Path) -> bool:
        return path.is_symlink()

    def readlink(self, path: Path) -> str | None:
        if not path.is_symlink():
            return None
        return os.readlink(path)

    def unlink(self, path: Path) -> None:
        path.unlink(missing_ok=True)

    def after_current_switch(self, remote_dir: Path, release_id: str) -> None:
        # Sur POSIX, les liens de compatibilite pointent deja vers ../current/...
        return None


@dataclass
class SystemPaths:
    """Chemins systeme geres par --apply-system-changes (surchargeables en tests)."""

    kvm_orbit_service: Path = Path("/etc/systemd/system/kvm-orbit.service")
    kvm_orbit_dropin: Path = Path("/etc/systemd/system/kvm-orbit.service.d/infrastructure.conf")
    forwarding_service: Path = Path("/etc/systemd/system/kvm-orbit-forwarding.service")
    nginx_available: Path = Path("/etc/nginx/sites-available/kvm-orbit")
    nginx_enabled: Path = Path("/etc/nginx/sites-enabled/kvm-orbit")
    nginx_default_enabled: Path = Path("/etc/nginx/sites-enabled/default")
    sudoers_file: Path = Path("/etc/sudoers.d/kvm-orbit-network")
    network_helper: Path = Path("/usr/local/sbin/kvm-orbit-network")


MANAGED_COMPAT_LINKS: tuple[tuple[str, str, bool], ...] = (
    ("backend/app", "../current/backend/app", True),
    ("backend/.venv", "../current/backend/.venv", True),
    ("backend/tests", "../current/backend/tests", True),
    ("backend/host", "../current/backend/host", True),
    ("backend/requirements.txt", "../current/backend/requirements.txt", False),
    ("backend/pytest.ini", "../current/backend/pytest.ini", False),
    ("frontend/dist", "../current/frontend/dist", True),
    ("frontend/src/infrastructure", "../../current/frontend/src/infrastructure", True),
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write_text(target: Path, content: str, *, mode: int | None = None) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.parent / f".{target.name}.tmp.{uuid.uuid4().hex[:8]}"
    try:
        tmp_path.write_text(content, encoding="utf-8")
        if mode is not None and os.name != "nt":
            os.chmod(tmp_path, mode)
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _atomic_copy_file(src: Path, target: Path, *, mode: int | None = None) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.parent / f".{target.name}.tmp.{uuid.uuid4().hex[:8]}"
    try:
        shutil.copy2(src, tmp_path)
        if mode is not None and os.name != "nt":
            os.chmod(tmp_path, mode)
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def acquire_deploy_lock(
    remote_dir: Path,
    *,
    lock_id: str,
    release_id: str = "",
    mode: str = "update",
    ttl_seconds: int = 1800,
    force_unlock: bool = False,
) -> dict[str, Any]:
    """Acquiert un verrou atomique (O_CREAT | O_EXCL) contre les deploiements simultanes."""
    remote_dir.mkdir(parents=True, exist_ok=True)
    lock_path = remote_dir / ".deploy.lock"
    now = _utc_now()
    payload = {
        "lock_id": lock_id,
        "release_id": release_id,
        "mode": mode,
        "pid": os.getpid(),
        "started_at": now.isoformat(),
        "expires_at": (now + timedelta(seconds=ttl_seconds)).isoformat(),
    }
    raw = (json.dumps(payload, indent=2) + "\n").encode("utf-8")

    for _attempt in range(3):
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                os.write(fd, raw)
            finally:
                os.close(fd)
            return payload
        except FileExistsError as exc:
            existing_data: dict[str, Any] = {}
            is_expired = False
            try:
                existing_txt = lock_path.read_text(encoding="utf-8")
                existing_data = json.loads(existing_txt)
                exp_str = existing_data.get("expires_at")
                if exp_str:
                    exp_dt = datetime.fromisoformat(str(exp_str))
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                    is_expired = exp_dt <= _utc_now()
            except Exception:
                existing_data = {}
                is_expired = False

            if force_unlock or is_expired:
                lock_path.unlink(missing_ok=True)
                continue

            holder = (
                f"lock_id={existing_data.get('lock_id', '?')}, "
                f"mode={existing_data.get('mode', '?')}, "
                f"release={existing_data.get('release_id', '?')}, "
                f"demarre={existing_data.get('started_at', '?')}, "
                f"expire={existing_data.get('expires_at', '?')}"
            )
            raise LockOpError(
                f"Un autre deploiement est deja en cours sur {remote_dir} ({holder}). "
                f"Utilisez --force-unlock uniquement apres avoir verifie qu'aucun processus n'est actif."
            ) from exc

    raise LockOpError(f"Impossible d'acquerir le verrou de deploiement {lock_path} apres contention.")


def release_deploy_lock(remote_dir: Path, *, lock_id: str) -> bool:
    """Libere .deploy.lock uniquement s'il appartient encore au lock_id courant."""
    lock_path = remote_dir / ".deploy.lock"
    if not lock_path.exists():
        return False
    try:
        data = json.loads(lock_path.read_text(encoding="utf-8"))
    except Exception:
        return False
    if str(data.get("lock_id") or "") != lock_id:
        return False
    lock_path.unlink(missing_ok=True)
    return True


def safe_extract_tar(tar_path: Path, dest_dir: Path) -> None:
    """Extrait une archive tar.gz en bloquant path traversal et symlinks suspects."""
    dest_resolved = dest_dir.resolve()
    with tarfile.open(tar_path, mode="r:gz") as tar:
        for member in tar.getmembers():
            member_path = (dest_resolved / member.name).resolve()
            if member_path != dest_resolved and dest_resolved not in member_path.parents:
                raise IntegrityOpError(f"Chemin suspect dans l'archive : {member.name}")
            if member.issym() or member.islnk():
                raise IntegrityOpError(f"Lien symbolique interdit dans l'archive : {member.name}")
        if sys.version_info >= (3, 12):
            tar.extractall(path=dest_resolved, filter="data")
        else:
            tar.extractall(path=dest_resolved)


def verify_manifest_and_syntax(staged_dir: Path) -> int:
    """Verifie MANIFEST.sha256 et compile syntaxiquement tous les .py."""
    manifest = staged_dir / "MANIFEST.sha256"
    if not manifest.is_file():
        raise IntegrityOpError(f"MANIFEST.sha256 manquant dans {staged_dir}")

    checked = 0
    for line in manifest.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        expected_sha, rel_path = line.split("  ", 1)
        fp = staged_dir / rel_path
        if not fp.is_file():
            raise IntegrityOpError(f"Fichier declare dans MANIFEST absent : {rel_path}")
        actual_sha = _sha256_bytes(fp.read_bytes())
        if actual_sha != expected_sha:
            raise IntegrityOpError(
                f"Checksum invalide pour {rel_path} (attendu {expected_sha}, recu {actual_sha})"
            )
        if fp.suffix == ".py":
            try:
                py_compile.compile(str(fp), doraise=True)
            except py_compile.PyCompileError as exc:
                raise IntegrityOpError(f"Erreur syntaxe Python dans {rel_path} : {exc}") from exc
        checked += 1
    return checked


def _venv_bin_paths(venv_dir: Path) -> tuple[Path, Path, Path]:
    bin_dir = venv_dir / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    return bin_dir / f"python{suffix}", bin_dir / f"pip{suffix}", bin_dir / f"uvicorn{suffix}"


def build_and_verify_release_venv(
    release_dir: Path,
    *,
    python_bin: str = sys.executable,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    pip_find_links: str = "",
    pip_no_index: bool = False,
) -> dict[str, Any]:
    """Cree un .venv isole (--system-site-packages) dans release_dir et verifie les bindings libvirt."""
    exec_fn = runner or subprocess.run
    req_file = release_dir / "backend" / "requirements.txt"
    if not req_file.is_file():
        raise DependencyOpError(f"Fichier requirements.txt introuvable : {req_file}")

    venv_dir = release_dir / "backend" / ".venv"
    if venv_dir.exists():
        shutil.rmtree(venv_dir)

    venv_res = exec_fn(
        [python_bin, "-m", "venv", "--system-site-packages", str(venv_dir)],
        text=True,
        capture_output=True,
    )
    if venv_res.returncode != 0:
        detail = (venv_res.stderr or venv_res.stdout or "").strip()[-800:]
        raise DependencyOpError(f"Echec creation venv pour {release_dir.name} : {detail}")

    venv_python, venv_pip, venv_uvicorn = _venv_bin_paths(venv_dir)

    pip_cmd = [str(venv_pip), "install", "--disable-pip-version-check", "-q"]
    if pip_no_index:
        pip_cmd.append("--no-index")
    if pip_find_links:
        pip_cmd.extend(["--find-links", pip_find_links])
    pip_cmd.extend(["-r", str(req_file)])

    pip_res = exec_fn(pip_cmd, text=True, capture_output=True)
    if pip_res.returncode != 0:
        detail = (pip_res.stderr or pip_res.stdout or "").strip()[-1000:]
        raise DependencyOpError(f"Echec installation dependances pip : {detail}")

    probe_code = (
        "import importlib.util, json\n"
        "import libvirt\n"
        "for attr in ('open', 'openReadOnly', 'getVersion'):\n"
        "    if not hasattr(libvirt, attr):\n"
        "        raise RuntimeError(f'Binding libvirt incomplet : {attr} manquant')\n"
        "ver = libvirt.getVersion()\n"
        "for mod in ('fastapi', 'uvicorn', 'sqlalchemy', 'pydantic', 'pydantic_settings', 'jwt', 'paramiko'):\n"
        "    importlib.import_module(mod)\n"
        "if importlib.util.find_spec('app.infrastructure.application') is None:\n"
        "    raise RuntimeError('Module app.infrastructure.application introuvable')\n"
        "import uvicorn\n"
        "print(json.dumps({'libvirt_version': ver, 'libvirt_file': getattr(libvirt, '__file__', ''), 'uvicorn': getattr(uvicorn, '__version__', 'ok')}))\n"
    )
    probe_env = os.environ.copy()
    probe_env["PYTHONPATH"] = str(release_dir / "backend")
    chk_res = exec_fn(
        [str(venv_python), "-c", probe_code],
        env=probe_env,
        text=True,
        capture_output=True,
    )
    if chk_res.returncode != 0:
        detail = (chk_res.stderr or chk_res.stdout or "").strip()[-1000:]
        raise DependencyOpError(f"Echec verification environnement/libvirt : {detail}")

    uv_res = exec_fn([str(venv_uvicorn), "--version"], text=True, capture_output=True)
    if uv_res.returncode != 0:
        detail = (uv_res.stderr or uv_res.stdout or "").strip()[-500:]
        raise DependencyOpError(f"Binaire uvicorn inutilisable dans {venv_dir} : {detail}")

    try:
        info = json.loads((chk_res.stdout or "{}").strip().splitlines()[-1])
    except Exception:
        info = {"raw": (chk_res.stdout or "").strip()}
    info["venv_dir"] = str(venv_dir)
    return info


def backup_sqlite_db(db_path: Path, backup_dir: Path, release_id: str, keep: int) -> Path | None:
    """Effectue une sauvegarde SQLite coherente en ligne via l'API backup (jamais restauree automatiquement)."""
    if not db_path.is_file():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"kvm_manager.{release_id}.db.bak"
    tmp_target = backup_dir / f".kvm_manager.{release_id}.db.bak.tmp"
    src_conn = sqlite3.connect(str(db_path))
    dst_conn = sqlite3.connect(str(tmp_target))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()
    os.replace(tmp_target, target)

    backups = sorted(backup_dir.glob("kvm_manager.*.db.bak"), key=lambda p: p.name, reverse=True)
    for old in backups[keep:]:
        old.unlink(missing_ok=True)
    return target


def _ensure_persistent_links_in_release(
    release_dir: Path,
    remote_dir: Path,
    link_backend: LinkBackend,
) -> None:
    """Relie .env, kvm_manager.db et logs persistants dans une release isolee."""
    (remote_dir / "backend").mkdir(parents=True, exist_ok=True)
    (remote_dir / "backend" / "logs").mkdir(parents=True, exist_ok=True)

    link_backend.atomic_symlink("../../.env", release_dir / ".env", is_dir=False)
    link_backend.atomic_symlink(
        "../../../backend/kvm_manager.db",
        release_dir / "backend" / "kvm_manager.db",
        is_dir=False,
    )
    link_backend.atomic_symlink(
        "../../../backend/logs",
        release_dir / "backend" / "logs",
        is_dir=True,
    )


def _find_active_infra_root(remote_dir: Path, link_backend: LinkBackend) -> Path:
    current = remote_dir / "current"
    target = link_backend.readlink(current)
    if target:
        cand = (current.parent / target).resolve()
        if (cand / "backend" / "app" / "infrastructure").is_dir():
            return cand
    return remote_dir


def prepare_release(
    *,
    tar_path: Path | None,
    staged_dir: Path,
    remote_dir: Path,
    release_id: str,
    preserve_remote_infra: bool = False,
    keep_releases: int = 3,
    python_bin: str = sys.executable,
    pip_find_links: str = "",
    pip_no_index: bool = False,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    link_backend: LinkBackend | None = None,
) -> dict[str, Any]:
    """Extracts archive in staging, checks integrity & syntax, builds per-release venv, backs up DB."""
    lb = link_backend or PosixLinkBackend()
    remote_dir.mkdir(parents=True, exist_ok=True)

    if tar_path is not None:
        if staged_dir.exists():
            shutil.rmtree(staged_dir)
        staged_dir.mkdir(parents=True, exist_ok=True)
        safe_extract_tar(tar_path, staged_dir)

    verify_manifest_and_syntax(staged_dir)

    if preserve_remote_infra and not (staged_dir / "backend" / "app" / "infrastructure").is_dir():
        active_root = _find_active_infra_root(remote_dir, lb)
        for rel in ("backend/app/infrastructure", "backend/host", "frontend/src/infrastructure"):
            src = active_root / rel
            dst = staged_dir / rel
            if src.is_dir() and not dst.is_dir():
                shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"))
                for pyf in dst.rglob("*.py"):
                    try:
                        py_compile.compile(str(pyf), doraise=True)
                    except py_compile.PyCompileError as exc:
                        raise IntegrityOpError(f"Erreur syntaxe dans infra preservee {pyf}: {exc}") from exc

    infra_entry = staged_dir / "backend" / "app" / "infrastructure" / "application.py"
    if not infra_entry.is_file():
        raise IntegrityOpError(
            "Point d'entree app.infrastructure.application introuvable apres preparation "
            f"({infra_entry})."
        )

    releases_dir = remote_dir / "releases"
    releases_dir.mkdir(parents=True, exist_ok=True)
    release_dir = releases_dir / release_id
    if release_dir.exists():
        shutil.rmtree(release_dir)

    try:
        shutil.move(str(staged_dir), str(release_dir))
        _ensure_persistent_links_in_release(release_dir, remote_dir, lb)
        venv_info = build_and_verify_release_venv(
            release_dir,
            python_bin=python_bin,
            runner=runner,
            pip_find_links=pip_find_links,
            pip_no_index=pip_no_index,
        )
        db_bak = backup_sqlite_db(
            remote_dir / "backend" / "kvm_manager.db",
            remote_dir / "backups",
            release_id,
            keep_releases,
        )
        meta_path = release_dir / "release-meta.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {"release_id": release_id}
        meta["release_id"] = release_id
        meta["venv_verified"] = venv_info
        meta["db_backup"] = str(db_bak) if db_bak else None
        _atomic_write_text(meta_path, json.dumps(meta, indent=2) + "\n")
        return {
            "release_id": release_id,
            "release_dir": str(release_dir),
            "venv_info": venv_info,
            "db_backup": str(db_bak) if db_bak else None,
        }
    except Exception:
        shutil.rmtree(release_dir, ignore_errors=True)
        raise


def _read_current_release_id(remote_dir: Path, lb: LinkBackend) -> str | None:
    current_link = remote_dir / "current"
    target = lb.readlink(current_link)
    if target:
        return Path(target).name
    meta_file = remote_dir / "release-meta.json"
    if meta_file.is_file():
        try:
            rid = json.loads(meta_file.read_text(encoding="utf-8")).get("release_id")
            if rid:
                return str(rid)
        except Exception:
            pass
    return None


def _ensure_compat_symlinks(remote_dir: Path, release_dir: Path, lb: LinkBackend) -> list[Path]:
    """Garantit les liens de compatibilite vers ../current/... pour compatibilite directe."""
    created: list[Path] = []
    for rel_str, target, is_dir in MANAGED_COMPAT_LINKS:
        rel_in_release = release_dir / rel_str
        link_path = remote_dir / rel_str
        if rel_in_release.exists():
            was_missing = not lb.is_link(link_path) and not link_path.exists()
            lb.atomic_symlink(target, link_path, is_dir=is_dir)
            if was_missing:
                created.append(link_path)
    return created


def activate_release(
    *,
    remote_dir: Path,
    release_id: str,
    link_backend: LinkBackend | None = None,
    fault_hook: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Bascule atomiquement `current` vers releases/<release_id> sans supprimer d'actifs en amont."""
    lb = link_backend or PosixLinkBackend()
    release_dir = remote_dir / "releases" / release_id
    if not (release_dir / "backend" / "app" / "infrastructure" / "application.py").is_file():
        raise RemoteOpError(f"Release preparee incomplete (infrastructure manquante) : {release_dir}")
    if not (release_dir / "backend" / ".venv").exists():
        raise RemoteOpError(f"Release preparee incomplete (.venv manquant) : {release_dir}")

    current_link = remote_dir / "current"
    old_meta_file = remote_dir / "release-meta.json"
    old_meta_raw = old_meta_file.read_text(encoding="utf-8") if old_meta_file.is_file() else None

    # Cas 1 : l'installation utilise deja le layout current -> releases/<id>
    if lb.is_link(current_link):
        prev_id = _read_current_release_id(remote_dir, lb)
        try:
            _ensure_compat_symlinks(remote_dir, release_dir, lb)
            if fault_hook:
                fault_hook("before_current_switch")
            lb.atomic_symlink(f"releases/{release_id}", current_link, is_dir=True)
            lb.after_current_switch(remote_dir, release_id)
            if fault_hook:
                fault_hook("after_current_switch")

            meta_path = release_dir / "release-meta.json"
            new_meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {"release_id": release_id}
            new_meta["release_id"] = release_id
            new_meta["previous_release_id"] = prev_id
            new_meta["activated_at"] = _utc_now().isoformat()
            _atomic_write_text(old_meta_file, json.dumps(new_meta, indent=2) + "\n")
            return {
                "active_release_id": release_id,
                "previous_release_id": prev_id,
                "legacy_migrated": False,
                "db_backup": new_meta.get("db_backup"),
            }
        except Exception as exc:
            rb_errors: list[str] = []
            if prev_id and (remote_dir / "releases" / prev_id).is_dir():
                try:
                    lb.atomic_symlink(f"releases/{prev_id}", current_link, is_dir=True)
                    lb.after_current_switch(remote_dir, prev_id)
                    if old_meta_raw is not None:
                        _atomic_write_text(old_meta_file, old_meta_raw)
                except Exception as rb_exc:
                    rb_errors.append(str(rb_exc))
            else:
                rb_errors.append("release precedente absente pour restauration atomique")
            if rb_errors:
                raise RollbackFailedOpError(
                    f"Echec activation ({exc}) ET echec rollback ({'; '.join(rb_errors)})"
                ) from exc
            raise RemoteOpError(
                f"Echec pendant l'activation ({exc}). Retour arriere atomique vers '{prev_id}' effectue."
            ) from exc

    # Cas 2 : premiere migration d'une installation historique (dossiers reels, aucun rmtree destructif)
    has_legacy = (remote_dir / "backend" / "app").exists() or (remote_dir / "frontend" / "dist").exists()
    prev_id: str | None = None
    moved_items: list[tuple[Path, Path]] = []
    created_links: list[Path] = []

    try:
        if has_legacy:
            prev_id = f"legacy-{release_id}"
            if old_meta_raw:
                try:
                    parsed_old = json.loads(old_meta_raw)
                    if parsed_old.get("release_id"):
                        prev_id = str(parsed_old["release_id"])
                except Exception:
                    pass
            prev_dir = remote_dir / "releases" / prev_id
            if prev_dir.exists():
                prev_id = f"{prev_id}-prev"
                prev_dir = remote_dir / "releases" / prev_id
            prev_dir.mkdir(parents=True, exist_ok=True)

            for rel_str, _target, _is_dir in MANAGED_COMPAT_LINKS:
                orig_path = remote_dir / rel_str
                if orig_path.exists() and not lb.is_link(orig_path):
                    dst_in_prev = prev_dir / rel_str
                    dst_in_prev.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(orig_path), str(dst_in_prev))
                    moved_items.append((dst_in_prev, orig_path))

            _ensure_persistent_links_in_release(prev_dir, remote_dir, lb)
            if old_meta_raw is not None:
                _atomic_write_text(prev_dir / "release-meta.json", old_meta_raw)

        if fault_hook:
            fault_hook("during_legacy_migration")

        lb.atomic_symlink(f"releases/{release_id}", current_link, is_dir=True)
        created_links.append(current_link)
        created_links.extend(_ensure_compat_symlinks(remote_dir, release_dir, lb))
        lb.after_current_switch(remote_dir, release_id)

        if fault_hook:
            fault_hook("after_current_switch")

        meta_path = release_dir / "release-meta.json"
        new_meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {"release_id": release_id}
        new_meta["release_id"] = release_id
        new_meta["previous_release_id"] = prev_id
        new_meta["activated_at"] = _utc_now().isoformat()
        _atomic_write_text(old_meta_file, json.dumps(new_meta, indent=2) + "\n")
        return {
            "active_release_id": release_id,
            "previous_release_id": prev_id,
            "legacy_migrated": bool(has_legacy),
            "db_backup": new_meta.get("db_backup"),
        }
    except Exception as exc:
        rb_errors = []
        for link_p in reversed(created_links):
            try:
                lb.unlink(link_p)
            except Exception as u_exc:
                rb_errors.append(f"unlink {link_p}: {u_exc}")
        for moved_dst, orig_path in reversed(moved_items):
            try:
                if orig_path.exists() or lb.is_link(orig_path):
                    lb.unlink(orig_path)
                orig_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(moved_dst), str(orig_path))
            except Exception as m_exc:
                rb_errors.append(f"restore {orig_path}: {m_exc}")
        if prev_id:
            prev_dir = remote_dir / "releases" / prev_id
            # Nettoie uniquement si les dossiers applicatifs ont ete integralement remis a leur place
            if not rb_errors and not moved_items:
                shutil.rmtree(prev_dir, ignore_errors=True)
            elif not rb_errors:
                shutil.rmtree(prev_dir, ignore_errors=True)

        if rb_errors:
            raise RollbackFailedOpError(
                f"Echec migration/activation ({exc}) ET echec restauration ({'; '.join(rb_errors)})"
            ) from exc
        raise RemoteOpError(
            f"Echec activation initiale ({exc}). Etat anterieur integralement restaure."
        ) from exc


def rollback_release(
    *,
    remote_dir: Path,
    target_release_id: str = "",
    link_backend: LinkBackend | None = None,
) -> dict[str, Any]:
    """Bascule atomiquement `current` vers une release precedente sans toucher a la base SQLite."""
    lb = link_backend or PosixLinkBackend()
    releases_dir = remote_dir / "releases"
    if not releases_dir.is_dir():
        raise RemoteOpError(f"Aucune archive de rollback dans {releases_dir}")

    active_id = _read_current_release_id(remote_dir, lb)
    chosen = target_release_id
    if not chosen:
        meta_file = remote_dir / "release-meta.json"
        if meta_file.is_file():
            try:
                chosen = str(json.loads(meta_file.read_text(encoding="utf-8")).get("previous_release_id") or "")
            except Exception:
                chosen = ""
    if not chosen:
        candidates = sorted(
            [d.name for d in releases_dir.iterdir() if d.is_dir() and d.name != active_id],
            reverse=True,
        )
        if not candidates:
            raise RemoteOpError("Aucune release precedente disponible pour rollback.")
        chosen = candidates[0]

    target_dir = releases_dir / chosen
    if not target_dir.is_dir():
        raise RemoteOpError(f"Release de rollback introuvable : {target_dir}")
    if not (target_dir / "backend" / "app").is_dir() or not (target_dir / "backend" / ".venv").exists():
        raise RemoteOpError(f"Release de rollback incomplete (code ou .venv absent) : {target_dir}")

    _ensure_persistent_links_in_release(target_dir, remote_dir, lb)
    _ensure_compat_symlinks(remote_dir, target_dir, lb)
    lb.atomic_symlink(f"releases/{chosen}", remote_dir / "current", is_dir=True)
    lb.after_current_switch(remote_dir, chosen)

    restored_meta: dict[str, Any] = {
        "release_id": chosen,
        "previous_release_id": active_id if active_id != chosen else None,
        "restored_at": _utc_now().isoformat(),
        "restored_from": str(target_dir),
    }
    snap_meta = target_dir / "release-meta.json"
    if snap_meta.is_file():
        try:
            loaded = json.loads(snap_meta.read_text(encoding="utf-8"))
            loaded["release_id"] = chosen
            loaded["restored_at"] = restored_meta["restored_at"]
            loaded["previous_release_id"] = active_id if active_id != chosen else loaded.get("previous_release_id")
            restored_meta = loaded
        except Exception:
            pass
    _atomic_write_text(remote_dir / "release-meta.json", json.dumps(restored_meta, indent=2) + "\n")
    return restored_meta


def prune_old_releases(
    remote_dir: Path,
    *,
    keep_releases: int = 3,
    protected_ids: Sequence[str] = (),
    link_backend: LinkBackend | None = None,
) -> list[str]:
    """Supprime uniquement les anciennes releases non actives apres succes complet."""
    lb = link_backend or PosixLinkBackend()
    releases_dir = remote_dir / "releases"
    if not releases_dir.is_dir():
        return []

    protected = {p for p in protected_ids if p}
    active = _read_current_release_id(remote_dir, lb)
    if active:
        protected.add(active)
    meta_file = remote_dir / "release-meta.json"
    if meta_file.is_file():
        try:
            prev = json.loads(meta_file.read_text(encoding="utf-8")).get("previous_release_id")
            if prev:
                protected.add(str(prev))
        except Exception:
            pass

    dirs = sorted(
        [d for d in releases_dir.iterdir() if d.is_dir()],
        key=lambda d: (d.stat().st_mtime, d.name),
        reverse=True,
    )
    removed: list[str] = []
    kept = 0
    for d in dirs:
        if d.name in protected or kept < keep_releases:
            kept += 1
            continue
        shutil.rmtree(d, ignore_errors=True)
        removed.append(d.name)
    return removed


def validate_systemd_app_entrypoint(unit_text: str, dropin_text: str) -> None:
    """Verifie que l'unite systemd + son drop-in conservent app.infrastructure.application:app."""
    def extract_effective_exec(text: str) -> list[str]:
        execs: list[str] = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if line.startswith("ExecStart="):
                val = line.split("=", 1)[1].strip()
                if val == "":
                    execs.clear()
                else:
                    execs.append(val)
        return execs

    if "[Service]" not in unit_text or "[Service]" not in dropin_text:
        raise SystemConfigOpError("Section [Service] manquante dans l'unite ou le drop-in systemd.")

    unit_execs = extract_effective_exec(unit_text)
    if not unit_execs or not any("app.infrastructure.application:app" in e for e in unit_execs):
        raise SystemConfigOpError(
            "ExecStart de kvm-orbit.service doit cibler app.infrastructure.application:app."
        )

    dropin_execs = extract_effective_exec(dropin_text)
    if not dropin_execs or not any("app.infrastructure.application:app" in e for e in dropin_execs):
        raise SystemConfigOpError(
            "Le drop-in systemd infrastructure.conf ne doit pas ecraser ExecStart hors "
            "de app.infrastructure.application:app."
        )


def _backup_system_entry(
    key: str,
    target_path: Path,
    backup_dir: Path,
    lb: LinkBackend,
) -> dict[str, Any]:
    """Sauvegarde l'etat exact (absent, symlink ou fichier + mode) d'un chemin systeme."""
    if lb.is_link(target_path):
        return {
            "key": key,
            "target_path": str(target_path),
            "kind": "symlink",
            "symlink_target": lb.readlink(target_path),
            "mode": None,
            "backup_file": None,
        }
    if target_path.is_file():
        bak_name = f"{key}.bak"
        bak_path = backup_dir / bak_name
        shutil.copy2(target_path, bak_path)
        mode = target_path.stat().st_mode & 0o777
        return {
            "key": key,
            "target_path": str(target_path),
            "kind": "file",
            "symlink_target": None,
            "mode": mode,
            "backup_file": bak_name,
        }
    return {
        "key": key,
        "target_path": str(target_path),
        "kind": "absent",
        "symlink_target": None,
        "mode": None,
        "backup_file": None,
    }


def rollback_system_changes(
    backup_dir: Path,
    *,
    paths: SystemPaths | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    link_backend: LinkBackend | None = None,
    apply_live_commands: bool = True,
) -> dict[str, Any]:
    """Restaure integralement unites systemd, drop-in, Nginx, sudoers et helper depuis backup_dir."""
    exec_fn = runner or subprocess.run
    lb = link_backend or PosixLinkBackend()
    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.is_file():
        raise RollbackFailedOpError(f"Manifeste de sauvegarde systeme introuvable : {manifest_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    errors: list[str] = []
    restored_keys: list[str] = []

    for entry in manifest.get("entries", []):
        target_path = Path(entry["target_path"])
        kind = entry["kind"]
        try:
            if kind == "absent":
                if lb.is_link(target_path):
                    lb.unlink(target_path)
                elif target_path.exists():
                    target_path.unlink()
            elif kind == "symlink":
                lb.atomic_symlink(str(entry["symlink_target"]), target_path, is_dir=False)
            elif kind == "file":
                bak_file = backup_dir / str(entry["backup_file"])
                mode = entry.get("mode")
                _atomic_copy_file(bak_file, target_path, mode=int(mode) if mode is not None else None)
            restored_keys.append(str(entry["key"]))
        except Exception as exc:
            errors.append(f"{entry['key']} ({target_path}): {exc}")

    # Nettoie le repertoire drop-in s'il a ete cree par cette intervention et est vide
    dropin_parent = (paths or SystemPaths()).kvm_orbit_dropin.parent
    if manifest.get("dropin_dir_created") and dropin_parent.is_dir():
        try:
            if not any(dropin_parent.iterdir()):
                dropin_parent.rmdir()
        except Exception:
            pass

    if apply_live_commands:
        for cmd in (
            ["systemctl", "daemon-reload"],
            ["nginx", "-t"],
            ["systemctl", "reload-or-restart", "nginx"],
        ):
            try:
                res = exec_fn(cmd, text=True, capture_output=True)
                if res.returncode != 0:
                    errors.append(f"{' '.join(cmd)}: {(res.stderr or res.stdout).strip()}")
            except Exception as exc:
                errors.append(f"{' '.join(cmd)}: {exc}")

    if errors:
        raise RollbackFailedOpError(
            "Echec lors du retour arriere de la configuration systeme : " + " | ".join(errors)
        )
    return {"restored_keys": restored_keys, "backup_dir": str(backup_dir)}


def stage_validate_and_apply_system_changes(
    *,
    remote_dir: Path,
    release_id: str,
    rendered_templates: dict[str, str],
    helper_source_path: Path | None = None,
    paths: SystemPaths | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
    link_backend: LinkBackend | None = None,
    apply_live_commands: bool = True,
    visudo_bin: str = "visudo",
    nginx_bin: str = "nginx",
) -> dict[str, Any]:
    """Pre-valide, sauvegarde les fichiers/liens existants, applique puis verifie ou restaure."""
    sys_paths = paths or SystemPaths()
    exec_fn = runner or subprocess.run
    lb = link_backend or PosixLinkBackend()

    unit_text = rendered_templates.get("kvm_orbit_service", "")
    dropin_text = rendered_templates.get("infrastructure_conf", "")
    fwd_text = rendered_templates.get("forwarding_service", "")
    nginx_text = rendered_templates.get("nginx_conf", "")
    sudoers_text = rendered_templates.get("sudoers", "")

    # 1. Pre-validation avant de toucher le moindre fichier systeme actif
    validate_systemd_app_entrypoint(unit_text, dropin_text)
    if "server {" not in nginx_text or "proxy_pass" not in nginx_text:
        raise SystemConfigOpError("Configuration Nginx invalide : bloc server/proxy_pass manquant.")

    staging_sys = remote_dir / ".staging" / f"system-{release_id}"
    if staging_sys.exists():
        shutil.rmtree(staging_sys)
    staging_sys.mkdir(parents=True, exist_ok=True)

    try:
        staged_sudoers = staging_sys / "kvm-orbit-network.sudoers"
        staged_sudoers.write_text(sudoers_text, encoding="utf-8")
        vis_res = exec_fn([visudo_bin, "-cf", str(staged_sudoers)], text=True, capture_output=True)
        if vis_res.returncode != 0:
            detail = (vis_res.stderr or vis_res.stdout or "").strip()
            raise SystemConfigOpError(f"Syntaxe sudoers invalide (visudo -cf) : {detail}")

        staged_nginx = staging_sys / "kvm-orbit.nginx.conf"
        staged_nginx.write_text(nginx_text, encoding="utf-8")
        wrapper_nginx = staging_sys / "nginx-wrapper.conf"
        tmp_nginx_dir = staging_sys / "nginx-tmp"
        (tmp_nginx_dir / "body").mkdir(parents=True, exist_ok=True)
        (tmp_nginx_dir / "proxy").mkdir(parents=True, exist_ok=True)
        wrapper_nginx.write_text(
            f"pid {tmp_nginx_dir.as_posix()}/nginx.pid;\n"
            f"error_log {tmp_nginx_dir.as_posix()}/error.log;\n"
            "events {}\n"
            "http {\n"
            f"    client_body_temp_path {tmp_nginx_dir.as_posix()}/body;\n"
            f"    proxy_temp_path {tmp_nginx_dir.as_posix()}/proxy;\n"
            f"    access_log off;\n"
            f"    include {staged_nginx.as_posix()};\n"
            "}\n",
            encoding="utf-8",
        )
        ngx_pre = exec_fn([nginx_bin, "-t", "-c", str(wrapper_nginx)], text=True, capture_output=True)
        if ngx_pre.returncode != 0:
            detail = (ngx_pre.stderr or ngx_pre.stdout or "").strip()
            raise SystemConfigOpError(f"Pre-validation Nginx echouee : {detail}")

        if helper_source_path is not None:
            if not helper_source_path.is_file():
                raise SystemConfigOpError(f"Helper reseau source introuvable : {helper_source_path}")
            helper_head = helper_source_path.read_text(encoding="utf-8", errors="ignore").splitlines()[:1]
            if helper_source_path.suffix == ".py" or (helper_head and "python" in helper_head[0]):
                try:
                    py_compile.compile(str(helper_source_path), doraise=True)
                except py_compile.PyCompileError as exc:
                    raise SystemConfigOpError(f"Syntaxe helper reseau invalide : {exc}") from exc

        # 2. Sauvegarde complete de tous les fichiers/liens systeme existants AVANT modification
        backup_dir = remote_dir / "backups" / f"system-{release_id}"
        if backup_dir.exists():
            shutil.rmtree(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)

        dropin_dir_existed = sys_paths.kvm_orbit_dropin.parent.exists()
        targets: list[tuple[str, Path]] = [
            ("kvm_orbit_service", sys_paths.kvm_orbit_service),
            ("kvm_orbit_dropin", sys_paths.kvm_orbit_dropin),
            ("forwarding_service", sys_paths.forwarding_service),
            ("nginx_available", sys_paths.nginx_available),
            ("nginx_enabled", sys_paths.nginx_enabled),
            ("nginx_default_enabled", sys_paths.nginx_default_enabled),
            ("sudoers_file", sys_paths.sudoers_file),
        ]
        if helper_source_path is not None:
            targets.append(("network_helper", sys_paths.network_helper))

        entries = [_backup_system_entry(k, p, backup_dir, lb) for k, p in targets]
        manifest = {
            "release_id": release_id,
            "created_at": _utc_now().isoformat(),
            "dropin_dir_created": not dropin_dir_existed,
            "entries": entries,
        }
        _atomic_write_text(backup_dir / "manifest.json", json.dumps(manifest, indent=2) + "\n")

        # 3. Application atomique puis activation/validation live avec rollback immediat si echec
        try:
            _atomic_write_text(sys_paths.kvm_orbit_service, unit_text, mode=0o644)
            _atomic_write_text(sys_paths.kvm_orbit_dropin, dropin_text, mode=0o644)
            _atomic_write_text(sys_paths.forwarding_service, fwd_text, mode=0o644)
            _atomic_write_text(sys_paths.nginx_available, nginx_text, mode=0o644)
            if lb.is_link(sys_paths.nginx_default_enabled) or sys_paths.nginx_default_enabled.exists():
                sys_paths.nginx_default_enabled.unlink()
            lb.atomic_symlink(str(sys_paths.nginx_available), sys_paths.nginx_enabled, is_dir=False)
            if helper_source_path is not None:
                _atomic_copy_file(helper_source_path, sys_paths.network_helper, mode=0o755)
            _atomic_copy_file(staged_sudoers, sys_paths.sudoers_file, mode=0o440)

            if apply_live_commands:
                for cmd in (
                    [nginx_bin, "-t"],
                    ["systemctl", "daemon-reload"],
                    ["systemctl", "enable", "kvm-orbit.service", "kvm-orbit-forwarding.service"],
                    ["systemctl", "reload-or-restart", "nginx"],
                ):
                    res = exec_fn(cmd, text=True, capture_output=True)
                    if res.returncode != 0:
                        detail = (res.stderr or res.stdout or "").strip()
                        raise SystemConfigOpError(f"Echec commande '{' '.join(cmd)}' : {detail}")
        except Exception as apply_exc:
            rollback_system_changes(
                backup_dir,
                paths=sys_paths,
                runner=exec_fn,
                link_backend=lb,
                apply_live_commands=apply_live_commands,
            )
            raise SystemConfigOpError(
                f"Echec application configuration systeme ({apply_exc}). "
                f"Configuration systeme precedente restauree depuis {backup_dir}."
            ) from apply_exc

        return {"status": "ok", "system_backup_dir": str(backup_dir)}
    finally:
        shutil.rmtree(staging_sys, ignore_errors=True)


def _cli() -> int:
    parser = argparse.ArgumentParser(description="Operations serveur atomiques KVM Orbit.")
    parser.add_argument(
        "--action",
        required=True,
        choices=(
            "acquire-lock",
            "release-lock",
            "prepare",
            "activate",
            "rollback",
            "prune",
            "apply-system",
            "rollback-system",
        ),
    )
    parser.add_argument("--remote-dir", default="")
    parser.add_argument("--staging-dir", default="")
    parser.add_argument("--tar-path", default="")
    parser.add_argument("--release-id", default="")
    parser.add_argument("--target-release-id", default="")
    parser.add_argument("--lock-id", default="")
    parser.add_argument("--mode", default="update")
    parser.add_argument("--ttl-seconds", type=int, default=1800)
    parser.add_argument("--force-unlock", action="store_true")
    parser.add_argument("--keep-releases", type=int, default=3)
    parser.add_argument("--preserve-remote-infra", action="store_true")
    parser.add_argument("--pip-find-links", default="")
    parser.add_argument("--pip-no-index", action="store_true")
    parser.add_argument("--system-payload-json", default="")
    parser.add_argument("--helper-source-path", default="")
    parser.add_argument("--backup-dir", default="")
    args = parser.parse_args()

    try:
        rdir = Path(args.remote_dir)
        if args.action == "acquire-lock":
            res = acquire_deploy_lock(
                rdir,
                lock_id=args.lock_id,
                release_id=args.release_id,
                mode=args.mode,
                ttl_seconds=args.ttl_seconds,
                force_unlock=args.force_unlock,
            )
        elif args.action == "release-lock":
            res = {"released": release_deploy_lock(rdir, lock_id=args.lock_id)}
        elif args.action == "prepare":
            tpath = Path(args.tar_path) if args.tar_path else None
            try:
                res = prepare_release(
                    tar_path=tpath,
                    staged_dir=Path(args.staging_dir) / args.release_id,
                    remote_dir=rdir,
                    release_id=args.release_id,
                    preserve_remote_infra=args.preserve_remote_infra,
                    keep_releases=args.keep_releases,
                    pip_find_links=args.pip_find_links,
                    pip_no_index=args.pip_no_index,
                )
            finally:
                if tpath is not None:
                    tpath.unlink(missing_ok=True)
        elif args.action == "activate":
            res = activate_release(remote_dir=rdir, release_id=args.release_id)
        elif args.action == "rollback":
            res = rollback_release(remote_dir=rdir, target_release_id=args.target_release_id)
        elif args.action == "prune":
            removed = prune_old_releases(rdir, keep_releases=args.keep_releases)
            res = {"removed_releases": removed}
        elif args.action == "apply-system":
            payload_path = Path(args.system_payload_json)
            rendered = json.loads(payload_path.read_text(encoding="utf-8"))
            helper_p = Path(args.helper_source_path) if args.helper_source_path else None
            if helper_p is not None and not helper_p.is_file():
                helper_p = None
            res = stage_validate_and_apply_system_changes(
                remote_dir=rdir,
                release_id=args.release_id,
                rendered_templates=rendered,
                helper_source_path=helper_p,
            )
        elif args.action == "rollback-system":
            res = rollback_system_changes(Path(args.backup_dir))
        else:
            raise RemoteOpError(f"Action inconnue : {args.action}")

        print(json.dumps(res))
        return EXIT_OK
    except RemoteOpError as exc:
        print(f"REMOTE_OP_ERROR({exc.exit_code}): {exc}", file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(_cli())
