"""Deploydan keyin SQLite yo'qolmasin — volume, migratsiya, startup zaxira."""

from __future__ import annotations

import logging
import os
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)
TZ = ZoneInfo(os.getenv("TZ", "Asia/Tashkent"))

DEFAULT_DATA_DIR = "/data"
_STARTUP_BACKUP_KEEP = max(5, int(os.getenv("STARTUP_BACKUP_KEEP", "30")))
BASE_DIR = Path(__file__).resolve().parent


def has_railway_volume() -> bool:
    return bool((os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "") or "").strip())


def resolve_db_path(default_filename: str = "navbatchi.db") -> Path:
    """Volume → DATABASE_DIR → Railway /data → lokal data/."""
    data_dir = (os.getenv("DATABASE_DIR", "") or os.getenv("DATA_DIR", "")).strip()
    if data_dir:
        root = Path(data_dir)
    elif (mount := (os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "") or "").strip()):
        root = Path(mount)
    elif os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("RAILWAY_SERVICE_ID"):
        root = Path(DEFAULT_DATA_DIR)
    else:
        root = BASE_DIR / "data"
    root.mkdir(parents=True, exist_ok=True)
    return root / default_filename


def migrate_legacy_db(target_path: Path) -> str | None:
    """Eski data/navbatchi.db ni volume ga ko'chirish."""
    target = target_path.resolve()
    if target.is_file() and target.stat().st_size > 512:
        return None

    candidates = [
        BASE_DIR / "data" / target.name,
        Path("/app/data") / target.name,
        Path("data") / target.name,
    ]
    for src in candidates:
        try:
            src = src.resolve()
        except OSError:
            continue
        if src == target or not src.is_file() or src.stat().st_size < 1:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
        log.warning("DB migratsiya: %s -> %s", src, target)
        return str(src)
    return None


def _prune_backups(directory: str, prefix: str, keep: int) -> None:
    try:
        names = sorted(
            (n for n in os.listdir(directory) if n.startswith(prefix) and n.endswith(".db")),
            reverse=True,
        )
    except OSError:
        return
    for old in names[keep:]:
        try:
            os.remove(os.path.join(directory, old))
        except OSError:
            pass


def startup_sqlite_backup(db_path: Path) -> str | None:
    if not db_path.is_file():
        return None
    backup_dir = db_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(TZ).strftime("%Y%m%d_%H%M%S")
    dest = backup_dir / f"startup_{stamp}.db"
    try:
        shutil.copy2(db_path, dest)
        log.info("Startup zaxira: %s", dest)
        _prune_backups(str(backup_dir), "startup_", _STARTUP_BACKUP_KEEP)
        return str(dest)
    except OSError as exc:
        log.error("Startup zaxira xato: %s", exc)
        return None


def bootstrap_persistence(db_path: Path | None = None) -> dict:
    path = (db_path or resolve_db_path()).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    migrated_from = migrate_legacy_db(path)
    backup_file = startup_sqlite_backup(path)
    volume = has_railway_volume()
    on_railway = bool(os.getenv("RAILWAY_ENVIRONMENT") or os.getenv("RAILWAY_SERVICE_ID"))
    if on_railway and not volume:
        log.critical(
            "RAILWAY VOLUME YO'Q — restart/deploy dan keyin ma'lumot o'chadi! "
            "Railway: Service -> Volumes -> Add -> Mount path /data, DATABASE_DIR=/data"
        )
    return {
        "db_path": path,
        "volume": volume,
        "migrated_from": migrated_from,
        "startup_backup": backup_file,
    }


def persistence_status_line(db_path: Path) -> str:
    vol = has_railway_volume()
    mount = os.getenv("RAILWAY_VOLUME_MOUNT_PATH", "") or "—"
    size = db_path.stat().st_size if db_path.is_file() else 0
    return (
        f"DB: {db_path} ({size // 1024} KB) · "
        f"Volume: {'OK' if vol else 'YOQ'} ({mount})"
    )
