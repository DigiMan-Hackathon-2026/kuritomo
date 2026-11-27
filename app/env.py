"""환경 변수, 없으면 프로젝트의 .env에서 읽는다."""
import os
from pathlib import Path

ENV = Path(__file__).resolve().parent.parent / ".env"


def get(name: str) -> str | None:
    if v := os.getenv(name):
        return v
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8-sig").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == name:
                return v.strip().strip("'\"") or None
    return None
