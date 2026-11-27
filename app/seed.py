"""Seed 데이터 로더. 라이브 API(식약처/PMDA)가 붙기 전까지, 또 API 실패 시 폴백으로 쓴다."""
import json
from functools import lru_cache
from pathlib import Path

SEED_DIR = Path(__file__).resolve().parent.parent / "seed"


def _load(name: str) -> dict:
    data = json.loads((SEED_DIR / name).read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}


@lru_cache
def ingredients() -> dict:
    return _load("ingredients.json")


@lru_cache
def jp_drugs() -> dict:
    return _load("jp_drugs.json")


@lru_cache
def kr_drugs() -> dict:
    return _load("kr_drugs.json")
