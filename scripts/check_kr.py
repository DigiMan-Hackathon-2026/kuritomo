"""데모 약을 실데이터(seed/kr_otc.json)로 돌려 결과를 한눈에 본다.
실행: python scripts/check_kr.py [제품명 …]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.data import kr  # noqa: E402
from app.similar_service import similar  # noqa: E402

DEMO = ["ロキソニンS", "イブクイック頭痛薬DX", "バファリンA", "パブロンゴールドA〈錠〉", "ロイヒつぼ膏", "キャベジンコーワα", "新セデス錠",
        "イブA錠", "キャベジンコーワαプラス", "太田胃散A<錠剤>", "サロンパス", "ベンザブロックLプレミアムDX", "サンテFXネオ", "液体ムヒS2a",
        "ロキソニソS", "いけだや葛根湯"]


def main():
    print(f"한국 데이터: {kr.source_name()} · {len(kr.products())}개\n")
    for name in sys.argv[1:] or DEMO:
        r = similar(name=name)
        print(f"■ {name} → {r['status']}" + (f" ({r.get('matched_by')})" if r.get("matched_by") else ""))
        if r["status"] != "ok":
            print()
            continue
        print("  비교 성분:", ", ".join(i["ko"] for i in r["compared"]))
        for x in r["kr_similar"][:5]:
            amt = ", ".join(f"{k} {v}" for k, v in (x.get("amounts") or {}).items())
            print(f"  [{x['tier']:4}] {x['score']:.3f} {x['name']} ({x.get('company')})"
                  f" 일치 {len(x['matched'])} · 없음 {len(x['missing'])} · 추가 {len(x['extra']) + len(x.get('extra_unknown', []))}"
                  + (f" · 제형 다름" if x["form_match"] is False else "") + (f" · {amt}" if amt else ""))
        for x in r["kr_same_class"][:3]:
            print(f"  [class] {x['score']:.3f} {x['name']} — {', '.join(i['ko'] for i in x['kr_ingredients'])}")
        if r["kr_rx_same"]:
            print("  전문약:", ", ".join(x["name"] for x in r["kr_rx_same"][:3]))
        print()


if __name__ == "__main__":
    main()
