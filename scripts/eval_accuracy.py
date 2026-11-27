"""정확도 측정. 정답은 우리 코드의 출력이 아니라 공식 데이터에서 가져온다.

  A. 일본 제품 찾기   정답 = 후생노동성 목록의 제품명·바코드
  B. 한국 성분 연결   정답 = 식약처가 품목에 붙인 ATC 코드 (WHO 성분 분류)
  C. 검색 결과        정답 = 식약처 영문 성분명 원문 (MAIN_INGR_ENG)
  D. 처방전 약 이름   정답 = 식약처 품목의 성분

실행: python3 scripts/eval_accuracy.py      (data/raw/mfds_permit.jsonl 필요, 약 1~2분)
오타는 인위적으로 만든 것이라 실제 사진 OCR의 정확도와는 다를 수 있다.
"""
import json
import os
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import prescription as P  # noqa: E402
from app import seed  # noqa: E402
from app.data import jp, kr  # noqa: E402
from app.rules.normalize import split_ingredients  # noqa: E402
from app.similar_service import similar  # noqa: E402

N = 500
SEED = int(os.getenv("EVAL_SEED", "42"))   # 표본·오타를 바꿔 재확인할 때
RESULT: dict[str, float] = {}

# 합격 기준. (이름, 결과 키, 비교, 기준값)
CRITERIA = [
    ("A1 바코드로 정답 제품", "jan_ok", ">=", 1.0),
    ("A4 정확한 이름 → 정답 확정 (전부 되묻기 방지)", "name_ok", ">=", 1.0),
    ("A2 오타 입력 → 다른 약 확정", "typo_wrong", "<=", 0.0),
    ("A3 목록에 없는 약 → 다른 약 확정", "absent_wrong", "<=", 0.0),
    ("B1 한국 성분 연결 ↔ ATC 일치", "atc", ">=", 0.95),
    ("C1 '성분 있음' ↔ 영문 원문 일치", "has", ">=", 1.0),
    ("C2 '성분 없음' ↔ 영문 원문 일치", "lacks", ">=", 1.0),
    ("D1 처방약 품목명 → 정답 성분 확정", "rx_ok", ">=", 0.99),
    ("D2 처방약 함량·괄호 뺀 이름 → 다른 성분 확정", "rx_base_wrong", "<=", 0.0),
    ("D3 처방약 오타 이름 → 다른 성분 확정", "rx_typo_wrong", "<=", 0.0),
    ("D4 목록에 없는 처방약 → 다른 성분 확정", "rx_absent_wrong", "<=", 0.0),
]
KATA = [chr(c) for c in range(ord("ア"), ord("ン") + 1)]
SWAP = {"ソ": "ン", "ン": "ソ", "ツ": "シ", "シ": "ツ", "ロ": "口", "カ": "力", "ニ": "二", "エ": "工", "ト": "卜",
        "タ": "夕", "ハ": "八", "ァ": "ア", "ィ": "イ", "ェ": "エ", "ュ": "ユ", "ョ": "ヨ", "ッ": "ツ"}


# ───────── A. 제품 찾기 ─────────
def judge(res: dict, truth: str) -> str:
    if res["status"] == "found":
        return "정답" if jp.key(res["product"]["name"]) == truth else "다른 약 확정"
    if res["status"] == "ambiguous":
        return "후보에 정답" if truth in {jp.key(c) for c in res["candidates"]} else "후보에 없음"
    return "못 찾음"


def typo(name: str, kind: str, rng: random.Random) -> str | None:
    idx = [i for i, ch in enumerate(name) if (ch in SWAP if kind == "swap" else ch in KATA)]
    if not idx:
        return None
    i = rng.choice(idx)
    if kind == "drop":
        return name[:i] + name[i + 1:]
    new = SWAP[name[i]] if kind == "swap" else rng.choice([c for c in KATA if c != name[i]])
    return name[:i] + new + name[i + 1:]


def show(title: str, c: Counter):
    total = sum(c.values())
    print(f"  {title} ({total}건): " + " · ".join(f"{k} {v / total:.1%}" for k, v in c.most_common()))


