"""성분명 정규화 (한·일·영 → 성분 코드). LLM 없이 코드로만 판정한다.

처리 순서
1. NFKC (전각→반각), 소문자, 괄호 주석·[코드] 제거
2. 염·수화물·접두어 제거 (ナトリウム, 塩酸塩, 나트륨, maleate, hydrochloride, dl-, 無水, 精製 …)
3. 사전(seed/ingredients.json)의 모든 표기(ja/ko/en/별칭)와
   ① 완전 일치 → ② 가장 긴 표기부터 부분 일치
   ("イブプロフェンピコノール"이 "イブプロフェン"으로 잘못 붙지 않도록 긴 것부터 본다)
4. 못 찾으면 None → 카드에서는 '확인 불가'
"""
import re
import unicodedata
from functools import lru_cache

from app import seed

SALT_JA = r"(ナトリウム水和物|ナトリウム|カリウム|カルシウム|塩酸塩|臭化水素酸塩|リン酸塩|マレイン酸塩|フマル酸塩|クエン酸塩|硫酸塩|酒石酸塩|メシル酸塩|水和物|無水|精製|^dl-|^l-|^d-)"
SALT_KO = r"(나트륨수화물|나트륨|칼륨|칼슘|염산염|브롬화수소산염|인산염|말레산염|푸마르산염|시트르산염|황산염|타르타르산염|메실산염|글루콘산염|수화물|무수|정제|^dl-|^l-|^d-)"
SALT_EN = r"\b(sodium|potassium|calcium|hydrochloride|hcl|hydrobromide|phosphate|maleate|fumarate|citrate|sulfate|sulphate|tartrate|gluconate|mesylate|besylate|hydrate|monohydrate|dihydrate|trihydrate|sesquihydrate|anhydrous|purified)\b|^dl-|^l-|^d-"
# 식약처 표기의 원료 형태 꼬리말 ('Tocopherol Acetate Powder 50%', 'Ascorbic Acid Granules 97%', 'Microencapsulated Acetaminophen')
FORM_EN = r"\b(powder|granules?|fine granules|coated|enteric|solution|suspension|concentrate|microencapsulated|triturat(?:e|ion)|beadlets?)\b|\d+(?:\.\d+)?\s*%|\(\d+(?:\.\d+)?\s*→\s*1\)"
FORM_KO = r"(과립|세립|코팅|제피세립|제피과립|정제분말|분말|산제)?\s*\d+(?:\.\d+)?\s*%\s*(과립|세립|현탁액|에멀젼)?$|제피세립$|제피과립$|코팅$"
_SALT = re.compile("|".join([SALT_JA, SALT_KO, SALT_EN, FORM_EN, FORM_KO]))
# 염을 떼면 음이온 이름만 남는 성분(염화칼륨 → '염화')은 그 조각을 별칭으로 쓰지 않는다 (염화나트륨 오매칭 방지)
_GENERIC = {"chloride", "oxide", "iodide", "bromide", "carbonate", "bicarbonate", "hydroxide", "lactate",
            "acid", "dibasic", "hydrogen", "염화", "산화", "요오드화", "탄산", "탄산수소", "수산화", "구연산",
            "글루콘산", "젖산", "인산수소", "제이", "시트르산", "락트산", "아세트산", "초산", "塩化", "酸化", "ヨウ化", "炭酸", "炭酸水素", "水酸化",
            "クエン酸", "グルコン酸", "乳酸", "リン酸水素"}


def clean(name: str) -> str:
    n = unicodedata.normalize("NFKC", name or "").lower().strip()
    n = n.replace("메칠", "메틸").replace("에칠", "에틸")     # 식약처 옛 표기 (메칠프레드니솔론)
    n = re.sub(r"\[[^\]]*\]", "", n)          # [M040702] 같은 코드
    n = re.sub(r"[（(][^）)]*[）)]", "", n)    # (部分けん化物), (as anhydrous) 같은 주석
    return re.sub(r"\s+", " ", n).strip()


def strip_salt(name: str) -> str:
    n = clean(name)
    for _ in range(3):
        n = _SALT.sub("", n).strip(" -·・")
    return re.sub(r"\s+", " ", n).strip()


_LATIN = re.compile(r"[a-z0-9 .,'\-]+")


@lru_cache
def _aliases() -> list[tuple[str, str, re.Pattern | None]]:
    """(정규화된 표기, 코드, 영문이면 단어 경계 패턴) — 긴 표기 순.
    영문은 단어 단위로만 부분 일치시킨다: 'dexibuprofen' ⊅ 'ibuprofen', 'buspirone' ⊅ 'iron', 'hydroxyurea' ⊅ 'urea'."""
    own: dict[str, str] = {}               # 원래 표기 → 코드
    stripped: dict[str, set[str]] = {}     # 염·접두어를 뗀 표기 → 코드들
    for code, ing in seed.ingredients().items():
        names = [ing["ja"], ing["ko"], ing["en"], *ing.get("en_aliases", []), *ing.get("ja_aliases", []),
                 *ing.get("ko_aliases", [])]
        for n in names:
            if len(c := clean(n)) >= 2:
                own.setdefault(c, code)
            if len(s := strip_salt(n)) >= 2 and s not in _GENERIC:
                stripped.setdefault(s, set()).add(code)
    out = set(own.items())
    # 뗀 표기가 다른 성분의 표기와 겹치면 쓰지 않는다 (예: 'd-クロルフェニラミン' → 'クロルフェニラミン')
    out |= {(s, next(iter(cs))) for s, cs in stripped.items()
            if len(cs) == 1 and own.get(s, next(iter(cs))) == next(iter(cs))}
    return [(a, c, re.compile(rf"(?<![a-z]){re.escape(a)}(?![a-z])") if _LATIN.fullmatch(a) else None)
            for a, c in sorted(out, key=lambda p: (-len(p[0]), p[0]))]


@lru_cache(maxsize=65536)
def normalize(name: str) -> str | None:
    forms = list(dict.fromkeys(f for f in (clean(name), strip_salt(name)) if f))   # 원래 표기 먼저
    if not forms:
        return None
    table = _aliases()
    for f in forms:                      # ① 완전 일치
        for alias, code, _ in table:
            if alias == f:
                return code
    for alias, code, pat in table:       # ② 긴 표기부터 부분 일치 (2글자 표기는 오매칭 위험 → 완전 일치만)
        if len(alias) >= 3 and any((pat.search(f) if pat else alias in f) for f in forms):
            return code
    return None


def normalize_all(names: list[str]) -> list[str]:
    seen, out = set(), []
    for c in (normalize(n) for n in names):
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


def split_ingredients(text: str) -> list[str]:
    """'アセトアミノフェン、クロルフェニラミン' / 'Acetaminophen|Caffeine' / '[M1]아세트…/[M2]카페인' 분리."""
    parts = re.split(r"[、,，;|/]|\s{2,}", text or "")
    return [p.strip() for p in parts if p.strip()]


def split_panel(names: list[str] | None) -> list[str]:
    """성분표 입력을 한 성분씩 나눈다. 한 문자열에 여러 성분이 붙어 오면 모르는 성분이 가려지기 때문.
    숫자 사이의 쉼표(1,000mg)와 '/'(mg/錠)는 나누지 않는다."""
    parts = (p.strip() for n in names or [] for p in re.split(r"[、;；|\n]|(?<!\d)[,，]|[,，](?!\d)", n))
    return [p for p in parts if p]
