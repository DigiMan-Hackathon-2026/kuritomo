"""일본 약 조회: 제품명 / 바코드(JAN) → 제품 + 성분 코드.

데이터: seed/jp_otc.json (후생노동성 공표 리스트, 세제 대상 성분만)
      + seed/jp_drugs.json (데모 약 수동 보충, 전체 성분)
사진 읽기는 이 모듈 범위가 아니다. 사진 쪽에서 읽은 '글자'(제품명·바코드·OCR 전문)를 받는다.
"""
import json
import re
import unicodedata
from functools import lru_cache

from app import seed
from app.data.forms import guess_form
from app.rules.normalize import normalize

_BRACKETS = re.compile(r"[\s〈〉＜＞<>\[\]【】「」『』()（）・･]")


def key(name: str) -> str:
    return _BRACKETS.sub("", unicodedata.normalize("NFKC", name or "")).lower()


# OCR이 자주 헷갈리는 글자 → 한쪽으로 통일 (오타 비교 단계에서만 사용)
_OCR = str.maketrans({"ソ": "ン", "ツ": "シ", "口": "ロ", "力": "カ", "二": "ニ", "工": "エ", "卜": "ト",
                      "一": "ー", "ｰ": "ー", "-": "ー", "夕": "タ", "八": "ハ", "0": "o",
                      "ァ": "ア", "ィ": "イ", "ゥ": "ウ", "ェ": "エ", "ォ": "オ", "ャ": "ヤ", "ュ": "ユ", "ョ": "ヨ",
                      "ッ": "シ", "α": "a", "β": "b"})


def ocr_key(name: str) -> str:
    return key(name).translate(_OCR)


# 포장의 분류 표시와 수량 표기 (제품명이 아닌 부분)
_PACK = re.compile(r"【[^】]*】|(?:指定)?第\s*[0-9一二三]\s*類医薬品|"
                   r"[0-9]+(?:\.[0-9]+)?\s*(?:錠|カプセル|包|枚|本|個|ml|g)(?![a-z])", re.I)


def clean_pack(name: str) -> str:
    return _PACK.sub(" ", unicodedata.normalize("NFKC", name or ""))


@lru_cache(maxsize=None)
def _bigrams(s: str) -> frozenset:
    return frozenset(s[i:i + 2] for i in range(len(s) - 1)) or frozenset([s])


def _dice(a: str, b: str) -> float:
    x, y = _bigrams(a), _bigrams(b)
    return 2 * len(x & y) / (len(x) + len(y))


def similarity(a: str, b: str) -> float:
    """1 - Damerau-Levenshtein 거리(인접 글자 교환 포함) / 긴 길이."""
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            c = a[i - 1] != b[j - 1]
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + c)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return 1 - prev[-1] / max(len(a), len(b), 1)


@lru_cache
def _db() -> dict:
    raw = json.loads((seed.SEED_DIR / "jp_otc.json").read_text(encoding="utf-8"))
    by_key, by_jan = {}, {}
    for p in raw["products"]:
        prod = {
            "name": p["name"], "maker": p.get("maker"), "jans": [j["jan"] for j in p["jans"]],
            "ingredients": p["ingredients"], "ingredients_ja": p["ingredients_ja"],
            "ingredients_scope": "selfmed_only", "form": guess_form(p["name"]), "source": raw["_source"],
        }
        by_key[key(p["name"])] = prod
        for j in prod["jans"]:
            by_jan[j] = prod
    # 수동 보충: 전체 성분이 있으면 덮어쓰고, 리스트에 없는 약은 새로 추가
    for mk, m in seed.jp_drugs().items():
        k = key(m["ja"])
        base = by_key.get(k)
        full = [i["name"] for i in m.get("ingredients", [])]
        amounts = {normalize(i["name"]): i.get("amount") for i in m.get("ingredients", []) if normalize(i["name"])}
        if base and full:
            base.update(ingredients=[c for c in dict.fromkeys(normalize(n) for n in full) if c],
                        ingredients_ja=full, ingredients_scope="full", form=m.get("form") or base["form"],
                        amounts=amounts, basis=m.get("basis"), source_url=m.get("source_url"),
                        source=f'{base["source"]} + {m["source"]}', manual_key=mk, note=m.get("note"))
        elif base:
            base.update(form=m.get("form") or base["form"], manual_key=mk)
        else:
            by_key[k] = {"name": m["ja"], "maker": None, "jans": [], "manual_key": mk,
                         "ingredients": [c for c in dict.fromkeys(normalize(n) for n in full) if c],
                         "ingredients_ja": full, "ingredients_scope": "full" if full else "none",
                         "amounts": amounts, "basis": m.get("basis"), "source_url": m.get("source_url"),
                         "form": m.get("form"), "source": m["source"], "note": m.get("note")}
    by_ocr = {}
    for k in by_key:
        by_ocr.setdefault(ocr_key(k), []).append(k)
    return {"by_key": by_key, "by_jan": by_jan, "by_ocr": by_ocr, "source": raw["_source"]}


