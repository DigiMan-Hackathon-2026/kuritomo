# kusuri-drug

일본인 방한 여행객을 위한 의약품 성분 대조 및 설명서 안내 백엔드 모듈입니다. 텍스트 기반 JSON 요청을 받아 규칙 기반 성분 비교 결과와 식약처 허가문서 기반 RAG 응답을 반환합니다.

> **면책 조항**  
> 공공데이터를 바탕으로 성분 정보와 허가문서 내용만 안내하며, 의학적 진단이나 복용 가능 여부는 판단하지 않습니다. 구매와 복용은 약사 또는 의사와 상담해야 합니다.

---

## 주요 기능

| 기능 | 엔드포인트 | 처리 방식 | 설명 |
| :--- | :--- | :--- | :--- |
| 비슷한 한국 약 찾기 | `POST /v1/drug/similar` | 규칙 기반 | 일본 약(바코드·제품명·성분)과 성분이 겹치는 한국 일반의약품 검색 |
| 처방전 중복 확인 | `POST /v1/drug/prescription` | 규칙 기반 | 한국 처방약의 성분을 조회하고, 가진 일본 약과 겹치는지 확인 |
| 설명서 질문 | `POST /v1/drug/ask` | 벡터 검색 RAG | 한국 약에 대한 일본어 질문에 식약처 허가문서를 근거로 답변 |
| 상태 확인 | `GET /health` | - | 서버 상태와 한국 약 데이터 건수 |

- **비교 원칙**: 성분 대조는 LLM 없이 성분 사전과 규칙으로만 합니다. 제품을 확정할 수 없으면 후보를, 성분을 다 알지 못하면 주의 문구(`caveat`)를 반환합니다.
- **데이터 출처**: 일본 후생노동성 일반의약품 목록, 식품의약품안전처 의약품 허가정보, PMDA·제조사 공식 사이트(일부 일본 약)

---

## 빠른 시작

성분 비교(`similar`, `prescription`)는 환경 변수 없이 `seed/` 데이터만으로 실행됩니다.

Python 3.14, macOS에서 확인했습니다.

```bash
# 1. 가상환경 생성 및 패키지 설치
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# 2. 서버 실행 (로컬 Qdrant를 쓰므로 워커는 1개)
uvicorn app.main:app --port 8100
```

### 설명서 질문(RAG) 준비 (선택)

일본어 답변을 만들려면 `.env` 파일에 Gemini API 키를 넣습니다. 키가 없으면 답변 없이 한국어 원문 조각만 반환합니다.

```
GEMINI_API_KEY=발급받은_키
```

벡터 색인은 서버를 켜기 전에 만들어 두는 것을 권장합니다. 만들지 않으면 첫 질문 때 생성합니다.

```bash
# 임베딩 모델 내려받기(약 1.2GB) 및 색인 생성(약 3분)
python3 scripts/build_index.py
```

---

## API 명세

전체 필드와 예외 처리는 [docs/similar.md](docs/similar.md), [docs/rag.md](docs/rag.md)를 참고하세요.

### 1. 비슷한 한국 약 찾기: `POST /v1/drug/similar`

일본 약의 `jan`(바코드), `name`(제품명), `ingredients`(성분 목록) 중 하나를 받아, 성분이 같거나 겹치는 한국 일반의약품을 반환합니다.

요청 예시

```json
{"name": "バファリンA"}
```

응답 예시 (일부)

```json
{
  "status": "ok",
  "jp": {"name": "バファリンA", "ingredients_scope": "full"},
  "kr_similar": [
    {
      "name": "바이엘아스피린정500밀리그람",
      "tier": "main",
      "matched": [{"ko": "아스피린"}],
      "missing": [{"ko": "히드로탈시트"}]
    }
  ]
}
```

- `status`: `ok`, `ambiguous`, `not_found`, `no_ingredients`, `unsupported_crude`
- `tier`: `same`(성분 구성이 같음), `main`(일부만 같음)
- 일본 약의 성분을 다 알 수 없으면(일부만 공표, 미등록 성분 포함) `same` 대신 `main`과 `caveat`를 반환합니다.
- 안내 문구는 한국어(`notes`, `caveat`)와 일본어(`notes_ja`, `caveat_ja`)로 함께 반환합니다.

### 2. 처방전 중복 확인: `POST /v1/drug/prescription`

한국 처방약 목록과 사용자가 가진 일본 약을 대조해 같은 성분 또는 같은 계열이 있는지 확인합니다.

요청 예시

```json
{"drugs": ["록소프로펜나트륨정"], "my_jp": ["ロキソニンS"]}
```

응답 예시 (일부)

```json
{
  "status": "ok",
  "drugs": [
    {
      "input": "록소프로펜나트륨정",
      "status": "found",
      "ingredients": [{"ko": "록소프로펜"}]
    }
  ],
  "overlap": {"status": "duplicate"}
}
```

