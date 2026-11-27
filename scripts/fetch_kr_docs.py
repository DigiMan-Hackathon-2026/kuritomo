"""식약처 허가문서(효능·용법·주의사항) → seed/kr_docs.json (RAG 원문)

실행 (.env의 MFDS_API_KEY 필요):
  python scripts/fetch_kr_docs.py                  # 데모 일본 약의 검색 결과에 나오는 한국 약
  python scripts/fetch_kr_docs.py 200902301 …      # 품목기준코드를 직접 지정 (기존 문서에 추가)
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import fetch_kr_otc as mfds  # noqa: E402
from app.rag import docs  # noqa: E402
from app.similar_service import similar  # noqa: E402

DST = ROOT / "seed/kr_docs.json"
# 판매 순위를 반영해 고른 시연용 일본 약
DEMO_JP = ["イブA錠", "ロキソニンS", "イブクイック頭痛薬DX", "ベンザブロックLプレミアムDX", "キャベジンコーワαプラス",
           "太田胃散A<錠剤>", "サロンパス", "ロイヒつぼ膏", "サンテFXネオ", "液体ムヒS2a"]


def demo_targets() -> list[str]:
    seqs = []
    for name in DEMO_JP:
        r = similar(name=name)
        if r["status"] != "ok":
            sys.exit(f"{name}: {r['status']}")
        seqs += [x["item_seq"] for x in r["kr_similar"] + r["kr_same_class"]]
    return list(dict.fromkeys(seqs))


def fetch(key: str, seq: str) -> dict | None:
    q = urllib.parse.urlencode({"serviceKey": key, "pageNo": 1, "numOfRows": 3, "type": "json", "item_seq": seq}, safe="%")
    for i in range(3):
        try:
            with urllib.request.urlopen(f"{mfds.BASE}/{mfds.OP}?{q}", timeout=60) as r:
                its, _ = mfds.items(json.loads(r.read().decode("utf-8")))
            return next((it for it in its if str(it.get("ITEM_SEQ")) == seq), None)
        except Exception as e:
            if i == 2:
                raise
            print(f"  {seq} 재시도 ({e.__class__.__name__})")
            time.sleep(2 * (i + 1))


def main():
    mfds.load_env()
    key = os.getenv("MFDS_API_KEY")
    if not key:
        sys.exit("MFDS_API_KEY가 없습니다 (.env.example 참고)")
    extra = sys.argv[1:]
    seqs = extra or demo_targets()
    products = json.loads(DST.read_text(encoding="utf-8"))["products"] if extra and DST.exists() else {}
    failed = []
    for n, seq in enumerate(seqs, 1):
        it = fetch(key, seq)
        found = docs.chunks(it) if it else []
        if not found:
            failed.append(seq)
            continue
        products[seq] = {"name": " ".join((it.get("ITEM_NAME") or "").split()), "company": it.get("ENTP_NAME"),
                         "changed": it.get("CHANGE_DATE"), "url": docs.URL.format(seq), "chunks": found}
        print(f"{n}/{len(seqs)} {products[seq]['name']} · 조각 {len(found)}")
        time.sleep(0.2)
    DST.write_text(json.dumps({"_source": "식약처 의약품 제품 허가정보 (" + time.strftime("%Y-%m-%d") + ")",
                               "products": products}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    total = sum(len(p["chunks"]) for p in products.values())
    print(f"{len(products)}개 제품 · 조각 {total} → {DST.relative_to(ROOT)}")
    if failed:
        print("문서를 받지 못한 품목:", ", ".join(failed))


if __name__ == "__main__":
    main()
