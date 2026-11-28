# kusuri-drug

한국에서 받은 약의 성분·효능·주의사항을 일본어로 알려 주는 의약품 모듈입니다. 약 이름이나 품목기준코드를 JSON으로 받아 식약처 데이터를 바탕으로 응답합니다.

> **면책 조항**  
> 공공데이터를 바탕으로 성분 정보와 허가문서 내용만 안내하며, 의학적 진단이나 복용 가능 여부는 판단하지 않습니다. 구매와 복용은 약사 또는 의사와 상담해야 합니다.

---

## 모듈 간 연결

```mermaid
flowchart LR
    U["사용자<br/>(LINE)"] <--> L["LINE 모듈<br/>사진에서 약 이름 읽기"]
    L <-->|"약 이름 · 품목기준코드<br/>HTTP + JSON"| K["kusuri<br/>의약품 모듈"]
    L -->|"이름을 확정 못 했을 때"| ML["약 매칭 모델"]
    K -->|"번역 · 답변"| G["Gemini API"]
    K -->|"허가문서"| M["식약처 API"]
```

| 누가 | 하는 일 |
| :--- | :--- |
| LINE 모듈 | 사진·메시지 받기, 사진에서 약 이름 읽기, 매칭 모델 호출, 답장, 대화 상태 보관 |
| kusuri | 약 이름으로 어떤 약인지 확인, 성분·효능·주의사항, 추가 질문 답변 |

LINE 모듈은 설정(`ANSIM_KUSURI_OCR=on`)에 따라 사용자가 약 포장 사진을 고른 경우 `/v1/drug/photo`로 사진을 보냅니다. 인식에 실패하면 LINE 모듈이 직접 읽어 `/v1/drug/prescription`을 부릅니다.

---

## 주고받는 순서

```mermaid
sequenceDiagram
    actor U as 사용자
    participant L as LINE 모듈
    participant K as kusuri
    participant ML as 매칭 모델

    U->>L: 약 사진
    alt 약 포장 사진을 고른 경우 (설정 시)
        L->>K: POST /v1/drug/photo {image}
    else 그 밖
        Note over L: 사진에서 약 이름 읽기
        L->>K: POST /v1/drug/prescription {drugs}
    end
    K-->>L: drugs[] (성분, item_seq 또는 후보)
    opt 제품이 확정되지 않음
        L->>ML: 약 이름
        ML-->>L: 품목코드 또는 후보
    end
    L->>K: POST /v1/drug/info {item_seq}
    K-->>L: 효능, 주의사항 (일본어)
    L-->>U: 안내 메시지
```

추가 질문을 받을 때는 `POST /v1/drug/ask`에 `item_seq`와 `question`을 보냅니다.

---

## API 요약

| 엔드포인트 | 보내는 것 | 받는 것 | 제한 시간 | 연동 |
| :--- | :--- | :--- | :--- | :--- |
| `POST /v1/drug/prescription` | `drugs` (이름 목록) | 약마다 성분과 `item_seq` | 5초 | 사용 |
| `POST /v1/drug/info` | `item_seq` 또는 `name` | 성분, 효능, 주의사항 | 30초 이상 | 사용 |
| `POST /v1/drug/ask` | `question`, `item_seq` | 답변, 근거 원문 | 60초 | 제공 |
| `POST /v1/drug/photo` | `image` (base64) | 읽은 이름, 약마다 성분과 `item_seq` | 30초 | 사용 (설정 시) |
| `GET /health` | - | 서버 상태 | - | - |

"사용"은 2026-11-28 22시 기준 LINE 모듈(`line-agent`)의 코드가 호출하는 API입니다.

지켜야 할 약속

1. HTTP 200이어도 `status`로 분기합니다.
2. 약은 `item_seq`로 주고받습니다. `null`이면 후보에서 고르게 합니다.
3. kusuri는 상태를 저장하지 않습니다. 부르는 쪽이 보관합니다.
4. `notes_ja`와 원문 링크를 함께 보여 줍니다.
5. 인증이 없으므로 내부에서만 부릅니다.

