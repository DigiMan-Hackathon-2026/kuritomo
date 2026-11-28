"""식약처 의약품 제품 허가정보 API → seed/kr_otc.json

준비: 공공데이터포털 '식품의약품안전처_의약품 제품 허가정보'(15095677) 활용신청
      (개발계정 자동승인, 하루 10,000건) → .env 의 MFDS_API_KEY
실행:
  python scripts/fetch_kr_otc.py --probe     # 첫 1건 필드 출력 (응답 형식 확인)
  python scripts/fetch_kr_otc.py             # ① 수집 → data/raw/mfds_permit.jsonl  ② 변환 → seed/kr_otc.json
  python scripts/fetch_kr_otc.py --build     # ②만 다시 (성분 사전 고친 뒤. API 호출 없음)

① 수집: 상세 API(getDrugPrdtPrmsnDtlInq08)를 100건씩, 필요한 필드만 저장. 끊기면 이어 받는다.
② 변환: 완제의약품 · 취소 안 된 품목 · 수출 전용 제외.
   일반의약품은 전부, 전문의약품은 사전 성분이 하나라도 있으면 저장 ("같은 성분 전문약" 안내용).
외부 패키지 없음 (urllib).
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app.data.forms import guess_form  # noqa: E402
from app.rules import basis  # noqa: E402
from app.rules.normalize import normalize, split_ingredients  # noqa: E402

BASE = "https://apis.data.go.kr/1471000/DrugPrdtPrmsnInfoService08"
OP = "getDrugPrdtPrmsnDtlInq08"
RAW = ROOT / "data/raw/mfds_permit.jsonl"
DST = ROOT / "seed/kr_otc.json"
DST_RX = ROOT / "seed/kr_rx.json"      # 약 이름 확인에 쓰는 전문의약품 전체
RX_FIELDS = ["key", "name", "company", "form", "ingredients", "ingredients_raw", "unmapped", "amounts", "per"]
KEEP = ["ITEM_SEQ", "ITEM_NAME", "ITEM_ENG_NAME", "ENTP_NAME", "ETC_OTC_CODE", "MAKE_MATERIAL_FLAG",
        "CANCEL_NAME", "MAIN_ITEM_INGR", "MAIN_INGR_ENG", "MATERIAL_NAME", "TOTAL_CONTENT",
        "BAR_CODE", "ATC_CODE", "NARCOTIC_KIND_CODE"]
UNIT = {"밀리그램": "mg", "그램": "g", "마이크로그램": "μg", "밀리리터": "mL", "리터": "L", "국제단위": "IU", "단위": "U"}


# 원료 하나에 두 성분이 적힌 이름: '아목시실린·클라불란산칼륨(4:1)'
_COMBINED = re.compile(r"[·ㆍ]|[:\-](?=\s*(?:클라불|Clavul))")


def load_env():
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def call(key: str, page: int, rows: int, op: str = OP, tries: int = 4) -> dict:
    q = urllib.parse.urlencode({"serviceKey": key, "pageNo": page, "numOfRows": rows, "type": "json"}, safe="%")
    for i in range(tries):
        try:
            with urllib.request.urlopen(f"{BASE}/{op}?{q}", timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # 일시 오류(타임아웃·5xx·잘린 응답)는 재시도
            if i == tries - 1:
                raise
            print(f"\n  page {page} 재시도 ({e.__class__.__name__})")
            time.sleep(2 * (i + 1))


def items(resp: dict) -> tuple[list[dict], int]:
    body = resp.get("body") or resp.get("response", {}).get("body", {})
    its = body.get("items") or []
    if isinstance(its, dict):
        its = its.get("item") or []
        its = [its] if isinstance(its, dict) else its
    return its, int(body.get("totalCount") or 0)


def amounts(material: str) -> tuple[dict[str, str], str | None]:
    """'총량 : 1정 중|성분명 : 아세트아미노펜|분량 : 300|단위 : 밀리그램|…;…' → ({code: '300mg'}, '1정 중')

    분량은 기준(총량)과 함께만 의미가 있다. 첫 기준의 분량만 쓰고, 기준이 없거나
    같은 단위의 기준이 둘 이상이라 어느 것인지 알 수 없으면(두 종류의 정제 등) 분량을 버린다."""
    rows = []
    for part in (material or "").split(";"):
        f = dict(kv.split(" : ", 1) for kv in part.split("|") if " : " in kv)
        name, qty = (f.get("성분명") or "").strip(), (f.get("분량") or "").strip()
        code = normalize(name) if name else None
        if code and qty:
            q = re.sub(r"\.0+$|(\.\d*?)0+$", r"\1", qty)
            unit = (f.get("단위") or "").strip()
            rows.append((" ".join((f.get("총량") or "").split()), code, q + UNIT.get(unit, unit)))
    if not rows or not (per := rows[0][0]):
        return {}, None
    if any(other != per and basis.ja(other) == basis.ja(per) for other, _, _ in rows):
        return {}, None
    out: dict[str, str] = {}
    for other, code, amount in rows:
        if other == per:
            out.setdefault(code, amount)
    return out, per


def to_product(it: dict) -> dict | None:
    """API 1건 → 우리 형식. 취소·원료의약품·수출 전용이면 None."""
    cancel = it.get("CANCEL_NAME") or ""
    if cancel and cancel != "정상":
        return None
    if (it.get("MAKE_MATERIAL_FLAG") or "완제의약품") != "완제의약품":
        return None
    name = re.sub(r"\s+", " ", it.get("ITEM_NAME") or "").strip()   # 원문에 줄바꿈이 섞인 품목명이 있다
    if "수출용" in name:
        return None
    kind = it.get("ETC_OTC_CODE") or it.get("SPCLTY_PBLC") or ""
    otc, rx = "일반" in kind, "전문" in kind
    split = lambda s: [x.strip() for n in split_ingredients(s) for x in _COMBINED.split(n) if x.strip()]  # noqa: E731
    raw_en = split(it.get("MAIN_INGR_ENG") or "")
    raw_ko = split(it.get("MAIN_ITEM_INGR") or it.get("ITEM_INGR_NAME") or "")
    codes = list(dict.fromkeys(c for c in (normalize(n) for n in raw_en + raw_ko) if c))
    p = {
        "key": str(it.get("ITEM_SEQ") or ""), "name": name, "company": it.get("ENTP_NAME"),
        "otc": otc, "rx": rx, "form": guess_form(name),
        "ingredients": codes, "ingredients_raw": [re.sub(r"^\[[^\]]*\]", "", n) for n in (raw_ko or raw_en)],
        "unmapped": [n for n in (raw_en or raw_ko) if not normalize(n)],
        "source": "식약처 의약품 제품 허가정보", "verified": True,
    }
    am, per = amounts(it.get("MATERIAL_NAME") or "")
    if am:
        p["amounts"], p["per"] = am, per
    if it.get("ATC_CODE"):
        p["atc"] = it["ATC_CODE"]
    if it.get("BAR_CODE"):
        p["barcodes"] = it["BAR_CODE"].split(",")
    return p


def fetch(key: str, rows: int, max_pages: int):
    RAW.parent.mkdir(parents=True, exist_ok=True)
    lines = RAW.read_text(encoding="utf-8").splitlines() if RAW.exists() else []
    page = len(lines) // rows + 1
    if len(lines) % rows:  # 페이지 중간에서 끊겼으면 그 페이지부터 다시
        RAW.write_text("".join(l + "\n" for l in lines[: (page - 1) * rows]), encoding="utf-8")
    if page > 1:
        print(f"이어 받기: page {page}부터")
    with RAW.open("a", encoding="utf-8") as f:
        while page <= max_pages:
            its, total = items(call(key, page, rows))
            if not its:
                break
            for it in its:
                f.write(json.dumps({k: it.get(k) for k in KEEP}, ensure_ascii=False) + "\n")
            f.flush()
            print(f"page {page}/{-(-total // rows)} ({min(page * rows, total)}/{total})", end="\r", flush=True)
            if page * rows >= total:
                break
            page += 1
            time.sleep(0.2)
    print(f"\n수집 끝 → {RAW.relative_to(ROOT)}")


def build():
    day = time.strftime("%Y-%m-%d", time.localtime(RAW.stat().st_mtime))   # 변환한 날이 아니라 받은 날
    out, rx_all, seen = [], [], set()
    for line in RAW.open(encoding="utf-8"):
        it = json.loads(line)
        if it.get("ITEM_SEQ") in seen:
            continue
        seen.add(it.get("ITEM_SEQ"))
        p = to_product(it)
        if p and (p["otc"] or (p["rx"] and p["ingredients"])):
            out.append(p)
        if p and p["rx"]:
            rx_all.append({k: p[k] for k in RX_FIELDS if k in p})
    DST_RX.write_text(json.dumps({"_source": "식약처 의약품 제품 허가정보 (" + day + ")",
                                  "products": rx_all}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"전문의약품 전체 {len(rx_all)}개 → {DST_RX.relative_to(ROOT)}")
    DST.write_text(json.dumps({"_source": "식약처 의약품 제품 허가정보 (" + day + ")",
                               "products": out}, ensure_ascii=False), encoding="utf-8")
    otc = [p for p in out if p["otc"]]
    unm: dict[str, int] = {}
    for p in otc:
        for u in p["unmapped"]:
            unm[u] = unm.get(u, 0) + 1
    full = sum(1 for p in otc if not p["unmapped"])
    print(f"{len(out)}개 → {DST.relative_to(ROOT)} (일반 {len(otc)} · 전문 {len(out) - len(otc)})")
    print(f"일반약 중 성분 전부 매핑 {full} ({full * 100 // max(len(otc), 1)}%) · 사전에 없는 성분 {len(unm)}종")
    top = sorted(unm.items(), key=lambda x: -x[1])[:30]
    print("많이 나오는 미매핑 성분:", ", ".join(f"{n}({c})" for n, c in top))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--build", action="store_true", help="수집 없이 원본 → seed/kr_otc.json 변환만")
    ap.add_argument("--rows", type=int, default=100)
    ap.add_argument("--max-pages", type=int, default=2000)
    a = ap.parse_args()
    if a.build:
        return build()
    load_env()
    key = os.getenv("MFDS_API_KEY")
    if not key:
        sys.exit("MFDS_API_KEY가 없습니다 (.env.example 참고)")
    if a.probe:
        its, total = items(call(key, 1, 1))
        print("totalCount:", total)
        print(json.dumps([{k: i.get(k) for k in KEEP} for i in its[:1]], ensure_ascii=False, indent=2))
        return
    fetch(key, a.rows, a.max_pages)
    build()


if __name__ == "__main__":
    main()
