"""후생노동성 셀프메디케이션 세제 대상 품목 리스트(엑셀) → seed/jp_otc.json

실행: pip install openpyxl && python scripts/build_jp_otc.py
원본: https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/0000124853.html (매월 갱신 → data/raw/ 에 최신판을 넣고 다시 실행)
출력: 제품(販売名) 단위로 묶은 목록. 바코드(JAN)는 포장 단위마다 다르므로 jans 리스트로 둔다.
주의: 리스트의 '有効成分名'은 세제 대상 성분만 적혀 있다 (전체 성분표 아님) → ingredients_scope = "selfmed_only"
"""
import glob
import json
import re
import sys
import unicodedata
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.rules.normalize import normalize  # noqa: E402


def main():
    files = sorted(glob.glob(str(ROOT / "data/raw/mhlw_selfmed_*.xlsx")))
    if not files:
        sys.exit("data/raw/mhlw_selfmed_*.xlsx 가 없습니다")
    products, unmapped = {}, {}
    for f in files:
        kind = "switch" if "nonswitch" not in f else "nonswitch"
        for ws in openpyxl.load_workbook(f, read_only=True).worksheets:
            ver = None
            for r in ws.iter_rows(values_only=True):
                if not r or len(r) < 8:
                    continue
                if ver is None and isinstance(r[-1], str) and re.match(r"R\d+\.\d+", r[-1]):
                    ver = re.match(r"R\d+\.\d+", r[-1]).group()
                if not isinstance(r[1], int):
                    continue
                _, _, name, jan, pack, seller, maker, ings, *rest = r
                name = unicodedata.normalize("NFKC", str(name)).strip()
                p = products.setdefault(name, {
                    "name": name, "maker": maker, "seller": seller, "list": kind,
                    "ingredients_ja": [], "ingredients": [], "jans": [],
                })
                if jan and str(jan).strip() not in {j["jan"] for j in p["jans"]}:
                    p["jans"].append({"jan": str(jan).strip(), "pack": pack})
                for raw in re.split(r"[、,，]", ings or ""):
                    raw = raw.strip()
                    if not raw or raw in p["ingredients_ja"]:
                        continue
                    p["ingredients_ja"].append(raw)
                    code = normalize(raw)
                    if code:
                        if code not in p["ingredients"]:
                            p["ingredients"].append(code)
                    else:
                        unmapped[raw] = unmapped.get(raw, 0) + 1
            if ver:
                version = ver
    out = {
        "_source": "厚生労働省 セルフメディケーション税制対象品目一覧 " + version,
        "_source_url": "https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/0000124853.html",
        "_ingredients_scope": "selfmed_only (세제 대상 성분만. 전체 성분표 아님)",
        "products": sorted(products.values(), key=lambda p: p["name"]),
    }
    dst = ROOT / "seed/jp_otc.json"
    dst.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    n_jan = sum(len(p["jans"]) for p in products.values())
    print(f"{len(products)} products, {n_jan} JAN codes → {dst.relative_to(ROOT)} ({dst.stat().st_size // 1024}KB)")
    print(f"unmapped ingredients: {len(unmapped)}", unmapped if unmapped else "")


if __name__ == "__main__":
    main()
