"""벡터 DB (Qdrant 로컬 모드). 원문은 seed/kr_docs.json, 색인은 data/qdrant에 만든다.
원문이나 임베딩 모델이 바뀌면 다음 실행 때 색인을 다시 만든다.
로컬 모드는 한 프로세스만 열 수 있다 (uvicorn 워커 1개)."""
import hashlib
import json
import threading
import uuid
from pathlib import Path

from app import seed
from app.rag import embed

ROOT = Path(__file__).resolve().parent.parent.parent
DB = ROOT / "data/qdrant"
COLLECTION = "kr_docs"


def load_docs() -> dict[str, dict]:
    """{품목기준코드: {name, company, changed, url, chunks}}. 문서 파일이 없으면 빈 dict."""
    f = seed.SEED_DIR / "kr_docs.json"
    return json.loads(f.read_text(encoding="utf-8"))["products"] if f.exists() else {}


def _mark(chunks: list[dict]) -> str:
    return hashlib.sha256(json.dumps(chunks, sort_keys=True).encode()).hexdigest()[:16]


class Index:
    def __init__(self, docs: dict[str, dict], embedder, path: Path = DB):
        from qdrant_client import QdrantClient, models
        self.m, self.embedder, self._lock = models, embedder, threading.Lock()
        path.mkdir(parents=True, exist_ok=True)
        self.client = QdrantClient(path=str(path))
        self.stamp = path / "stamp.txt"
        stamp = hashlib.sha256(json.dumps([embedder.name, docs], sort_keys=True).encode()).hexdigest()
        fresh = self.stamp.exists() and self.stamp.read_text(encoding="utf-8") == stamp and self.client.collection_exists(COLLECTION)
        if not fresh:
            self._build(docs)
            self.stamp.write_text(stamp, encoding="utf-8")

    def _build(self, docs: dict[str, dict]):
        flat = [(seq, c) for seq, p in docs.items() for c in p["chunks"]]
        vectors = self.embedder.passages([embed.passage_text(c) for _, c in flat])
        marks = {seq: _mark(p["chunks"]) for seq, p in docs.items()}
        if self.client.collection_exists(COLLECTION):
            self.client.delete_collection(COLLECTION)
        self.client.create_collection(
            COLLECTION, vectors_config=self.m.VectorParams(size=len(vectors[0]), distance=self.m.Distance.COSINE))
        self._upsert([(seq, marks[seq], c) for seq, c in flat], vectors)

    def _upsert(self, rows: list[tuple[str, str, dict]], vectors):
        self.client.upsert(COLLECTION, points=[
            self.m.PointStruct(id=str(uuid.uuid4()), vector=v.tolist(), payload={"item_seq": seq, "mark": mark} | c)
            for (seq, mark, c), v in zip(rows, vectors)])

    def _only(self, **match):
        return self.m.Filter(must=[self.m.FieldCondition(key=k, match=self.m.MatchValue(value=v)) for k, v in match.items()])

    def ensure(self, item_seq: str, chunks: list[dict]):
        """미리 색인하지 않은 제품(또는 문서가 바뀐 제품)을 처음 물을 때 넣는다."""
        mark = _mark(chunks)
        with self._lock:
            if self.client.count(COLLECTION, count_filter=self._only(item_seq=item_seq, mark=mark)).count == len(chunks):
                return
            self.client.delete(COLLECTION, points_selector=self.m.FilterSelector(filter=self._only(item_seq=item_seq)))
            vectors = self.embedder.passages([embed.passage_text(c) for c in chunks])
            self._upsert([(item_seq, mark, c) for c in chunks], vectors)

    def search(self, item_seq: str, question: str, k: int) -> list[dict]:
        """한 제품의 문서 안에서만 찾는다 (다른 약의 주의사항이 섞이지 않게)."""
        with self._lock:
            hits = self.client.query_points(COLLECTION, query=self.embedder.query(question).tolist(),
                                            query_filter=self._only(item_seq=item_seq), limit=k, with_payload=True).points
        return [{k: v for k, v in h.payload.items() if k != "mark"} | {"score": round(h.score, 3)} for h in hits]

    def close(self):
        self.client.close()
