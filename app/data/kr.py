"""한국 약 목록. seed/kr_otc.json (식약처 API로 만든 일반의약품 전체)이 있으면 그걸, 없으면 데모 seed.
KR_SEED=demo 이면 항상 데모 seed (단위 테스트가 실데이터에 따라 흔들리지 않게)."""
import json
import os
from functools import lru_cache

from app import seed
from app.data.forms import guess_form
from app.rules.normalize import normalize


@lru_cache
def products() -> list[dict]:
    f = seed.SEED_DIR / "kr_otc.json"
    if f.exists() and not _demo():
        data = json.loads(f.read_text(encoding="utf-8"))
        return data["products"]
    out = []
    for k, d in seed.kr_drugs().items():
        names = [i["name"] for i in d["ingredients"]]
        out.append({
            "key": k, "name": d["ko"], "company": d.get("company"),
            "otc": bool(d.get("otc")), "rx": bool(d.get("rx")),
            "form": d.get("form") or guess_form(d["ko"]),
            "ingredients": [c for c in dict.fromkeys(normalize(n) for n in names) if c],
            "ingredients_raw": names, "source": d["source"], "verified": d.get("verified", False),
        })
    return out


def _demo() -> bool:
    return os.getenv("KR_SEED") == "demo"


def source_name() -> str:
    real = (seed.SEED_DIR / "kr_otc.json").exists() and not _demo()
    return "식약처 의약품 제품 허가정보" + ("" if real else " (데모 seed)")
