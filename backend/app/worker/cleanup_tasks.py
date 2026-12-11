from __future__ import annotations

import logging
import shutil
import time
from pathlib import Path

from app.config import settings
from app.worker.celery_app import celery_app

logger = logging.getLogger(__name__)


def purge_old_temp_entries(base_dir: Path, ttl_hours: int) -> int:
    """Hapus subfolder/file di temp_storage yang lebih tua dari ttl_hours."""
    if not base_dir.exists():
        return 0
    cutoff = time.time() - (ttl_hours * 3600)
    removed = 0
    for entry in base_dir.iterdir():
        try:
            if entry.stat().st_mtime < cutoff:
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=True)
                else:
                    entry.unlink(missing_ok=True)
                removed += 1
        except Exception as exc:
            logger.warning("Gagal membersihkan %s: %s", entry, exc)
    return removed


@celery_app.task(name="app.worker.cleanup_tasks.cleanup_expired_temp_storage")
def cleanup_expired_temp_storage() -> dict:
    removed = purge_old_temp_entries(
        Path(settings.temp_storage_dir),
        settings.temp_cleanup_ttl_hours,
    )
    return {"removed_entries": removed}