def eval_lookup():
    rng = random.Random(SEED)
    db = jp._db()
    print("A. 일본 제품 찾기")
    c = Counter(judge(jp.lookup(jan=j), jp.key(p["name"])) for j, p in db["by_jan"].items())
    show("바코드 전체", c)
    RESULT["jan_ok"] = c["정답"] / sum(c.values())
    typos = Counter()
    keys = rng.sample(sorted(db["by_key"]), N)
    names = {k: db["by_key"][k]["name"] for k in keys}
    c = Counter(judge(jp.lookup(name=n), k) for k, n in names.items())
    show("정확한 이름", c)
    RESULT["name_ok"] = c["정답"] / sum(c.values())
    for kind, label in [("swap", "OCR 혼동 글자 1개"), ("sub", "아무 글자 1개 바뀜"), ("drop", "글자 1개 빠짐")]:
        c = Counter()
        for k, name in names.items():
            if bad := typo(name, kind, rng):
                c[judge(jp.lookup(name=bad), k)] += 1
        show(label, c)
        typos += c
    RESULT["typo_wrong"] = typos["다른 약 확정"] / sum(typos.values())
    # 목록에 없는 약: 그 제품을 데이터에서 빼고 이름으로 검색 → 다른 약으로 확정하면 안 된다
    c, examples = Counter(), []
    for k, name in names.items():
        prod, ok = db["by_key"].pop(k), jp.ocr_key(k)
        saved = db["by_ocr"][ok]
        rest = [x for x in saved if x != k]
        if rest:
            db["by_ocr"][ok] = rest
        else:
            del db["by_ocr"][ok]
        r = jp.lookup(name=name)
        db["by_key"][k], db["by_ocr"][ok] = prod, saved
        label = {"found": "다른 약 확정", "ambiguous": "후보 제시", "not_found": "못 찾음"}[r["status"]]
        c[label] += 1
        if r["status"] == "found":
            examples.append((name, r["product"]["name"], r["matched_by"]))
    show("목록에 없는 약", c)
    RESULT["absent_wrong"] = c["다른 약 확정"] / sum(c.values())
    for q, got, how in examples[:6]:
        print(f"      {q} → {got} ({how})")


# ───────── B. ATC 대조 ─────────
def eval_atc(products: list[dict]):
    print("\nB. 한국 성분 연결 ↔ ATC 코드 (성분 1개짜리 품목)")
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


# ───────── C. 검색 결과 ↔ 영문 원문 ─────────
def eval_search(products: list[dict]):
    print("\nC. 검색 결과 ↔ 식약처 영문 성분명 원문")
    ings = seed.ingredients()
    eng = {}
    for line in (ROOT / "data/raw/mfds_permit.jsonl").open(encoding="utf-8"):
        it = json.loads(line)
        eng[it["ITEM_SEQ"]] = [x.lower() for x in split_ingredients(it.get("MAIN_INGR_ENG") or "")]
    by_name = {p["name"]: p["key"] for p in products}

    def in_raw(code: str, raw: list[str]) -> bool:   # 사전의 영문 이름이 원문에 '단어'로 있는가
        names = [ings[code]["en"], *ings[code].get("en_aliases", [])]
        return any(re.search(rf"(?<![a-z]){re.escape(n.lower())}(?![a-z])", r) for n in names for r in raw)

    rng = random.Random(42)
    db = jp._db()
    demo = [m["ja"] for m in seed.jp_drugs().values() if m.get("ingredients")]
    names = demo + [db["by_key"][k]["name"] for k in rng.sample(sorted(db["by_key"]), 300)]
    c, wrong = Counter(), []
    for n in names:
        r = similar(name=n)
        for x in r.get("kr_similar", []):
            raw = eng.get(by_name.get(x["name"]), [])
            if not raw:
                continue
            for code, claimed in [(m["code"], True) for m in x["matched"]] + [(m["code"], False) for m in x["missing"]]:
                label = "있다" if claimed else "없다"
                good = in_raw(code, raw) == claimed
                c[(label, good)] += 1
                if not good:
                    wrong.append((n, x["name"], ings[code]["ko"], label, raw))
    for label in ("있다", "없다"):
        t, f = c[(label, True)], c[(label, False)]
        if t + f:
            RESULT["has" if label == "있다" else "lacks"] = t / (t + f)
            print(f"  '{label}'고 한 성분 {t + f}건 중 원문과 일치 {t / (t + f):.2%} (불일치 {f})")
    for w in list({(w[1], w[2], w[3]): w for w in wrong}.values())[:12]:
        print(f"      {w[1]} : {w[2]} '{w[3]}' ← 원문 {w[4]}")


# ───────── D. 처방전 약 이름 ─────────
def eval_prescription():
    rng = random.Random(SEED)
    idx = P._index()
    every = sorted((p for ps in idx["by_full"].values() for p in ps), key=lambda p: p["key"])
    sample = rng.sample(every, N)
    print(f"\nD. 한국 처방전 약 이름 (식약처 품목 {len(every)}개 중 {N}개)")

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
    eval_lookup()
    products = kr.products()
    eval_atc(products)
    eval_search(products)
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
