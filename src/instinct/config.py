"""Environment-backed local configuration."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    log_level: str = "INFO"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "instinct.sqlite3"


def load_settings() -> Settings:
    data_dir = Path(os.getenv("INSTINCT_DATA_DIR", "./data")).expanduser()
    log_level = os.getenv("INSTINCT_LOG_LEVEL", "INFO").upper()
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        log_level = "INFO"
    return Settings(data_dir=data_dir, log_level=log_level)
