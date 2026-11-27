"""한국 약에 대한 질문 → 그 약의 허가문서에서 근거 조각을 찾고 답한다."""
import threading

from app import messages as msg
from app.rag import answer, embed, store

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
    """품목기준코드, 또는 제품명 완전 일치(괄호 앞부분 포함)로만 확정한다."""
    all_docs = docs()
    if item_seq:
        return item_seq if item_seq in all_docs else None
    if not name:
        return None
    hit = [s for s, p in all_docs.items() if _key(name) in (_key(p["name"]), _key(p["name"].split("(")[0]))]
    return hit[0] if len(hit) == 1 else None


def ask(question: str, item_seq: str | None = None, name: str | None = None) -> dict:
    seq = _find(item_seq, name)
    if not seq:
        return {"status": "no_document", "message": {
            "ja": "この薬の説明書データがありません。薬剤師に確認してください", "ko": "이 약의 설명서 데이터가 없습니다. 약사에게 확인하세요"}}
    p = docs()[seq]
    sources = [{"n": n, "section": h["section"], "title": h["title"], "text": h["text"], "score": h["score"]}
               for n, h in enumerate(index().search(seq, question, TOP_K), 1)]
    text, answer_status = answer.generate(p["name"], question, sources)
    return {"status": "ok",
            "product": {"item_seq": seq, "name": p["name"], "company": p.get("company"),
                        "url": p["url"], "changed": p.get("changed")},
            "answer": text, "answer_status": answer_status, "sources": sources} | msg.notes(msg.ASK_NOTE)
