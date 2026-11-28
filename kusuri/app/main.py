"""FastAPI 엔트리. 실행: uvicorn app.main:app --reload --port 8100"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app import info as info_service
from app import photo, prescription
from app.data import kr
from app.rag import service as rag_service

app = FastAPI(title="kusuri-drug", version="0.4.0")


@app.get("/health")
def health():
    return {"ok": True, "kr_products": len(kr.products()), "kr_source": kr.source_name()}


class PrescriptionIn(BaseModel):
    drugs: list[str] | None = None   # 약 이름 목록 (권장)
    text: str | None = None          # OCR 전문 (drugs가 없을 때)


@app.post("/v1/drug/prescription")
def analyze_prescription(body: PrescriptionIn):
    """약 이름 목록 → 성분과 품목. 명세는 docs/api.md"""
    return prescription.analyze(body.drugs, body.text)


class PhotoIn(BaseModel):
    image: str = Field(min_length=1, max_length=14_000_000)   # 사진 파일의 base64 (JPEG, PNG, WEBP, 10MB 이하)


@app.post("/v1/drug/photo")
def analyze_photo(body: PhotoIn):
    """약 사진 → 약 이름 → 성분과 품목. 명세는 docs/api.md"""
    try:
        return photo.analyze(body.image)
    except photo.BadImage as e:
        raise HTTPException(422, str(e))


class InfoIn(BaseModel):
    item_seq: str | None = None                           # 품목기준코드 (있으면 이름보다 먼저 쓴다)
    name: str | None = Field(default=None, max_length=200)   # 약봉투·상자에서 읽은 약 이름 하나


@app.post("/v1/drug/info")
def info(body: InfoIn):
    """한국 약 → 성분·효능·주의사항 (일본어). 명세는 docs/api.md"""
    return info_service.info(body.item_seq, body.name)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)   # 사용자의 질문 (일본어)
    item_seq: str | None = None                           # 품목기준코드 (권장)
    name: str | None = None                               # 한국 약 제품명 (item_seq가 없을 때)


@app.post("/v1/drug/ask")
def ask(body: AskIn):
    """한국 약에 대한 질문 → 식약처 허가문서 검색 + 답변. 명세는 docs/api.md"""
    try:
        return rag_service.ask(body.question, body.item_seq, body.name)
    except ImportError:
        raise HTTPException(503, "RAG 패키지가 설치되어 있지 않습니다 (pip install -r requirements.txt)")
