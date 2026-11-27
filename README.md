# kusuri-drug

일본인 방한 여행객이 한국에서 받은 약의 성분·효능·주의사항을 일본어로 안내하는 백엔드 모듈입니다.

> **면책 조항**  
> 공공데이터를 바탕으로 성분 정보와 허가문서 내용만 안내하며, 의학적 진단이나 복용 가능 여부는 판단하지 않습니다. 구매와 복용은 약사 또는 의사와 상담해야 합니다.

---

## 한눈에 보기

```mermaid
flowchart LR
    subgraph OUT["앞단 (다른 모듈)"]
        A["📷 약봉투·약상자 사진"] --> B["이미지 인식·매칭"]
    end
    subgraph DRUG["kusuri-drug"]
        C["💊 어떤 약인지 확정"] --> D["🧪 성분 찾기"]
        C --> E["📄 식약처 허가문서"] --> F["🇯🇵 일본어 번역"]
    end
    B -->|"약 이름 또는 품목기준코드"| C
    D --> G["💬 LINE 메시지"]
    F --> G
```

## 화면 예시

실제 서버 응답으로 만든 LINE 메시지의 일부입니다.

① 약 이름 목록을 보내면 성분과 버튼이 나옵니다.

```text
お薬の成分

1. 타이레놀정500밀리그람(아세트아미노펜)
・成分: アセトアミノフェン（아세트아미노펜）

2. 펠루비정(펠루비프로펜)
・成分: Pelubiprofen

  [ 説明を見る 1 ]   [ 説明を見る 2 ]
```

② 버튼을 누르면 효능과 주의사항이 나옵니다.

```text
타이레놀정500밀리그람(아세트아미노펜)

【成分】
・アセトアミノフェン（아세트아미노펜） 500mg

【効能】
かぜによる発熱および疼痛（痛み）、頭痛、神経痛、筋肉痛、月経痛 …

【警告】
…

【使ってはいけない場合】
1) この薬に対して過敏症のある患者
2) 消化性潰瘍のある患者
…

  [ この薬について質問 ]
```

---

## 주요 기능

| 기능 | 엔드포인트 | 하는 일 |
| :--- | :--- | :--- |
| 약 이름 목록 확인 | `POST /v1/drug/prescription` | 약 이름들 → 성분과 품목기준코드 |
| 약 안내 | `POST /v1/drug/info` | 약 하나 → 성분, 효능, 주의사항 (일본어) |
| 설명서 질문 | `POST /v1/drug/ask` | 일본어 질문 → 허가문서를 근거로 답변 (RAG) |
| 상태 확인 | `GET /health` | 서버 상태 |

- 약을 하나로 확정할 수 없으면 후보를 돌려줍니다.

### 단계별 처리 방식

약 안내는 RAG가 아닙니다. RAG는 추가 질문(`/v1/drug/ask`)에만 씁니다.

| 단계 | 방식 | AI 사용 |
| :--- | :--- | :--- |
| 약 확정 | 약 이름 규칙 매칭 (품목기준코드를 받으면 생략) | 없음 |
| 성분 | 식약처 데이터 + 성분 사전 | 없음 |
| 효능·주의사항 | 품목기준코드로 허가문서를 조회해 정해진 항목을 번역 | 번역 (Gemini) |
| 추가 질문 | 해당 약의 허가문서를 벡터 검색해 답변 생성 (RAG) | 검색 (임베딩), 답변 (Gemini) |

---

## 사용 흐름

```mermaid
sequenceDiagram
    actor U as 사용자
    participant B as LINE 봇
    participant D as kusuri-drug
    participant M as 식약처 API
    participant G as Gemini

    U->>B: 약봉투 사진
    Note over B: 이미지 인식·매칭 (다른 모듈)
    B->>D: 약 이름 목록
    D-->>B: 성분, 품목기준코드
    B-->>U: 약 목록과 버튼

    U->>B: 説明を見る
    B->>D: /v1/drug/info
    opt 처음 보는 약
        D->>M: 허가문서 요청
        M-->>D: 효능, 주의사항
        D->>G: 번역 요청
        G-->>D: 일본어 번역
    end
    D-->>B: 성분, 효능, 주의사항
    B-->>U: 안내 메시지

    U->>B: 추가 질문
    B->>D: /v1/drug/ask
    D->>G: 질문과 관련 조항
    G-->>D: 답변
    D-->>B: 답변과 한국어 원문
    B-->>U: 답변 메시지
```

---

## 약 안내가 만들어지는 과정

