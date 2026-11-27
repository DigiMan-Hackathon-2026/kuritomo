"""scripts/ingredients_table.tsv → seed/ingredients.json

열: code · ja · en(INN) · ko · cls · flags(crude,carry) · en_aliases(;) · ja_aliases(;) · ko_aliases(;)
실행: python scripts/build_ingredients.py && python scripts/build_jp_otc.py && python scripts/fetch_kr_otc.py --build
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTE = ("성분 사전: 일본명(JAN) · 영문 INN · 한국명(식약처 표기) · 약효 계열. 원본은 scripts/ingredients_table.tsv. "
        "일본: 후생노동성 공표 리스트(R8.11) 성분 104종 전체 + 데모 약 전체 성분. "
        "한국: 식약처 일반의약품(2026-11-27 수집)에서 많이 나오는 생약 외 성분. ko_aliases = 식약처 옛 표기·이표기. "
        "verified=false: 일본어 이름은 일부만 JAN DB와 대조. crude=생약(한방) → 비교 대상 아님. carry=반입 주의 후보(근거 확인 전).")
SRC, DST = ROOT / "scripts/ingredients_table.tsv", ROOT / "seed/ingredients.json"


def main():
    out = {"_note": NOTE, "_verified": False}
    for line in SRC.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line.strip():
            continue
        code, ja, en, ko, cls, flags, ea, ja2, ko2 = (line.split("\t") + [""] * 9)[:9]
        if code in out:
            raise SystemExit(f"중복 코드: {code}")
        d = {"ja": ja, "en": en, "ko": ko, "cls": cls}
        for k, v in (("en_aliases", ea), ("ja_aliases", ja2), ("ko_aliases", ko2)):
            if v:
                d[k] = v.split(";")
        for fl in filter(None, flags.split(",")):
            d[fl] = True
        out[code] = d
    DST.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out) - 2}종 → {DST.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
