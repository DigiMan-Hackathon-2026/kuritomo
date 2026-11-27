"""임베딩 모델을 받고 벡터 색인을 미리 만든다 (배포·시연 전에 한 번).
실행: python scripts/build_index.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.rag import service  # noqa: E402

if __name__ == "__main__":
    t = time.time()
    docs = service.docs()
    if not docs:
        sys.exit("seed/kr_docs.json이 없습니다. scripts/fetch_kr_docs.py를 먼저 실행하세요")
    service.index().close()
    print(f"제품 {len(docs)} · 조각 {sum(len(p['chunks']) for p in docs.values())} 색인 완료 ({time.time() - t:.0f}초)")
