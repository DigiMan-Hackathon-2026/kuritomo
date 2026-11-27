"""일본 약 성분 → 비슷한 한국 약. 100% 규칙 코드 (학습 없음, LLM 없음).

등급 (tier)
  same  : 성분 구성이 같음
  main  : 성분이 일부 겹침 (겹친 성분의 가중치로 순위)
  class : 겹치는 성분은 없지만 같은 약효 계열 (예: 록소프로펜 ↔ 이부프로펜) → "성분은 다릅니다"로 따로 표시

점수 = 성분 TF-IDF 코사인 유사도
  w(성분) = log((N+1)/(df+1)) + 1      N = 한국 일반약 수, df = 그 성분이 든 제품 수
  → 카페인·비타민처럼 흔한 성분은 가볍게, 드문 주성분은 무겁게 (사람이 정하지 않아도 데이터가 정함)
  cos(J,K) = Σ_{i∈J∩K} w(i)² / (‖J‖·‖K‖)

제형: 같은 제형을 먼저 보여 준다 (정제를 찾는데 파스가 위로 오지 않게). 다른 제형은 form_match=false로 표시.
생약(crude, 한방)은 비교에서 뺀다 → 생약만 있으면 status=unsupported_crude.
"""
import math

from app import seed
from app.rules import dose

# 보조 성분: 이것만 맞은 약은 주성분(진통·위장 등)이 맞은 약보다 아래로 (バファリンA → 제산제 단일제가 위로 오지 않게)
ADJUNCT = {"antacid", "vitamin", "stimulant", "sedative", "mineral", "amino_acid", "other", "enzyme"}
NOT_CLASS = {"other", "vitamin", "stimulant", "sedative", "mineral", "amino_acid", "probiotic", "enzyme"}   # 이것만 같다고 '같은 계열'로 치지 않는다


def _tokens(p: dict) -> set[str]:
    """한국 약의 성분 집합. 사전에 없는 성분도 '?이름'으로 넣어 점수 분모에 반영한다
    (생약 10종 + 멘톨인 활명수가 '멘톨 단일제'처럼 높게 나오지 않게)."""
    return set(p["ingredients"]) | {"?" + u.lower() for u in p.get("unmapped", [])}


def _weights(kr: list[dict]) -> dict[str, float]:
    n = len(kr)
    df: dict[str, int] = {}
    for p in kr:
        for c in _tokens(p):
            df[c] = df.get(c, 0) + 1
    return {c: math.log((n + 1) / (d + 1)) + 1 for c, d in df.items()} | {"_default": math.log(n + 1) + 1}


def _group(rows: list[dict], limit: int) -> list[dict]:
    """성분 구성과 제형이 같은 약은 맨 앞의 하나만 남기고 나머지는 same_composition에 센다.
    (묶지 않으면 상위 5개의 대부분이 같은 구성이었다. 함량은 묶음 안에서 다를 수 있다.)"""
    groups: dict[tuple, dict] = {}
    for r in rows:
        k = (r.pop("_comp"), r["form"])
        if k not in groups:
            groups[k] = r | {"same_composition": {"count": 0, "names": []}}
        else:
            g = groups[k]["same_composition"]
            g["count"] += 1
            if len(g["names"]) < 3:
                g["names"].append(r["name"])
    return list(groups.values())[:limit]


def _ing(code: str, w: float | None = None) -> dict:
    i = seed.ingredients()[code]
    out = {"code": code, "en": i["en"], "ko": i["ko"], "ja": i["ja"]}
    if w is not None:
        out["weight"] = round(w, 2)
    return out


