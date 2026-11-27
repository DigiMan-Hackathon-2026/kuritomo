"""식약처 허가문서(효능·용법·주의사항) → seed/kr_docs.json (RAG 원문)

실행 (.env의 MFDS_API_KEY 필요):
  python scripts/fetch_kr_docs.py                  # 저장돼 있는 시연용 제품의 문서를 다시 받기
  python scripts/fetch_kr_docs.py 200902301 …      # 품목기준코드를 직접 지정 (기존 문서에 추가)
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
import fetch_kr_otc as mfds  # noqa: E402
from app import permit  # noqa: E402
from app.rag import docs  # noqa: E402

DST = ROOT / "seed/kr_docs.json"
def main():
    mfds.load_env()
    key = os.getenv("MFDS_API_KEY")
    if not key:
        sys.exit("MFDS_API_KEY가 없습니다 (.env.example 참고)")
    extra = sys.argv[1:]
    saved = json.loads(DST.read_text(encoding="utf-8"))["products"] if DST.exists() else {}
    seqs = extra or list(saved)
    if not seqs:
        sys.exit("품목기준코드를 지정하세요")
    products = dict(saved)   # 받지 못한 제품은 저장본을 남긴다
    failed = []
    for n, seq in enumerate(seqs, 1):
        it = permit.fetch(key, seq, tries=3, timeout=60)
        found = docs.chunks(it) if it else []
        if not found:
            failed.append(seq)
            continue
        products[seq] = {"name": " ".join((it.get("ITEM_NAME") or "").split()), "company": it.get("ENTP_NAME"),
                         "changed": it.get("CHANGE_DATE"), "url": permit.PAGE.format(seq), "chunks": found}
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
