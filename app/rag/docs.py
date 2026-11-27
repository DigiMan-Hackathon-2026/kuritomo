"""식약처 허가문서(XML) → 검색용 조각. 조항(ARTICLE) 단위, 길면 문단 경계에서 나눈다."""
import html
import re
import xml.etree.ElementTree as ET

SECTIONS = {"EE": ("EE_DOC_DATA", "효능효과"), "UD": ("UD_DOC_DATA", "용법용량"), "NB": ("NB_DOC_DATA", "사용상의주의사항")}
LIMIT = 450   # 글자 수. 임베딩 모델 입력(512 토큰) 안에 들어오는 크기
URL = "https://nedrug.mfds.go.kr/pbp/CCBBB01/getItemDetail?itemSeq={}"


def _clean(s: str | None) -> str:
    s = re.sub(r"<[^>]+>", " ", html.unescape(s or ""))     # 문단 안의 표·줄바꿈 태그
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def _pieces(lines: list[str]) -> list[str]:
    """LIMIT를 넘는 한 줄은 문장 → 글자 수 순으로 자른다."""
    out = []
    for line in lines:
        while len(line) > LIMIT:
            cut = line.rfind(". ", LIMIT // 2, LIMIT)
            if cut < 0:
                cut = line.rfind(" ", 0, LIMIT)
            cut = cut + 1 if cut > 0 else LIMIT
            out.append(line[:cut].strip())
            line = line[cut:].strip()
        if line:
            out.append(line)
    return out


def _pack(lines: list[str]) -> list[str]:
    chunks, cur = [], ""
    for p in _pieces(lines):
        if cur and len(cur) + len(p) + 1 > LIMIT:
            chunks.append(cur)
            cur = ""
        cur = f"{cur}\n{p}" if cur else p
    return chunks + ([cur] if cur else [])


def parse(xml: str, kind: str) -> list[dict]:
    """XML 1개 → [{section, title, text}]. 효능·용법은 짧아서 합치고, 주의사항은 조항별로 둔다."""
    if not (xml or "").strip():
        return []
    root = ET.fromstring(xml.strip())
    articles = []
    for sec in root.iter("SECTION"):
        head = _clean(sec.get("title"))
        for art in sec.iter("ARTICLE"):
            title = " ".join(x for x in (head, _clean(art.get("title"))) if x)
            body = [t for t in (_clean("".join(p.itertext())) for p in art.iter("PARAGRAPH")) if t]
            if title or body:
                articles.append((title, body))
    label = SECTIONS[kind][1]
    if kind != "NB":
        lines = [x for title, body in articles for x in ([title] if title else []) + body]
        return [{"section": label, "title": "", "text": t} for t in _pack(lines)]
    return [{"section": label, "title": title, "text": t}
            for title, body in articles for t in (_pack(body) or [""])]


def chunks(item: dict) -> list[dict]:
    return [c for kind, (field, _) in SECTIONS.items() for c in parse(item.get(field), kind)]
