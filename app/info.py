"""한국 약 하나 → 성분 + 효능 + 주의사항 (일본어). 명세는 docs/info.md

주의사항은 요약하지 않는다. 아래 네 종류의 조항은 원문 줄을 모두 번역하고,
나머지 조항(부작용·상호작용 등)은 제목만 omitted로 알려 준다.
"""
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from app import messages as msg
from app import permit, prescription, translate
from app.rag import answer, docs
from app.rules import basis

CACHE = Path(__file__).resolve().parent.parent / "data/info"
ORDER = ("warning", "do_not", "consult", "pregnancy")   # 보여 주는 순서


def kind(title: str) -> str | None:
    """조항 제목 → 종류. 보여 주지 않는 조항은 None."""
    t = re.sub(r"\s+", "", title)
    if re.search("저장|보관|중지", t):   # '즉각 중지하고 상의할 것'은 복용 중 이상반응 안내
        return None
    if "경고" in t:
        return "warning"
    if "상의" in t or "신중" in t:
        return "consult"
    if "말것" in t:
        return "do_not"
    if re.search("임부|임신|수유", t):
        return "pregnancy"
    return None


def _root(xml: str | None):
    try:
        return ET.fromstring((xml or "").strip())
    except ET.ParseError:
        return None


def _lines(node) -> list[str]:
    return [t for t in (docs._clean("".join(p.itertext())) for p in node.iter("PARAGRAPH")) if t]


def _pick(titles: list[str], product: str) -> int | None:
    """한 문서가 (정제)(연고제)처럼 제형별로 나뉠 때, 제품명이 그 제형으로 끝나는 것이 하나면 그 번호."""
    base = prescription.base_key(product)
    stems = [re.sub(r"[()\[\]\s]", "", t).removesuffix("제") for t in titles]
    fit = [n for n, stem in enumerate(stems) if stem and base.endswith(stem)]
    return fit[0] if len(fit) == 1 else None


def efficacy(xml: str | None, product: str = "") -> list[str]:
    if (root := _root(xml)) is None:
        return []
    out = []
    for art in root.iter("ARTICLE"):
        title = docs._clean(art.get("title"))
        out += ([title] if title else []) + _lines(art)
    marks = [n for n, line in enumerate(out) if re.fullmatch(r"\(\s*[^()]{1,10}제\s*\)", line)]
    if len(marks) > 1 and (n := _pick([out[m] for m in marks], product)) is not None:
        out = out[:marks[0]] + out[marks[n]:(marks + [len(out)])[n + 1]]
    return out


def cautions(xml: str | None, product: str) -> tuple[list[dict], list[str]]:
    """(보여 줄 조항 [{kind, title, items}], 뺀 조항 제목)."""
    if (root := _root(xml)) is None:
        return [], []
    sections = list(root.iter("SECTION"))
    n = _pick([docs._clean(s.get("title")) for s in sections], product)
    picked = sections if n is None else [sections[n]]
    shown, omitted = [], []
    for sec in picked:
        head = docs._clean(sec.get("title"))
        for art in sec.iter("ARTICLE"):
            title = docs._clean(art.get("title"))
            full = " ".join(x for x in (head, title) if x)
            items = _lines(art)
            if not (title or items):
                continue
            if k := kind(title):
                shown.append({"kind": k, "title": full, "items": items})
            else:
                omitted.append(full)
    return sorted(shown, key=lambda c: ORDER.index(c["kind"])), omitted


def _translated(seq: str, effects: list[str], shown: list[dict]) -> tuple[dict | None, str]:
    lines = effects + [x for c in shown for x in [c["title"], *c["items"]]]
    stamp = hashlib.sha256(json.dumps([translate.VERSION, answer.model(), lines]).encode()).hexdigest()[:16]
    f = CACHE / f"{seq}-{stamp}.json"
    if f.exists():
        ja = json.loads(f.read_text(encoding="utf-8"))
    else:
        ja, status = translate.translate(lines)
        if status != "ok":
            return None, status
        permit.save(f, ja)
    it = iter(ja)
    return {"efficacy": [next(it) for _ in effects],
            "cautions": [{"kind": c["kind"], "title": next(it), "items": [next(it) for _ in c["items"]]}
                         for c in shown]}, "ok"


def _message(ja: str, ko: str) -> dict:
    return {"ja": ja, "ko": ko}


def info(item_seq: str | None = None, name: str | None = None) -> dict:
    found = None
    if not item_seq:
        if not (name or "").strip():
            return {"status": "not_found", "message": _message("薬の名前を送ってください。", "약 이름을 보내 주세요.")}
        found = prescription.resolve(name)
        item_seq = found.get("item_seq")
    if not item_seq and found.get("candidate_items"):
        return {"status": "ambiguous", "input": name, "candidates": found["candidate_items"], "total": found["total"],
                "message": _message("どのお薬ですか？ 箱や袋の名前と同じものを選んでください。",
                                    "어느 약인가요? 상자나 봉투의 이름과 같은 것을 골라 주세요.")}
    if not item_seq and found["status"] == "found":   # 성분명으로만 확정 (제품은 모름)
        return {"status": "no_product", "input": name, "ingredients": found["ingredients"], "message": _message(
            "成分は分かりましたが、製品を特定できませんでした。薬剤師さんに確認してください。",
            "성분은 알았지만 제품을 특정하지 못했습니다. 약사에게 확인하세요.")}
    p = prescription.product(item_seq) if item_seq else None
    if not p:
        return {"status": "not_found", "message": _message(
            "このお薬は見つかりませんでした。薬剤師さんに確認してください。", "이 약을 찾지 못했습니다. 약사에게 확인하세요.")}

    base = {"product": {"item_seq": p["key"], "name": p["name"], "company": p.get("company"),
                        "url": permit.PAGE.format(p["key"])},
            "ingredients": [prescription.ingredient(c) for c in p["ingredients"]],
            "unrecognized_ingredients": p.get("unmapped", []),
            "amounts": p.get("amounts") if p.get("per") else None,   # 기준 없는 분량은 보내지 않는다
            "per": p.get("per"), "per_ja": basis.ja(p.get("per"))}
    doc = permit.get(p["key"])
    effects = efficacy(doc.get("EE_DOC_DATA"), p["name"]) if doc else []
    shown, omitted = cautions(doc.get("NB_DOC_DATA"), p["name"]) if doc else ([], [])
    if not (effects or shown):
        return {"status": "no_document"} | base | {"message": _message(
            "説明書を取得できませんでした。薬剤師さんに確認してください。", "설명서를 가져오지 못했습니다. 약사에게 확인하세요.")}

    base["product"]["changed"] = doc.get("CHANGE_DATE")
    ja, status = _translated(p["key"], effects, shown)
    notes = [msg.INFO_SCOPE]
    if not effects:
        notes.append(msg.INFO_NO_EFFICACY)
    if not shown:
        notes.append(msg.INFO_NO_CAUTIONS)
    notes.append(msg.INFO_AI if status == "ok" else msg.INFO_NO_TRANSLATION)
    return {"status": "ok"} | base | {
        "translation": status, "efficacy": ja and ja["efficacy"], "cautions": ja and ja["cautions"],
        "source": {"efficacy": effects, "cautions": shown}, "omitted": omitted} | msg.notes(*notes)