- `overlap.status`: `duplicate`, `same_class`, `no_overlap_found`, `cannot_confirm`, `not_checked`

### 3. 설명서 질문: `POST /v1/drug/ask`

한국 약에 대한 일본어 질문을 받아, 그 약의 허가문서에서 찾은 근거 조항과 답변을 반환합니다.

요청 예시 (`item_seq`는 `/v1/drug/similar` 응답의 값. 대신 `name`도 가능)

```json
{"item_seq": "200902301", "question": "妊娠中でも飲めますか"}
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

- `status`: `ok`, `no_document`
- `answer_status`: `ok`, `no_api_key`, `failed`

---

## 설명서 질문(RAG) 구조와 성능

한국 약의 허가문서(효능효과, 용법용량, 사용상의주의사항)를 조항 단위로 나눠 검색합니다. 성분 비교에는 관여하지 않습니다.

```text
[준비] 식약처 허가문서 ─▶ 조항 단위 분할 ─▶ embeddinggemma-300m ─▶ 로컬 Qdrant 저장
[질문] 일본어 질문 ─▶ 해당 약 문서에서 4개 조각 검색 ─▶ gemini-3.8-flash ─▶ 일본어 답변 + 한국어 원문
```

- **색인 규모**: 시연용 한국 약 62개, 653개 조각
- **임베딩 / 벡터 DB**: `embeddinggemma-300m`(로컬 실행, API 키 불필요) / Qdrant 로컬 모드
- **답변 모델**: `gemini-3.8-flash`, 검색한 조각만 근거로 작성하도록 지시

자체 평가 결과 (2026-11-27)

- **검색 (Hit@4)**: 일본어 질문 12개를 제품별로 적용한 478건 중 98.1%에서 상위 4개 안에 정답 조항 포함 (무작위 54.1%)
- **응답**: 시연용 20건 모두 응답, 대부분 2~4초 (첫 호출 7초)
- **원문 대조**: 누락 1건, 부정확 2건 확인 (개발 중 대조, 약사 검수 전)

---

## 연동 가이드

```text
LINE Webhook ─▶ 이미지 인식(OCR) ─▶ kusuri-drug (JSON) ─▶ 안내 카드
```

- **글자 입력만**: 이미지는 받지 않습니다. 앞단에서 글자를 읽어 전달합니다.
- **상태 저장 없음**: 사용자의 일본 약 목록은 호출하는 쪽이 보관하고 `my_jp`로 매번 보냅니다.
- **성분표 비교**: `ingredients`만 보냅니다. `name`이 함께 있으면 제품명 조회가 우선이라 성분표를 쓰지 않을 수 있습니다.
- **모호한 결과**: `ambiguous`면 `candidates` 중 하나를 골라 다시 호출합니다.
- **중복 판정 해석**: `cannot_confirm`은 확인할 수 없다는 뜻이며, 겹치지 않음(`no_overlap_found`)과 다릅니다.
- **원문 링크**: 설명서 답변을 보여 줄 때는 식약처 원문 링크(`product.url`)를 함께 표시합니다.
- **외부 전송**: `GEMINI_API_KEY`가 설정되면 `question` 내용이 Google API로 전송됩니다.
- **보안**: 인증 기능이 없으므로 외부에 직접 공개하지 않습니다.

---

## LINE 봇 연동 코드

[clients/line-bot](clients/line-bot/)의 두 파일을 TypeScript 봇의 `src/`에 복사해 씁니다. `@line/bot-sdk`가 필요합니다.

- `drug-client.ts`: API 호출. 서버 주소는 `KUSURI_DRUG_URL` (기본 `http://127.0.0.1:8100`)
- `drug-messages.ts`: 응답 → 일본어 LINE 메시지, 버튼(postback) 해석

```ts
import { createDrugClient } from "./drug-client.js";
import { askMessage, errorMessage, parseDrugPostback, similarMessage } from "./drug-messages.js";

const drug = createDrugClient();

/** 글자 메시지: 일본 약 이름 → 비슷한 한국 약 */
async function onDrugName(name: string) {
  try {
    return similarMessage(await drug.similar({ name }));
  } catch {
    return errorMessage();
  }
}

/** 버튼: 제품 선택, 설명서 질문 */
async function onPostback(data: string) {
  const action = parseDrugPostback(data);
  if (action?.type === "pick") return onDrugName(action.name);
  if (action?.type === "ask") {
    // 질문 문장은 봇이 정하거나 사용자에게 받습니다
    try {
      return askMessage(await drug.ask({ item_seq: action.itemSeq, question: "どんな注意点がありますか" }));
    } catch {
      return errorMessage();
    }
  }
  return null;
}
```