전체 필드, 상태값, 예시는 **[docs/api.md](docs/api.md)** 에 있습니다.

---

## 빠른 시작

Python 3.14, macOS에서 확인했습니다.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                 # 열어서 키 입력
python3 scripts/build_index.py       # 설명서 질문용 색인 (모델 약 1.2GB, 약 3분)
uvicorn app.main:app --port 8100     # 로컬 Qdrant를 쓰므로 워커는 1개
```

| 키 | 용도 | 없으면 |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | 사진 읽기, 번역, 답변 | 사진은 `read_failed`, 안내·질문은 한국어 원문 |
| `MFDS_API_KEY` | 설명서 받기 ([공공데이터포털 15095677](https://www.data.go.kr/data/15095677/openapi.do)) | 안내는 성분까지만, 질문은 색인된 약만 |

LINE 봇에서는 [clients/line-bot](clients/line-bot/)의 호출·메시지 코드를 씁니다.

```ts
const drug = createDrugClient();
const res = await drug.prescription({ drugs: ["타이레놀정500mg"] });
const message = prescriptionMessage(res);
```

---

## 단계별 처리 방식

| 단계 | 방식 | AI 사용 |
| :--- | :--- | :--- |
| 약 확인 | 약 이름 규칙 매칭 (확정 못 하면 LINE 모듈이 매칭 모델 사용) | 없음 |
| 성분 | 식약처 데이터 + 성분 사전 | 없음 |
| 효능·주의사항 | 허가문서의 정해진 항목을 번역 | 번역 (Gemini) |
| 추가 질문 | 그 약의 허가문서를 벡터 검색해 답변 (RAG) | 검색 (임베딩), 답변 (Gemini) |
| 사진 읽기 | `/photo`로 받은 사진에서 약 이름과 함량 읽기 | Gemini |

처리 상세, 시험 결과, 데이터 갱신은 [docs/internals.md](docs/internals.md)에 있습니다.

---

## 개인정보

- 설명서 내용, 질문과 문서 발췌는 Google Gemini API로 전송됩니다.
- `/photo`로 받은 사진은 Gemini API로 전송됩니다. 서버에 저장하지 않고 로그에 남기지 않습니다.
- 약봉투의 이름과 생년월일은 가리고 찍도록 안내합니다.

---

## 디렉터리 구조

```text
├── app/
│   ├── main.py              # API 엔드포인트
│   ├── photo.py             # 약 사진 읽기
│   ├── prescription.py      # 약 이름 → 성분, 품목 확인
│   ├── info.py              # 약 안내
│   ├── permit.py            # 식약처 허가문서 받기
│   ├── translate.py         # 번역과 검사
│   ├── rag/                 # 허가문서 검색과 답변
│   ├── rules/, data/        # 성분명 정규화, 약 데이터
│   └── messages.py          # 한국어·일본어 안내 문구
├── clients/line-bot/        # LINE 봇용 TypeScript 호출·메시지 코드
├── scripts/                 # 데이터 수집·변환, 색인, 검사
├── seed/                    # 서비스 데이터
├── tests/                   # 테스트
└── docs/                    # 호출 규약, 내부 처리, 트러블슈팅
```

---

## 제한 사항

- AI 번역과 답변은 틀리거나 빠질 수 있으며 약사 검수를 받지 않았습니다.
- `/photo`는 직접 만든 이미지로만 시험했습니다.
- 안내에는 부작용, 상호작용, 소아·고령자 항목이 포함되지 않습니다.
- 약물 상호작용 검사와 약 추천은 지원하지 않습니다.

## 추후 작업 (미확정)

- 새로 허가된 약의 이름 조회, 자주 쓰는 약 미리 색인
- 약봉투 전문을 받는 `text` 입력 제거, 사용 전 동의 안내
