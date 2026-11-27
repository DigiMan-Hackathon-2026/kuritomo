"""FastAPI 엔트리. 실행: uvicorn app.main:app --reload --port 8100"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app import prescription, similar_service
from app.data import kr
from app.rag import service as rag_service

app = FastAPI(title="kusuri-drug", version="0.3.0")


class SimilarIn(BaseModel):
    jan: str | None = None                # 바코드 숫자
    name: str | None = None               # 제품명 또는 OCR 전문
    ingredients: list[str] | None = None  # 성분명 목록 (일/한/영)
    form: str | None = None               # oral | patch | topical | eye | nasal | suppository (모르면 비움)


@app.get("/health")
def health():
    return {"ok": True, "kr_products": len(kr.products()), "kr_source": kr.source_name()}


@app.post("/v1/drug/similar")
def similar(body: SimilarIn):
    """일본 약 → 비슷한 한국 약 목록. 명세는 docs/similar.md"""
    return similar_service.similar(body.name, body.jan, body.ingredients, body.form)


class PrescriptionIn(BaseModel):
    drugs: list[str] | None = None              # 처방전의 한국 약 이름 목록 (권장)
    text: str | None = None                     # 처방전 OCR 전문 (drugs가 없을 때)
    my_jp: list[str] = []                       # 가진 일본 약의 이름 또는 바코드
    my_jp_ingredients: list[str] | None = None  # 일본 약 성분표에서 읽은 성분명


@app.post("/v1/drug/prescription")
def analyze_prescription(body: PrescriptionIn):
    """한국 처방전 → 성분 + 일본 약과 겹치는 성분. 명세는 docs/similar.md"""
    return prescription.analyze(body.drugs, body.text, body.my_jp, body.my_jp_ingredients)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)   # 사용자의 질문 (일본어)
    item_seq: str | None = None                           # /v1/drug/similar 결과의 item_seq (권장)
    name: str | None = None                               # 한국 약 제품명 (item_seq가 없을 때)


@app.post("/v1/drug/ask")
def ask(body: AskIn):
    """한국 약에 대한 질문 → 식약처 허가문서 검색 + 답변. 명세는 docs/rag.md"""
    try:
        return rag_service.ask(body.question, body.item_seq, body.name)
    except ImportError:
        raise HTTPException(503, "RAG 패키지가 설치되어 있지 않습니다 (pip install -r requirements.txt)")
