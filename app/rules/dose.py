"""함량 문자열 → 1정(1캡슐·1포)당 mg. 정렬 보조용으로만 쓴다 (함량 판정은 하지 않는다).

점수가 같은 한국 약이 수십 개일 때(아스피린 단일제 등) 일본 약과 1정당 함량이 가까운 것을 먼저 보여 준다.
예: バファリンA 660mg/2錠 = 330mg/정 → 바이엘아스피린정 500mg이 심혈관용 100mg보다 위.
"""
import math
import re
import unicodedata

_UNIT = {"mg": 1.0, "g": 1000.0, "μg": 0.001, "µg": 0.001, "mcg": 0.001,
         "밀리그램": 1.0, "밀리그람": 1.0, "그램": 1000.0, "마이크로그램": 0.001}
_JP_COUNT = re.compile(r"^(\d+)\s*(錠|カプセル|包|丸|個|本|枚)中$")
_KR_ONE = re.compile(r"(?:^|[^\d.])1\s*(정|캡슐|연질캡슐|포|환|병|앰플|정제)")


def mg(s: str | None) -> float | None:
    m = re.match(r"^\s*([\d.]+)\s*([a-zA-Zμµ가-힣]+)", unicodedata.normalize("NFKC", s or "").replace("μ", "μ"))
    if not m or m.group(2) not in _UNIT:
        return None
    try:
        return float(m.group(1)) * _UNIT[m.group(2)]
    except ValueError:
        return None


def jp_per_unit(amounts: dict | None, basis: str | None) -> dict[str, float]:
    m = _JP_COUNT.match(unicodedata.normalize("NFKC", basis or "").strip())
    if not (m and amounts):
        return {}
    n = int(m.group(1))
    return {c: v / n for c, a in amounts.items() if (v := mg(a))}


def kr_per_unit(amounts: dict | None, per: str | None) -> dict[str, float]:
    if not (amounts and per and _KR_ONE.search(per)):
        return {}
    return {c: v for c, a in amounts.items() if (v := mg(a))}


def gap(jp: dict[str, float], kr: dict[str, float], codes) -> float | None:
    """겹친 성분들의 |log2(한국/일본)| 평균. 비교할 수 없으면 None."""
    xs = [abs(math.log2(kr[c] / jp[c])) for c in codes if jp.get(c) and kr.get(c)]
    return sum(xs) / len(xs) if xs else None