def _fuzzy(name: str, limit: int, cutoff: float = 0.75) -> list[tuple[float, str]]:
    """오타 후보: 입력 전체와 4글자 이상 조각을 제품명과 비교. (유사도, 제품키) 높은 순.
    2글자 겹침(Dice) 상위 200개를 추린 뒤 Damerau-Levenshtein으로 순위를 매긴다."""
    db = _db()
    cleaned = clean_pack(name)
    pieces = {ocr_key(cleaned)} | {ocr_key(t) for t in re.split(r"[\s、,，。/【】\[\]()（）「」]+", cleaned) if len(key(t)) >= 4}
    scored: dict[str, float] = {}
    for piece in filter(None, pieces):
        pool = sorted(db["by_ocr"], key=lambda m: -_dice(piece, m))[:200]
        for m in pool:
            r = similarity(piece, m)
            if r >= cutoff:
                for k in db["by_ocr"][m]:
                    scored[k] = max(scored.get(k, 0), r)
    return sorted(((r, k) for k, r in scored.items()), key=lambda x: (-x[0], len(x[1]), x[1]))[:limit]


def _greek(s: str) -> list[str]:
    return re.findall(r"[αβ]", key(s))


def lookup(name: str | None = None, jan: str | None = None, limit: int = 5) -> dict:
    """status: found | ambiguous | not_found.

    확정(found)하는 경우는 셋뿐이다. 나머지는 후보를 돌려주고 사용자에게 되묻는다(ambiguous).
      ① 바코드 일치 (jan)
      ② 제품명 일치 (name_exact)  — 분류 표시·수량 표기를 지운 뒤의 일치 포함
      ③ OCR 혼동 글자만 다른 제품명이 딱 하나 (name_ocr)
    근거: 앞부분·부분·유사도 일치까지 확정하면 목록에 없는 약의 26%가 다른 약으로 확정됐다.
    후보 순서: 앞부분 일치(prefix) → 입력 안에 든 제품명(in_text) → 비슷한 이름(fuzzy)
    """
    db = _db()
    if jan:
        j = re.sub(r"\D", "", jan)
        if j in db["by_jan"]:
            return {"status": "found", "product": db["by_jan"][j], "matched_by": "jan"}
    if not name:
        return {"status": "not_found", "candidates": []}
    forms = [name, clean_pack(name)]
    for f in forms:
        if key(f) in db["by_key"]:
            return {"status": "found", "product": db["by_key"][key(f)], "matched_by": "name_exact"}
    for f in forms:
        same = db["by_ocr"].get(ocr_key(f), []) if key(f) else []
        # α·β는 영문자와 구별되는 별개 제품명일 수 있어(喘妙錠α ↔ 喘妙錠A) 확정하지 않고 되묻는다
        if len(same) == 1 and _greek(f) == _greek(same[0]):
            return {"status": "found", "product": db["by_key"][same[0]], "matched_by": "name_ocr"}
    q = key(clean_pack(name))
    if not q:
        return {"status": "not_found", "candidates": []}
    pref = sorted((k for k in db["by_key"] if k.startswith(q)), key=lambda k: (len(k), k))
    inside = sorted((k for k in db["by_key"] if len(k) >= 4 and k in q), key=lambda k: (-len(k), k))
    fz = [k for _, k in _fuzzy(name, limit)] if not pref else []
    found = list(dict.fromkeys(pref + inside + fz))
    if not found:
        return {"status": "not_found", "candidates": []}
    return {"status": "ambiguous", "candidates": [db["by_key"][k]["name"] for k in found[:limit]],
            "total": len(found), "reason": "prefix" if pref else "in_text" if inside else "fuzzy"}
