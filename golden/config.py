"""rules.yaml, loaded once."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "rules.yaml"


@lru_cache(maxsize=1)
def rules() -> dict:
    return yaml.safe_load(PATH.read_text())
