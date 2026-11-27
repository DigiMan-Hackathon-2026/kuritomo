"""벡터 DB (Qdrant 로컬 모드). 원문은 seed/kr_docs.json, 색인은 data/qdrant에 만든다.
원문이나 임베딩 모델이 바뀌면 다음 실행 때 색인을 다시 만든다.
로컬 모드는 한 프로세스만 열 수 있다 (uvicorn 워커 1개)."""
import hashlib
import json
import threading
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
        if self.client.collection_exists(COLLECTION):
            self.client.delete_collection(COLLECTION)
        self.client.create_collection(
            COLLECTION, vectors_config=self.m.VectorParams(size=len(vectors[0]), distance=self.m.Distance.COSINE))
        self.client.upsert(COLLECTION, points=[
            self.m.PointStruct(id=i, vector=v.tolist(), payload={"item_seq": seq} | c)
            for i, ((seq, c), v) in enumerate(zip(flat, vectors))])

    def search(self, item_seq: str, question: str, k: int) -> list[dict]:
        """한 제품의 문서 안에서만 찾는다 (다른 약의 주의사항이 섞이지 않게)."""
        only = self.m.Filter(must=[self.m.FieldCondition(key="item_seq", match=self.m.MatchValue(value=item_seq))])
        with self._lock:
            hits = self.client.query_points(COLLECTION, query=self.embedder.query(question).tolist(),
                                            query_filter=only, limit=k, with_payload=True).points
        return [h.payload | {"score": round(h.score, 3)} for h in hits]

    def close(self):
        self.client.close()
