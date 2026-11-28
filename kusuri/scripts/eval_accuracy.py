"""정확도 측정. 정답은 우리 코드의 출력이 아니라 공식 데이터에서 가져온다.

  A. 한국 성분 연결   정답 = 식약처가 품목에 붙인 ATC 코드 (WHO 성분 분류)
  B. 약 이름 확인     정답 = 식약처 품목의 성분

실행: python3 scripts/eval_accuracy.py
오타는 인위적으로 만든 것이라 실제 사진 OCR의 정확도와는 다를 수 있다.
"""
import os
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import prescription as P  # noqa: E402
from app.data import kr  # noqa: E402

N = 500
SEED = int(os.getenv("EVAL_SEED", "42"))   # 표본·오타를 바꿔 재확인할 때
RESULT: dict[str, float] = {}

# 합격 기준. (이름, 결과 키, 비교, 기준값)
CRITERIA = [
    ("A1 한국 성분 연결 ↔ ATC 일치", "atc", ">=", 0.95),
    ("B1 품목명 → 정답 성분 확정", "rx_ok", ">=", 0.99),
    ("B2 함량·괄호 뺀 이름 → 다른 성분 확정", "rx_base_wrong", "<=", 0.0),
    ("B3 오타 이름 → 다른 성분 확정", "rx_typo_wrong", "<=", 0.0),
    ("B4 목록에 없는 약 → 다른 성분 확정", "rx_absent_wrong", "<=", 0.0),
]
def show(title: str, c: Counter):
    total = sum(c.values())
    print(f"  {title} ({total}건): " + " · ".join(f"{k} {v / total:.1%}" for k, v in c.most_common()))


# ───────── A. ATC 대조 ─────────
def eval_atc(products: list[dict]):
    print("A. 한국 성분 연결 ↔ ATC 코드 (성분 1개짜리 품목)")
    groups: dict[str, Counter] = defaultdict(Counter)
    for p in products:
        atc = (p.get("atc") or "").strip()
        if len(atc) == 7 and len(p["ingredients_raw"]) == 1 and len(p["ingredients"]) == 1:
            groups[atc][p["ingredients"][0]] += 1
    multi = {a: c for a, c in groups.items() if sum(c.values()) > 1}
    total = sum(sum(c.values()) for c in multi.values())
    agree = sum(c.most_common(1)[0][1] for c in multi.values())
    mixed = {a: c for a, c in multi.items() if len(c) > 1}
    RESULT["atc"] = agree / total
    print(f"  ATC {len(multi)}종 · 품목 {total}개 중 같은 ATC에서 같은 성분으로 연결: {agree / total:.2%}")
    print(f"  성분이 갈리는 ATC {len(mixed)}종:")
    for a, c in sorted(mixed.items(), key=lambda x: -sum(x[1].values()))[:15]:
        print(f"      {a}: {dict(c)}")


# ───────── B. 약 이름 확인 ─────────
def eval_prescription():
    rng = random.Random(SEED)
    idx = P._index()
    every = sorted((p for ps in idx["by_full"].values() for p in ps), key=lambda p: p["key"])
    sample = rng.sample(every, N)
    print(f"\nB. 약 이름 확인 (식약처 품목 {len(every)}개 중 {N}개)")

    def verdict(res, p):
        if res["status"] != "found":
            return {"ambiguous": "되묻기", "not_found": "못 찾음"}[res["status"]]
        got = (frozenset(i["code"] for i in res["ingredients"]),
               tuple(sorted(u.lower() for u in res["unrecognized_ingredients"])))
        return "정답" if got == P._signature(p) else "다른 성분 확정"

    def run(label, key, pairs):
        c = Counter(verdict(P.resolve(q), p) for q, p in pairs)
        show(label, c)
        if key:
            RESULT[key] = c["다른 성분 확정"] / sum(c.values())
        return c

    c = run("품목명", None, [(p["name"], p) for p in sample])
    RESULT["rx_ok"] = c["정답"] / N
    run("함량·괄호 뺀 이름", "rx_base_wrong", [(b, p) for p in sample if (b := P.base_key(p["name"]))])
    typos = []
    for p in sample:
        b = P.base_key(p["name"])
        if len(b) >= 4:
            i = rng.randrange(len(b) - 1)
            bad = b[:i] + b[i + 1:] if rng.random() < 0.5 else b[:i] + b[i + 1] + b[i] + b[i + 2:]
            if bad != b and bad not in idx["by_base"]:
                typos.append((bad, p))
    run("글자 1개 빠짐·뒤바뀜", "rx_typo_wrong", typos)
    pairs = []
    c = Counter()
    for p in sample:                       # 같은 이름의 품목을 모두 빼고 검색
        f, b = P.full_key(p["name"]), P.base_key(p["name"])
        saved = idx["by_full"].pop(f, None), idx["by_base"].pop(b, None)
        c[verdict(P.resolve(p["name"]), p)] += 1
        if saved[0] is not None:
            idx["by_full"][f] = saved[0]
        if saved[1] is not None:
            idx["by_base"][b] = saved[1]
    show("목록에서 뺀 이름", c)
    RESULT["rx_absent_wrong"] = c["다른 성분 확정"] / sum(c.values())


def main():
    eval_atc(kr.products())
    eval_prescription()
    print("\n판정")
    failed = 0
    for name, k, op, goal in CRITERIA:
        v = RESULT.get(k)
        ok = v is not None and (v >= goal if op == ">=" else v <= goal)
        failed += not ok
        print(f"  [{'합격' if ok else '불합격'}] {name}: " + ("측정 안 됨" if v is None else f"{v:.2%}") + f" (기준 {op} {goal:.0%})")
    print(f"  {len(CRITERIA) - failed}/{len(CRITERIA)} 합격")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