```mermaid
flowchart TD
    A["약 이름 또는 품목기준코드"] --> B{"약이 하나로<br/>정해지나?"}
    B -->|아니오| C["후보를 보여 주고 고르게 함"]
    B -->|예| E["식약처 허가문서<br/>(저장본이 있으면 재사용)"]
    E --> F["효능과 주의사항 조항 고르기"]
    F --> G["한 줄씩 일본어로 번역"]
    G --> H{"빠진 줄·숫자·약어,<br/>남은 한글이 있나?"}
    H -->|없음| I["✅ 일본어 안내"]
    H -->|"있음 (재시도 후에도)"| J["⚠️ 한국어 원문 안내"]
```

주의사항은 요약하지 않고, 아래처럼 정해진 항목을 보여 줍니다.

| ✅ 보여 주는 항목 | ➖ 빠지는 항목 (제목만 알림) |
| :--- | :--- |
| 경고 | 부작용 |
| 먹거나 쓰면 안 되는 경우 | 상호작용, 일반적 주의 |
| 먹기 전에 상담할 경우 | 소아·고령자 |
| 임부·수유부 | 보관 방법 |

처음 보는 약은 10~20초가 걸리고, 한 번 만든 번역은 저장해 바로 보여 줍니다.

---

## 빠른 시작

Python 3.14, macOS에서 확인했습니다.

```bash
# 1. 가상환경 생성 및 패키지 설치
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. API 키 설정
cp .env.example .env    # 열어서 키 입력

# 3. 서버 실행 (로컬 Qdrant를 쓰므로 워커는 1개)
uvicorn app.main:app --port 8100
```

