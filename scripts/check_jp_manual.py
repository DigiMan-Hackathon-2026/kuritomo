"""손으로 추가한 일본 약(seed/jp_drugs.json) 자동 검사. 약을 추가하거나 순위 규칙을 바꾼 뒤 실행한다.

  1. 입력 누락: 출처 URL · 분량 기준 · 성분별 분량
  2. 성분 이름: 사전에 없는 성분
  3. 옮겨 적기: 후생노동성 목록의 성분이 입력한 성분에 모두 들어 있는가
  4. 순위: 1위보다 목록 성분(공제 대상 = 약의 대표 성분)이 더 많이 맞는 약, 또는
           1위의 일치 성분을 모두 포함하면서 더 많이 맞고 다른 성분은 더 많지 않은 약이 아래에 있는가

실행: python3 scripts/check_jp_manual.py      (걸린 것이 있으면 종료 코드 1)
분량을 잘못 적은 것과 약학적으로 어색한 순위는 잡지 못한다.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import seed  # noqa: E402
from app.data import jp  # noqa: E402
from app.rules.normalize import normalize  # noqa: E402
from app.similar_service import similar  # noqa: E402


def check(drug: dict, listed: set[str]) -> list[str]:
    problems = [f"항목 없음: {k}" for k in ("source_url", "basis") if not drug.get(k)]
    ings = drug.get("ingredients") or []
    problems += [f"분량 없음: {i['name']}" for i in ings if not i.get("amount")]
    problems += [f"사전에 없는 성분: {i['name']}" for i in ings if not normalize(i["name"])]
    codes = {normalize(i["name"]) for i in ings} - {None}
    names = seed.ingredients()
    problems += [f"정부 목록에는 있는데 입력에 없음: {names[c]['ja']}" for c in sorted(listed - codes)]

    results = similar(name=drug["ja"]).get("kr_similar", [])
    if results:
        matched = [{m["code"] for m in r["matched"]} for r in results]
        extra = [len(r["extra"]) + len(r["extra_unknown"]) for r in results]
        for n in range(1, len(results)):
            more_listed = len(matched[n] & listed) > len(matched[0] & listed)
            dominates = matched[n] > matched[0] and extra[n] <= extra[0]
            if more_listed or dominates:
                why = "대표 성분이 더 많이 맞음" if more_listed else "일치 성분이 더 많음"
                problems.append(f"순위 확인: 1위 {results[0]['name']} 보다 {n + 1}위 {results[n]['name']} 이 {why}")
    return problems


def main():
    raw = json.loads((ROOT / "seed/jp_otc.json").read_text(encoding="utf-8"))
    listed = {jp.key(p["name"]): set(p["ingredients"]) for p in raw["products"]}
    drugs = [d for d in seed.jp_drugs().values() if isinstance(d, dict) and d.get("ingredients")]
    bad = 0
    for d in drugs:
        problems = check(d, listed.get(jp.key(d["ja"]), set()))
        bad += bool(problems)
        print(f"[{'확인 필요' if problems else '통과'}] {d['ja']}")
        for p in problems:
            print(f"      {p}")
    print(f"{len(drugs)}개 중 {len(drugs) - bad}개 통과")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
