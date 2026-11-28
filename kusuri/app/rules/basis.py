"""성분 분량의 기준('이 약 100mL 중', '1정615.04밀리그램') → 일본어 표기."""
import re
import unicodedata

_UNITS = {"밀리리터": "mL", "ml": "mL", "밀리그램": "mg", "mg": "mg", "그램": "g", "그람": "g", "g": "g",
          "정": "錠", "캡슐": "カプセル", "캅셀": "カプセル", "포": "包", "환": "丸", "매": "枚", "바이알": "バイアル",
          "병": "本", "앰플": "アンプル", "앰풀": "アンプル", "관": "管", "프리필드시린지": "シリンジ"}
_BASIS = re.compile(r"\s*(?:이\s*약\s*)?(\d+(?:,\d{3})*(?:\.\d+)?)\s*(" + "|".join(_UNITS) + ")", re.I)


def ja(basis: str | None) -> str | None:
    """'1정(110mg) 중' → '1錠'. 앞부분이 '숫자+단위'가 아니면 None (원문을 그대로 보여 준다)."""
    m = _BASIS.match(unicodedata.normalize("NFKC", basis or ""))
    return f"{m.group(1)}{_UNITS[m.group(2).lower()]}" if m else None