| 키 | 용도 | 없으면 |
| :--- | :--- | :--- |
| `MFDS_API_KEY` | 설명서 받기 ([공공데이터포털 15095677](https://www.data.go.kr/data/15095677/openapi.do)) | 안내는 성분까지만, 질문은 시연용 62개만 |
| `GEMINI_API_KEY` | 번역과 답변 생성 | 한국어 원문 반환 |

### 설명서 질문 준비 (선택)

벡터 색인은 서버를 켜기 전에 만들어 두는 것을 권장합니다. 만들지 않으면 첫 질문 때 생성합니다.

```bash
# 임베딩 모델 내려받기(약 1.2GB) 및 색인 생성(약 3분)
python3 scripts/build_index.py
```

---

## API 명세

전체 필드와 예외 처리는 [docs/prescription.md](docs/prescription.md), [docs/info.md](docs/info.md), [docs/rag.md](docs/rag.md)를 참고하세요.

### 1. 약 이름 목록 확인: `POST /v1/drug/prescription`

약봉투에서 읽은 약 이름들을 받습니다. 경로 이름은 `prescription`이지만 처방전 사진은 다루지 않습니다.

- 약마다 `status`: `found`, `ambiguous`, `not_found`
- `item_seq`를 `/v1/drug/info`에 보내 안내를 받습니다. `null`이면 `candidate_items`에서 고릅니다.

<details>
<summary>요청·응답 예시</summary>

요청 예시

```json
{"drugs": ["타이레놀정500mg", "펠루비정"]}
```

응답 예시 (일부)

```json
{
  "status": "ok",
  "drugs": [
    {"input": "타이레놀정500mg", "status": "found", "item_seq": "202106092", "ingredients": [{"ko": "아세트아미노펜"}]}
  ]
}
```

</details>

### 2. 약 안내: `POST /v1/drug/info`

`item_seq`(품목기준코드) 또는 `name`(약 이름 하나)을 받습니다.

- `status`: `ok`, `ambiguous`, `no_product`, `no_document`, `not_found`
- 주의사항은 경고, 금기, 복용 전 상담, 임부·수유 조항을 보여 줍니다. 부작용·상호작용 등은 빠지며 `omitted`에 제목을 알려 줍니다.
- 처음 보는 약은 10~20초 걸리고, 한 번 만든 번역은 저장해 둡니다.

<details>
<summary>요청·응답 예시</summary>

요청 예시

```json
{"name": "타이레놀정500mg"}
```

응답 예시 (일부)

```json
{
  "status": "ok",
  "product": {"item_seq": "202106092", "name": "타이레놀정500밀리그람(아세트아미노펜)"},
  "ingredients": [{"ja": "アセトアミノフェン", "ko": "아세트아미노펜"}],
  "translation": "ok",
  "efficacy": ["…"],
  "cautions": [{"kind": "do_not", "title": "2. 次のような人はこの薬を服用しないでください", "items": ["…"]}]
}
```

</details>

### 3. 설명서 질문: `POST /v1/drug/ask`

한국 약에 대한 일본어 질문을 받아, 그 약의 허가문서에서 찾은 근거 조항과 답변을 반환합니다.

- `status`: `ok`, `no_document`
- `answer_status`: `ok`, `no_api_key`, `failed`

<details>
<summary>요청·응답 예시</summary>

요청 예시 (`item_seq` 대신 `name`도 가능)

```json
{"item_seq": "200704590", "question": "妊娠中でも使えますか"}
```

응답 예시 (일부, API 키가 없는 경우)

```json
{
  "status": "ok",
  "answer": null,
  "answer_status": "no_api_key",
  "sources": [
    {"n": 1, "section": "사용상의주의사항", "title": "…", "text": "…"}
  ]
}
```

</details>

---

## 설명서 질문(RAG) 구조

한국 약의 허가문서(효능효과, 용법용량, 사용상의주의사항)를 조항 단위로 나눠, 질문과 가까운 부분을 찾아 답합니다.

```mermaid
flowchart LR
    subgraph P["준비"]
        A["허가문서"] --> B["조항 단위 분할"] --> C["임베딩<br/>embeddinggemma-300m"] --> D[("벡터 DB<br/>Qdrant")]
    end
    subgraph Q["질문"]
        E["일본어 질문"] --> F["그 약의 문서에서<br/>4개 조각 검색"] --> G["gemini-3.8-flash"] --> H["일본어 답변<br/>+ 한국어 원문"]
    end
    D --> F
```

- 임베딩 모델과 벡터 DB는 로컬에서 실행합니다.
- 답변은 검색한 조각만 근거로 작성하도록 지시합니다.

### 레이어 구조

자주 쓰는 약은 미리 색인하고, 나머지는 질문이 들어올 때 식약처에서 받아 추가합니다. 인터넷 검색은 쓰지 않습니다.

```mermaid
flowchart TD
    Q["질문받은 약"] --> L1{"1층<br/>미리 색인된 약인가?"}
    L1 -->|예| A["바로 검색해 답변"]
    L1 -->|아니오| L2{"2층<br/>식약처 품목 31,813개에 있나?"}
    L2 -->|예| B["식약처에서 설명서를 받아<br/>색인한 뒤 답변"]
    L2 -->|아니오| L3["3층<br/>확인 불가, 약사에게 안내"]
    B -.->|다음부터| A
```

| 레이어 | 대상 | 처리 | 속도 |
| :--- | :--- | :--- | :--- |
| 1층 | 미리 색인한 약 (현재 시연용 62개) | 바로 검색 | 빠름 |
| 2층 | 31,813개 중 나머지 | 설명서를 받아 색인 | 처음 한 번 느림 |
| 3층 | 목록에 없는 약 | 답을 만들지 않고 약사 확인 안내 | - |

- 1층은 `scripts/build_index.py`로 만들어 둡니다. 대상은 `python3 scripts/fetch_kr_docs.py <품목기준코드>`로 늘립니다.
- 약 안내(`/v1/drug/info`)는 색인을 쓰지 않고, 받은 설명서와 번역을 저장해 다시 씁니다.

---

## 연동 가이드

- 이미지는 받지 않습니다. 앞단에서 약 이름이나 품목기준코드를 전달합니다.
- 약봉투 전문 대신 약 이름 목록(`drugs`)만 보냅니다. 전문(`text`)을 보내면 환자 이름이 약 이름으로 잘못 뽑힐 수 있습니다.
- 후보가 여러 개면 하나를 골라 `item_seq`로 다시 호출합니다.
- 처음에는 응답이 20초 안팎 걸릴 수 있어 제한 시간을 60초로 두었습니다.
- 안내와 답변에는 식약처 원문 링크(`product.url`)와 안내 문구를 함께 표시합니다.
- 번역할 때 허가문서 내용이, 질문할 때 제품명·질문·문서 발췌가 Google API로 전송됩니다.
- 인증 기능이 없으므로 외부에 직접 공개하지 않습니다.

### LINE 봇 연동 코드

[clients/line-bot](clients/line-bot/)의 두 파일을 TypeScript 봇의 `src/`에 복사해 씁니다. `@line/bot-sdk`가 필요합니다.

- `drug-client.ts`: API 호출. 서버 주소는 `KUSURI_DRUG_URL` (기본 `http://127.0.0.1:8100`)
- `drug-messages.ts`: 응답 → 일본어 LINE 메시지, 버튼(postback) 해석

<details>
<summary>사용 예시 (TypeScript)</summary>

```ts
import { createDrugClient } from "./drug-client.js";
import { errorMessage, infoMessage, parseDrugPostback, prescriptionMessage } from "./drug-messages.js";

const drug = createDrugClient();

/** 사진에서 읽은 약 이름 목록 → 성분과 "説明を見る" 버튼 */
async function onDrugNames(names: string[]) {
  try {
    return [prescriptionMessage(await drug.prescription({ drugs: names }))];
  } catch {
    return [errorMessage()];
  }
}

/** 버튼: 약 안내 (메시지가 여러 개일 수 있어 배열) */
async function onPostback(data: string) {
  const action = parseDrugPostback(data);
  if (action?.type !== "info") return null; // "ask"는 질문을 받아 drug.ask()와 askMessage()로 처리
  try {
    return infoMessage(await drug.info({ item_seq: action.itemSeq }));
  } catch {
    return [errorMessage()];
  }
}
```

</details>

- `hello-bot` 구조에 넣으려면 답장을 만드는 부분(`decideReply`)이 비동기이고 여러 메시지를 보낼 수 있어야 합니다.
- 이미지 인식·매칭, 사용자의 질문 받기는 봇에서 구현합니다.

---

## 디렉터리 구조

```text
├── app/
│   ├── main.py              # API 엔드포인트
│   ├── info.py              # 약 안내
│   ├── permit.py            # 식약처 허가문서 받기
│   ├── translate.py         # 번역과 검사
│   ├── messages.py          # 한국어·일본어 안내 문구
│   ├── prescription.py      # 약 이름 목록 → 성분, 품목 확정
│   ├── data/                # 약 데이터 조회
│   ├── rules/               # 성분명 정규화, 이름 비교
│   └── rag/                 # 허가문서 검색과 답변 생성
├── scripts/                 # 데이터 수집·변환, 색인 생성, 검사
├── seed/                    # 서비스 구동용 정제 데이터
├── data/                    # 원본 데이터, 모델, 색인, 받은 설명서
├── tests/                   # 테스트
├── experiments/             # 검색 모델 비교
├── clients/line-bot/        # LINE 봇용 TypeScript 호출·메시지 코드
└── docs/                    # API, RAG, 트러블슈팅 문서
```

`data/models/`, `data/qdrant/`, `data/permit/`, `data/info/`, 식약처 원본(`data/raw/mfds_permit.jsonl`)은 Git에서 제외합니다.

---

## 데이터

| 파일 | 설명 | 출처 |
| :--- | :--- | :--- |
| `seed/kr_otc.json`, `seed/kr_rx.json` | 한국 일반의약품·전문의약품 | 식약처 (공공데이터포털 15095677) |
| `seed/kr_docs.json` | 시연용 한국 약 62개의 허가문서 (653개 조각) | 식약처 |
| `seed/ingredients.json` | 일·한·영 성분 이름 사전 | 자체 작성 (`scripts/ingredients_table.tsv`) |

### 데이터 갱신

```bash
# 한국 약 목록 갱신 (.env에 MFDS_API_KEY 필요, 약 20분)
rm -f data/raw/mfds_permit.jsonl && python3 scripts/fetch_kr_otc.py

# 한국 약 허가문서 갱신 (.env에 MFDS_API_KEY 필요)
python3 scripts/fetch_kr_docs.py

# 성분 사전 수정 후 다시 빌드
python3 scripts/build_ingredients.py && python3 scripts/fetch_kr_otc.py --build
```

---

## 테스트

```bash
python3 -m unittest                  # 기능 단위 테스트
python3 scripts/eval_accuracy.py     # 약 이름·성분 확인 정확도 평가
python3 experiments/exp_embed.py     # 검색 모델 비교 (모델 3개를 내려받아 오래 걸림)

# LINE 연동 코드 (Node.js 20.12 이상)
cd clients/line-bot && npm ci && npm run typecheck && npm test
```

---

## 제한 사항

- AI 번역과 답변은 틀리거나 빠질 수 있으며 약사 검수를 받지 않았습니다.
- 안내에는 부작용, 상호작용, 소아·고령자 항목이 포함되지 않습니다.
- 성분 사전에 없는 성분은 원문 표기(대부분 영문)로 나옵니다.
- 사진 인식, 약물 상호작용 검사, 약 추천은 지원하지 않습니다.

---

## 추후 작업 (미확정)

팀 논의가 필요한 항목입니다.

- 목록 보강: 새로 허가된 약은 식약처 API에서 이름으로 조회 (가능 여부 확인 필요)
- 미리 색인할 약: 자주 쓰는 약 목록을 정해 1층에 추가
- 입력 범위: 우선 약상자 등 의약품 사진만 받고, 약봉투는 개인정보 처리 방법을 정한 뒤 추가
- 개인정보: 약봉투 전문을 받는 `text` 입력 제거, 사진 비저장, 사용 전 동의 안내