def find_similar(jp_codes: list[str], kr_products: list[dict], jp_form: str | None = None,
                 top: int = 5, top_class: int = 3, jp_dose: dict[str, float] | None = None) -> dict:
    """jp_dose: 일본 약 1정당 mg {code: mg}. 점수가 같을 때 함량이 가까운 순으로 정렬하는 데만 쓴다."""
    ings = seed.ingredients()
    crude = [c for c in jp_codes if ings[c].get("crude")]
    usable = [c for c in dict.fromkeys(jp_codes) if c in ings and not ings[c].get("crude")]
    if not jp_codes:
        return {"status": "no_ingredients", "kr_similar": [], "kr_same_class": [], "kr_rx_same": []}
    if not usable:
        return {"status": "unsupported_crude", "crude": [_ing(c) for c in crude],
                "kr_similar": [], "kr_same_class": [], "kr_rx_same": []}

    otc = [p for p in kr_products if p.get("otc")]
    W = _weights(otc)
    w = lambda c: W.get(c, W["_default"])  # noqa: E731
    jset = set(usable)
    jnorm = math.sqrt(sum(w(c) ** 2 for c in jset))
    jcls = {ings[c]["cls"] for c in jset} - NOT_CLASS
    jcrude = set(crude)
    jprimary = {c for c in jset if ings[c]["cls"] not in ADJUNCT}

    direct, by_class = [], []
    for p in otc:
        kcrude = {c for c in p["ingredients"] if c in jcrude}   # 일본 약과 같은 생약 → 감점하지 않음
        kset = set(p["ingredients"]) - kcrude
        if not kset:
            continue
        form_match = None if not (jp_form and p.get("form")) else jp_form == p["form"]
        matched = jset & kset
        base = {"_comp": frozenset(_tokens(p)), "item_seq": p.get("key"), "name": p["name"], "company": p.get("company"), "form": p.get("form"),
                "form_match": form_match, "source": p.get("source"), "verified": p.get("verified", False)}
        if p.get("amounts"):
            base["amounts"] = {c: a for c, a in p["amounts"].items() if c in (matched or kset)} or None
            base["per"] = p.get("per")
        if matched:
            unknown = p.get("unmapped", [])
            knorm = math.sqrt(sum(w(c) ** 2 for c in _tokens(p) - kcrude))
            score = sum(w(c) ** 2 for c in matched) / (jnorm * knorm)
            direct.append(base | {
                "tier": "same" if kset == jset and not unknown and kcrude == jcrude else "main",
                "score": round(score, 3),
                "primary_match": bool(matched & jprimary) if jprimary else None,
                "matched": [_ing(c, w(c)) for c in usable if c in matched],
                "crude_also": [_ing(c) for c in crude if c in kcrude],
                "missing": [_ing(c) for c in usable if c not in kset],
                "extra": [_ing(c) for c in p["ingredients"] if c not in jset and c not in kcrude],
                "extra_unknown": unknown,
                "_gap": dose.gap(jp_dose or {}, dose.kr_per_unit(p.get("amounts"), p.get("per")), matched & jprimary or matched),
            })
        else:
            shared = jcls & {ings[c]["cls"] for c in kset}
            if shared:
                cov = sum(w(c) for c in jset if ings[c]["cls"] in shared) / sum(w(c) for c in jset)
                by_class.append(base | {
                    "tier": "class", "score": round(0.5 * cov, 3), "classes": sorted(shared),
                    "kr_ingredients": [_ing(c) for c in p["ingredients"]],
                })

    order = {"same": 0, "main": 1}
    rank = lambda r: (order.get(r["tier"], 2), r["primary_match"] is False, r["form_match"] is False,  # noqa: E731
                      -r["score"], 99 if r["_gap"] is None else round(r["_gap"], 1),
                      len(r.get("extra", [])) + len(r.get("extra_unknown", [])))
    direct.sort(key=rank)
    for r in direct:
        r.pop("_gap", None)
    by_class.sort(key=lambda r: (r["form_match"] is False, -r["score"]))

    # 같은 성분인데 한국에서는 전문의약품인 경우 (처방 필요) — 정보로만 알려 준다
    # 구성이 같은 것 → 많이 겹치는 것 → 다른 성분이 적은 것 순
    rx = [p for p in kr_products if p.get("rx") and not p.get("otc") and jset & set(p["ingredients"])
          and p.get("form") != "injection"]
    rx.sort(key=lambda p: (set(p["ingredients"]) != jset, -len(jset & set(p["ingredients"])),
                           len(_tokens(p) - jset), p["name"]))
    rx_same = [{"name": p["name"], "company": p.get("company"),
                "matched": [_ing(c) for c in usable if c in p["ingredients"]]} for p in rx]

    return {
        "status": "ok",
        "compared": [_ing(c, w(c)) for c in usable],
        "skipped_crude": [_ing(c) for c in crude],
        "kr_similar": _group(direct, top),
        "kr_same_class": _group(by_class, top_class),
        "kr_rx_same": rx_same[:top],
    }