- `hello-bot` 구조에 넣으려면 답장을 만드는 부분(`decideReply`)이 비동기여야 합니다.
- 이미지 인식, 사용자의 일본 약 저장, 처방전 후보 재선택은 봇에서 구현합니다.

---

## 디렉터리 구조

```text
├── app/
│   ├── main.py              # API 엔드포인트
│   ├── similar_service.py   # 비슷한 한국 약 찾기
│   ├── messages.py          # 한국어·일본어 안내 문구
│   ├── prescription.py      # 처방전 성분 및 중복 확인
│   ├── data/                # 약 데이터 조회
│   ├── rules/               # 성분명 정규화, 순위 규칙
│   └── rag/                 # 허가문서 검색과 답변 생성
├── scripts/                 # 데이터 수집·변환, 색인 생성, 검사
├── seed/                    # 서비스 구동용 정제 데이터
├── data/                    # 원본 데이터, 모델, 벡터 색인
├── tests/                   # 테스트
├── experiments/             # 검색 모델 비교
├── clients/line-bot/        # LINE 봇용 TypeScript 호출·메시지 코드
└── docs/                    # API, RAG, 트러블슈팅 문서
```

`data/models/`, `data/qdrant/`, 식약처 원본(`data/raw/mfds_permit.jsonl`)은 Git에서 제외합니다.

---

## 데이터

| 파일 | 설명 | 출처 |
| :--- | :--- | :--- |
| `seed/jp_otc.json` | 일본 일반의약품 4,193개 | [일본 후생노동성](https://www.mhlw.go.jp/stf/seisakunitsuite/bunya/0000124853.html) |
| `seed/jp_drugs.json` | 전체 성분을 확인한 일본 약 14개 | PMDA, 제조사 공식 사이트 |
| `seed/kr_otc.json`, `seed/kr_rx.json` | 한국 일반의약품·전문의약품 | 식약처 (공공데이터포털 15095677) |
| `seed/kr_docs.json` | 시연용 한국 약 62개의 허가문서 (653개 조각) | 식약처 |
| `seed/ingredients.json` | 일·한·영 성분 이름 사전 | 자체 작성 (`scripts/ingredients_table.tsv`) |

### 데이터 갱신

```bash
# 한국 약 목록 갱신 (.env에 MFDS_API_KEY 필요, 약 20분)
rm -f data/raw/mfds_permit.jsonl && python3 scripts/fetch_kr_otc.py

# 한국 약 허가문서 갱신 (.env에 MFDS_API_KEY 필요)
python3 scripts/fetch_kr_docs.py

# 성분 사전 수정 후 다시 빌드 (pip install -r requirements-dev.txt 필요)
python3 scripts/build_ingredients.py && python3 scripts/build_jp_otc.py && python3 scripts/fetch_kr_otc.py --build
```

---

## 테스트

```bash
python3 -m unittest                  # 기능 단위 테스트
python3 scripts/eval_accuracy.py     # 매칭 정확도 평가 (data/raw/mfds_permit.jsonl 필요)
python3 scripts/check_jp_manual.py   # 직접 추가한 일본 약 데이터 검사
python3 experiments/exp_embed.py     # 검색 모델 비교 (모델 3개를 내려받아 오래 걸림)

# LINE 연동 코드 (Node.js 20.12 이상)
cd clients/line-bot && npm ci && npm run typecheck && npm test
```

---

## 관련 선행 연구

- 의약품 첨부문서에 TF-IDF를 적용해 유사 의약품을 분류한 연구가 있습니다. ([Kikuchi 외, 2018](https://www.jstage.jst.go.jp/article/jjdi/20/2/20_111/_article/), 초록 확인)
- 유럽에서는 유효성분·함량·제형을 기준으로 같은 의약품을 식별하자는 제안이 있었습니다. ([Stroetmann, 2017](https://books.publisso.de/en/journals/mibe/volume13/mibe000176))

이 모듈은 유효성분을 기준으로 비교하고 순위에 TF-IDF를 적용합니다. 위 연구의 방법을 구현하거나 검증한 것은 아니며, 함량 동등성과 순위의 임상적 적절성은 검증하지 않았습니다. 결과는 약사 확인용 참고 자료입니다.

---

## 제한 사항

- 대부분의 일본 약은 일부 성분만 공개 데이터에 있어 비교 결과는 참고용입니다.
- 설명서 질문은 허가문서를 색인한 시연용 62개 제품만 가능합니다.
- 답변은 주의사항이 빠지거나 부정확하게 번역될 수 있습니다.
- 약물 상호작용(병용 금기) 검사, 약 추천, 일본 처방약, 한방약 비교는 지원하지 않습니다.
- 로컬 환경까지만 확인했으며, Windows 실행, 배포, 실제 LINE 봇 연동은 아직 시험하지 않았습니다.
