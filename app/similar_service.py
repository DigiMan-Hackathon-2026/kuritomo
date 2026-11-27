"""도일 범위의 진입점: 일본 약(제품명 / 바코드 / 성분 목록) → 비슷한 한국 약 목록 JSON.

입력은 셋 중 하나 (여럿이면 jan > name > ingredients 순):
  jan          사진 쪽에서 읽은 바코드 숫자
  name         사진 쪽에서 읽은 제품명, 또는 OCR 전문 (전문 안에서 제품명을 찾는다)
  ingredients  성분명 목록 (일/한/영 아무거나) — 사진 쪽이 성분표를 직접 읽은 경우
"""
from app import messages as msg
from app import seed
from app.data import jp, kr
from app.rules import dose
from app.rules.normalize import normalize_all, split_panel
from app.rules.similar import find_similar


def _jp_view(p: dict) -> dict:
    ings = seed.ingredients()
    return {
        "name": p["name"], "maker": p.get("maker"), "form": p.get("form"),
        "ingredients": [{"code": c, "ja": ings[c]["ja"], "en": ings[c]["en"], "ko": ings[c]["ko"],
                         "amount": (p.get("amounts") or {}).get(c), "crude": bool(ings[c].get("crude"))}
                        for c in p["ingredients"]],
        "basis": p.get("basis"),          # 분량 기준 (예: "2錠中") — 한국 약과 함량 판정은 하지 않는다
        "ingredients_ja": p.get("ingredients_ja", []),
        "ingredients_scope": p["ingredients_scope"],   # selfmed_only | full | none | input
        "note": p.get("note"), "source": p["source"], "source_url": p.get("source_url"),
        "carry_candidates": [ings[c]["ja"] for c in p["ingredients"] if ings[c].get("carry")],
    }


def _no_same(res: dict, caveat: tuple[str, str]):
    """일본 약 성분을 다 알지 못하면 same을 main으로 낮추고 이유를 붙인다."""
    for r in res.get("kr_similar", []):
        if r["tier"] == "same":
            r["tier"] = "main"
            r["caveat"], r["caveat_ja"] = caveat


def similar(name: str | None = None, jan: str | None = None, ingredients: list[str] | None = None,
            form: str | None = None) -> dict:
    if jan or name:
        hit = jp.lookup(name=name, jan=jan)
        if hit["status"] == "ambiguous":
            return {"status": "ambiguous", "candidates": hit["candidates"], "total": hit["total"],
                    "reason": hit["reason"],
                    "message": {"ja": "どの製品ですか？", "ko": "어떤 제품인가요?"} if hit["total"] > 1
                    else {"ja": "この製品ですか？", "ko": "이 제품이 맞나요?"}}
        if hit["status"] == "found":
            prod = _jp_view(hit["product"])
            res = find_similar(hit["product"]["ingredients"], kr.products(), jp_form=form or prod["form"],
                               jp_dose=dose.jp_per_unit(hit["product"].get("amounts"), prod["basis"]))
            notes = []
            if prod["ingredients_scope"] == "selfmed_only":
                notes.append(msg.SELFMED_ONLY)
                # 전체 성분을 모르므로 '같은 성분'이라고 단정하지 않는다
                _no_same(res, msg.SELFMED_CAVEAT)
            if prod["ingredients_scope"] == "none":
                res = {"status": "no_ingredients", "kr_similar": [], "kr_same_class": [], "kr_rx_same": []}
                notes.append(msg.NO_DATA)
            if hit["matched_by"] == "name_ocr":
                notes.append(msg.NAME_OCR)
            return res | {"jp": prod, "matched_by": hit["matched_by"],
                          "kr_source": kr.source_name()} | msg.notes(*notes)
        if not ingredients:
            return {"status": "not_found", "candidates": [],
                    "message": {"ja": "製品が見つかりませんでした。成分表示の面を撮ってください", "ko": "제품을 찾지 못했습니다. 성분 표시 면을 찍어 주세요"}}
    names = split_panel(ingredients)
    res = find_similar(normalize_all(names), kr.products(), jp_form=form)
    unknown = [n for n in names if not normalize_all([n])]
    notes = []
    if unknown:
        notes.append(msg.fill(msg.PANEL_UNKNOWN, ", ".join(unknown)))
        _no_same(res, msg.PANEL_CAVEAT)
    return res | {"jp": {"name": name, "ingredients_scope": "input", "unknown_ingredients": unknown},
                  "kr_source": kr.source_name()} | msg.notes(*notes)
