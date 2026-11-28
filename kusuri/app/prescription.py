"""약 이름 → 제품과 성분.

입력은 사진 담당이 읽어 준 글자(약 이름 목록 또는 전문). 사진 읽기는 이 모듈 범위가 아니다.

약 이름을 확정하는 경우 (나머지는 후보를 돌려주거나 '못 찾음')
  ① product_name   식약처 품목명과 일치, 또는 괄호·함량을 뺀 이름이 일치하고 그 이름의 품목들이 같은 성분
  ② ingredient_name 이름에서 제형(정·캡슐·연고…)을 뗀 것이 사전의 성분명과 정확히 일치 (예: 록소프로펜나트륨정)
"""
import json
import re
import unicodedata
from functools import lru_cache

from app import messages as msg
from app import seed
from app.data import kr
from app.rules.fuzzy import dice, similarity
from app.rules.normalize import _aliases, clean, strip_salt

_SUFFIX = re.compile(r"(서방정|장용정|연질캡슐|경질캡슐|캡슐|캅셀|점안액|현탁액|외용액|주사액|시럽|연고|크림|로션|패취|패치|과립|정|겔|액|산|주)$")
_DOSE = re.compile(r"\d+(?:\.\d+)?\s*(?:밀리그램|밀리그람|마이크로그램|밀리리터|그램|그람|mg|mcg|μg|ml|g|%|퍼센트)"
                   r"(?:\s*/\s*\d*(?:\.\d+)?\s*(?:밀리그램|밀리그람|밀리리터|mg|ml|g)?)?", re.I)
_NOT_DRUG = {"일정", "안정", "지정", "수정", "결정", "고정", "측정", "인정", "약정", "총액", "금액", "잔액", "부담액",
             "청구액", "본인부담액", "합산", "계산"}


def full_key(name: str) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", name or "")).lower()


def base_key(name: str) -> str:
    """괄호 설명과 함량을 뺀 이름."""
    n = unicodedata.normalize("NFKC", name or "")
    n = re.sub(r"\([^()]*\)|\[[^\]]*\]", "", re.sub(r"\([^()]*\([^()]*\)[^()]*\)", "", n))
    n = _DOSE.sub("", n)
    return re.sub(r"\d+(?:\.\d+)?$", "", re.sub(r"\s+", "", n)).lower()


def extract(text: str) -> list[str]:
    """OCR 전문에서 약 이름처럼 보이는 단어(제형으로 끝남)를 뽑는다.
    띄어쓰기가 들어간 이름은 놓칠 수 있다. 가능하면 사진 쪽이 약 이름 목록(drugs)을 넘기는 것이 좋다."""
    out = []
    for tok in re.split(r"[\s,;|·]+", unicodedata.normalize("NFKC", text or "")):
        b = base_key(tok)
        m = _SUFFIX.search(b)
        if m and len(b) - len(m.group()) >= 2 and b not in _NOT_DRUG:
            out.append(tok)
    return list(dict.fromkeys(out))


CANDIDATES = 10   # 고를 수 있게 돌려주는 제품 수


@lru_cache
def _index() -> dict:
    products = {p["key"]: p for p in kr.products()}
    rx_file = seed.SEED_DIR / "kr_rx.json"
    if rx_file.exists() and not kr._demo():
        for p in json.loads(rx_file.read_text(encoding="utf-8"))["products"]:
            products.setdefault(p["key"], p)
    by_full, by_base = {}, {}
    for p in products.values():
        by_full.setdefault(full_key(p["name"]), []).append(p)
        if b := base_key(p["name"]):
            by_base.setdefault(b, []).append(p)
    return {"by_key": products, "by_full": by_full, "by_base": by_base}


@lru_cache
def _exact_alias() -> dict[str, str]:
    return {a: c for a, c, _ in _aliases()}


def product(item_seq: str) -> dict | None:
    return _index()["by_key"].get(item_seq)


def _item(p: dict) -> dict:
    return {"item_seq": p["key"], "name": p["name"], "company": p.get("company")}


