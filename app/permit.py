"""식약처 허가문서를 품목 하나씩 받아 data/permit에 저장한다.
키가 없거나 호출이 실패하면 저장해 둔 문서를 쓴다. 예외 메시지에는 키가 든 주소가 섞일 수 있어 남기지 않는다."""
import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from app import env

URL = "https://apis.data.go.kr/1471000/DrugPrdtPrmsnInfoService08/getDrugPrdtPrmsnDtlInq08"
PAGE = "https://nedrug.mfds.go.kr/pbp/CCBBB01/getItemDetail?itemSeq={}"   # 사람이 보는 원문
CACHE = Path(__file__).resolve().parent.parent / "data/permit"
TTL = 7 * 24 * 3600   # 이보다 오래된 저장본은 다시 받는다
KEEP = ("ITEM_SEQ", "ITEM_NAME", "ENTP_NAME", "CHANGE_DATE", "EE_DOC_DATA", "UD_DOC_DATA", "NB_DOC_DATA")


def fetch(key: str, seq: str, tries: int = 2, timeout: int = 20) -> dict | None:
    """API에서 한 품목. 그 품목이 없으면 None, 호출이 끝까지 실패하면 예외."""
    q = urllib.parse.urlencode({"serviceKey": key, "pageNo": 1, "numOfRows": 3, "type": "json", "item_seq": seq}, safe="%")
    for i in range(tries):
        try:
            with urllib.request.urlopen(f"{URL}?{q}", timeout=timeout) as r:
                data = json.loads(r.read().decode("utf-8"))
            break
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(1)
    body = data.get("body") or data.get("response", {}).get("body", {})
    items = body.get("items") or []
    if isinstance(items, dict):
        items = items.get("item") or []
        items = [items] if isinstance(items, dict) else items
    return next(({k: it.get(k) for k in KEEP} for it in items if str(it.get("ITEM_SEQ")) == seq), None)


def get(seq: str) -> dict | None:
    if not re.fullmatch(r"\d{1,20}", seq or ""):   # 파일 이름으로 쓰므로 숫자만
        return None
    f = CACHE / f"{seq}.json"
    cached = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    if cached and time.time() - f.stat().st_mtime < TTL:
        return cached
    key = env.get("MFDS_API_KEY")
    if not key:
        return cached
    try:
        item = fetch(key, seq)
    except Exception:
        return cached
    if not item:
        return cached
    save(f, item)
    return item


def save(path: Path, data) -> None:
    """읽는 중인 요청이 반쯤 쓴 파일을 보지 않게 임시 파일을 쓴 뒤 바꾼다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{time.monotonic_ns()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
