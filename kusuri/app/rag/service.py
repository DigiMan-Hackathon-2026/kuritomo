"""한국 약에 대한 질문 → 그 약의 허가문서에서 근거 조각을 찾고 답한다."""
import threading

from app import messages as msg
from app import permit, prescription
from app.rag import answer, embed, store
from app.rag import docs as parser

TOP_K = 4
_lock = threading.Lock()
_index = None


def index():
    """처음 부를 때 모델을 불러오고 색인을 연다 (색인이 없으면 만든다)."""
    global _index
    with _lock:
        if _index is None:
            _index = store.Index(docs(), embed.Embedder())
    return _index


def docs() -> dict[str, dict]:
    return store.load_docs()


def _key(name: str) -> str:
    return "".join(name.split()).lower()


def _find(item_seq: str | None, name: str | None) -> str | None:
    """품목기준코드, 또는 제품명이 한 품목으로 확정될 때만 정한다."""
    if item_seq:
        return item_seq
    if not name:
        return None
    hit = [s for s, p in docs().items() if _key(name) in (_key(p["name"]), _key(p["name"].split("(")[0]))]
    if len(hit) == 1:
        return hit[0]
    return prescription.resolve(name).get("item_seq")


def _document(seq: str) -> dict | None:
    """미리 받아 둔 문서가 없으면 식약처에서 받는다."""
    if d := docs().get(seq):
        return d
    p = prescription.product(seq)
    item = permit.get(seq) if p else None
    if not item or not (chunks := parser.chunks(item)):
        return None
    return {"name": p["name"], "company": p.get("company"), "changed": item.get("CHANGE_DATE"),
            "url": permit.PAGE.format(seq), "chunks": chunks}


def ask(question: str, item_seq: str | None = None, name: str | None = None) -> dict:
    seq = _find(item_seq, name)
    p = _document(seq) if seq else None
    if not p:
        return {"status": "no_document", "message": {
            "ja": "この薬の説明書データがありません。薬剤師さんに確認してください", "ko": "이 약의 설명서 데이터가 없습니다. 약사에게 확인하세요"}}
    idx = index()
    idx.ensure(seq, p["chunks"])
    sources = [{"n": n, "section": h["section"], "title": h["title"], "text": h["text"], "score": h["score"]}
               for n, h in enumerate(idx.search(seq, question, TOP_K), 1)]
    text, answer_status = answer.generate(p["name"], question, sources)
    return {"status": "ok",
            "product": {"item_seq": seq, "name": p["name"], "company": p.get("company"),
                        "url": p["url"], "changed": p.get("changed")},
            "answer": text, "answer_status": answer_status, "sources": sources} | msg.notes(msg.ASK_NOTE)
