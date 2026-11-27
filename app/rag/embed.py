"""로컬 임베딩 (fastembed, ONNX). API 키 없이 CPU에서 돈다. 모델은 첫 실행 때 data/models에 받는다."""
import os
from pathlib import Path

CACHE = Path(__file__).resolve().parent.parent.parent / "data/models"
# 모델 → (문서 앞에 붙이는 말, 질문 앞에 붙이는 말). 모델 설명이 요구하는 형식
MODELS = {
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2": ("", ""),
    "intfloat/multilingual-e5-large": ("passage: ", "query: "),
    "google/embeddinggemma-300m": ("title: none | text: ", "task: search result | query: "),
}
DEFAULT = "google/embeddinggemma-300m"   # 비교 결과는 experiments/result_embed.json


def model_name() -> str:
    return os.getenv("RAG_EMBED_MODEL") or DEFAULT


def passage_text(c: dict) -> str:
    return "\n".join(x for x in (c["section"], c["title"], c["text"]) if x)


class Embedder:
    def __init__(self, name: str | None = None):
        from fastembed import TextEmbedding   # 무거운 의존성은 RAG를 쓸 때만 불러온다
        self.name = name or model_name()
        self.doc_prefix, self.query_prefix = MODELS.get(self.name, ("", ""))
        CACHE.mkdir(parents=True, exist_ok=True)
        self._model = TextEmbedding(model_name=self.name, cache_dir=str(CACHE))

    def _run(self, texts: list[str]):
        import numpy as np
        v = np.array(list(self._model.embed(texts, batch_size=16)), dtype=np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)

    def passages(self, texts: list[str]):
        return self._run([self.doc_prefix + t for t in texts])

    def query(self, text: str):
        return self._run([self.query_prefix + text])[0]