def _numbers(name: str) -> set[str]:
    """괄호 설명을 뺀 이름의 숫자 (함량 확인용)."""
    n = re.sub(r"\([^()]*\)", "", unicodedata.normalize("NFKC", name or ""))
    return {x.rstrip("0").rstrip(".") if "." in x else x for x in re.findall(r"\d+(?:\.\d+)?", n)}


def ingredient(code: str) -> dict:
    i = seed.ingredients()[code]
    return {"code": code, "ko": i["ko"], "ja": i["ja"], "en": i["en"], "cls": i["cls"]}


def _signature(p: dict) -> tuple:
    return frozenset(p["ingredients"]), tuple(sorted(u.lower() for u in p.get("unmapped", [])))


def _found(query: str, how: str, ps: list[dict]) -> dict:
    p = ps[0]
    unknown = p.get("unmapped", [])
    same_amount = len({json.dumps(x.get("amounts"), sort_keys=True) for x in ps}) == 1
    # 성분이 같아 이름은 확정돼도, 함량이 다른 제품이 섞여 있으면 품목은 정하지 않는다
    fit = [x for x in ps if _numbers(query) <= _numbers(x["name"])]
    pick = {"item_seq": fit[0]["key"]} if len(fit) == 1 else \
        {"item_seq": None, "candidate_items": [_item(x) for x in (fit or ps)[:CANDIDATES]], "total": len(fit or ps)}
    return pick | {"input": query, "status": "found", "matched_by": how, "name": p["name"],
            "ingredients": [ingredient(c) for c in p["ingredients"]], "unrecognized_ingredients": unknown,
            "complete": bool(p["ingredients"]) and not unknown,
            "amounts": p.get("amounts") if same_amount else None, "per": p.get("per") if same_amount else None}


def _ambiguous(query: str, ps: list[dict]) -> dict:
    by_name = {}
    for p in ps:
        by_name.setdefault(p["name"], p)
    first = list(by_name.values())
    return {"input": query, "status": "ambiguous", "candidates": list(by_name)[:5], "total": len(by_name),
            "candidate_items": [_item(p) for p in first[:CANDIDATES]]}


def resolve(query: str) -> dict:
    """한국 약 이름 하나 → 성분."""
    idx = _index()
    for table, k in (("by_full", full_key(query)), ("by_base", base_key(query))):
        ps = idx[table].get(k)
        if ps and len({_signature(p) for p in ps}) == 1:
            return _found(query, "product_name", ps)
        if ps:
            return _ambiguous(query, ps)
    b = base_key(query)
    stem = _SUFFIX.sub("", b)
    if stem != b:
        alias = _exact_alias()
        code = alias.get(clean(stem)) or alias.get(strip_salt(stem))
        if code:
            return {"input": query, "status": "found", "matched_by": "ingredient_name", "name": query, "item_seq": None,
                    "ingredients": [ingredient(code)], "unrecognized_ingredients": [], "complete": True,
                    "amounts": None, "per": None}
    if len(b) < 3:
        return {"input": query, "status": "not_found"}
    pool = sorted(idx["by_base"], key=lambda k: -dice(b, k))[:100]
    near = sorted(((similarity(b, k), k) for k in pool), key=lambda x: (-x[0], x[1]))
    close = [idx["by_base"][k][0] for r, k in near if r >= 0.75][:5]
    if close:
        return _ambiguous(query, close)
    return {"input": query, "status": "not_found"}


def analyze(drugs: list[str] | None = None, text: str | None = None) -> dict:
    names = [n for n in (drugs or extract(text or "")) if n and n.strip()]
    if not names:
        return {"status": "no_drugs", "drugs": [],
                "message": {"ja": "お薬の名前が読み取れませんでした。もう一度撮ってみてくださいね。", "ko": "약 이름을 읽지 못했습니다"}}
    found = [resolve(n) for n in names]
    notes = [msg.RX_COUNT]
    if not drugs:
        notes.append(msg.RX_FROM_TEXT)
    if any(not x.get("complete") for x in found):
        notes.append(msg.RX_INCOMPLETE)
    return {"status": "ok", "drugs": found, "source": kr.source_name()} | msg.notes(*notes)
