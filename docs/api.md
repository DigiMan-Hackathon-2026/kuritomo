# 호출 규약

다른 모듈이 kusuri를 부를 때 지키는 약속입니다. 서버를 켜면 `http://127.0.0.1:8100/docs`에서 직접 호출해 볼 수 있습니다.

## 공통

- HTTP `POST`, 요청과 응답은 JSON (UTF-8). 상태 확인만 `GET /health`
- 인증이 없습니다. 같은 서버나 내부망에서만 부릅니다.
- 상태를 저장하지 않습니다. 고른 품목(`item_seq`)과 대화 상태는 부르는 쪽이 보관합니다.
- **HTTP 200이어도 `status`를 보고 분기합니다.** 못 찾음, 읽기 실패도 200입니다.
- `ja`가 붙은 필드와 `message.ja`는 사용자에게 그대로 보여 줄 일본어입니다.

| HTTP | 언제 | 본문 |
| --- | --- | --- |
| 200 | 처리함 | `status` 포함 |
| 422 | 요청 형식 오류, 사진이 아님 | `detail` |
| 503 | `/ask`에서 검색 패키지가 없음 | `detail` |
| 500 | 예상하지 못한 오류 | - |

## 어떤 것을 부르나

LINE 모듈은 약 포장 사진을 `/photo`로 보내거나(설정 시), 직접 읽은 이름을 `/prescription`으로 보낸 뒤 `/info`를 부릅니다. (2026-11-28 기준 `line-agent`의 제한 시간: `/photo` 25초, `/info` 20초, `/prescription` 5초)

| 가진 것 | 엔드포인트 | 다음 |
| --- | --- | --- |
| 약 사진 | `/v1/drug/photo` | 약마다 `item_seq` → `/info` |
| 약 이름 여러 개 | `/v1/drug/prescription` | 위와 같음 |
| 품목기준코드 또는 이름 하나 | `/v1/drug/info` | 질문이 있으면 `/ask` |
| 약에 대한 질문 | `/v1/drug/ask` | - |

| 엔드포인트 | 권장 제한 시간 | 측정 (macOS) | 외부 호출 |
| --- | --- | --- | --- |
| `/photo` | 30초 | 3.3~5.3초 | Gemini (사진) |
| `/prescription` | 5초 | 1초 미만 | 없음 |
| `/info` | 30초 이상 | 처음 9~19초, 저장 후 즉시 | 식약처, Gemini |
| `/ask` | 60초 | 3~21초 | 식약처, Gemini |

---

## 1. `POST /v1/drug/photo`

요청

```json
{"image": "<사진 파일의 base64>"}
```

JPEG, PNG, WEBP, 10MB 이하. 형식은 파일 내용으로 판단합니다.

응답

```json
{
  "status": "ok",
  "read": [{"name": "타이레놀정500밀리그램", "strength": null}],
  "drugs": [{
    "input": "타이레놀정500밀리그램",
    "status": "found",
    "item_seq": "202106092",
    "name": "타이레놀정500밀리그람(아세트아미노펜)",
    "ingredients": [{"code": "acetaminophen", "ko": "아세트아미노펜", "ja": "アセトアミノフェン", "en": "Acetaminophen"}],
    "unrecognized_ingredients": []
  }],
  "notes_ja": ["写真から読み取った名前が実際のお薬と同じか確認してくださいね。"]
}
```

| `status` | 뜻 | 할 일 |
| --- | --- | --- |
| `ok` | 약 이름을 읽음 | `drugs`를 보여 줌 (아래 약마다의 처리) |
| `no_drugs` | 약 이름이 없음 | `message.ja`를 보여 주고 다시 찍게 함 |
| `read_failed` | 읽기 실패 또는 키 없음 | `message.ja`를 보여 주고 이름 입력을 안내 |

`read`는 사진에서 읽은 글자(최대 10개)입니다. 틀릴 수 있으니 `drugs`의 확인 결과를 씁니다.

## 2. `POST /v1/drug/prescription`

요청

```json
{"drugs": ["타이레놀정500mg", "타이레놀"]}
```

| 필드 | 내용 |
| --- | --- |
| `drugs` | 약 이름 목록 (권장) |
| `text` | OCR 전문. `drugs`가 없을 때만. 환자 이름이 약 이름으로 뽑힐 수 있어 권하지 않음 |

응답은 `/photo`에서 `read`를 뺀 모양입니다. `status`는 `ok`, `no_drugs`.

### 약마다의 처리 (`/photo`, `/prescription` 공통)

| `drugs[]`의 상태 | 필드 | 할 일 |
| --- | --- | --- |
| `found`, `item_seq` 있음 | `name`, `ingredients` | `item_seq`로 `/info` 호출 |
| `found`, `item_seq`가 `null`, `candidate_items` 있음 | 성분은 확정, 품목은 미정 | 후보 중 고르게 한 뒤 `/info` |
| `found`, `item_seq`가 `null`, 후보 없음 | 성분명만 확인 (`matched_by: ingredient_name`) | 성분만 표시 |
| `ambiguous` | `candidates`(이름), `candidate_items`, `total` | 후보 중 고르게 함 |
| `not_found` | `input` | 확인하지 못했다고 표시 |

`candidate_items`의 항목은 `{item_seq, name, company}`입니다.

`found`인 약에는 `amounts`, `per`가 올 수 있습니다. 분량을 보여 줄 때는 `/info`와 같은 규칙(기준과 함께)을 따릅니다.

## 3. `POST /v1/drug/info`

요청 (둘 중 하나. 둘 다 있으면 `item_seq`)

```json
{"item_seq": "202106092"}
```

```json
{"name": "타이레놀정500mg"}
```

응답 (일부)

```json
{
  "status": "ok",
  "product": {"item_seq": "202106092", "name": "타이레놀정500밀리그람(아세트아미노펜)",
              "company": "켄뷰코리아판매유한회사", "url": "https://nedrug.mfds.go.kr/…", "changed": "20260408"},
  "ingredients": [{"code": "acetaminophen", "ko": "아세트아미노펜", "ja": "アセトアミノフェン"}],
  "unrecognized_ingredients": [],
  "amounts": {"acetaminophen": "500mg"},
  "per": "1정615.04밀리그램",
  "per_ja": "1錠",
  "translation": "ok",
  "efficacy": ["1. 主な効能・効果", "…"],
  "cautions": [{"kind": "warning", "title": "1. 警告", "items": ["…"]}],
  "source": {"efficacy": ["1. 주효능·효과", "…"], "cautions": ["…"]},
  "omitted": ["5. 기타 이 약을 복용시 주의할 사항", "…"],
  "notes_ja": ["…"]
}
```

| `status` | 뜻 | 받는 필드 | 할 일 |
| --- | --- | --- | --- |
| `ok` | 안내 가능 | 위 전체 | 표시 |
| `ambiguous` | 품목 미정 | `candidates`, `total`, `message` | 고른 `item_seq`로 다시 호출 |
| `no_product` | 성분명만 확인 | `ingredients`, `message` | 성분만 표시 |
| `no_document` | 설명서를 못 받음 | `product`, `ingredients`, `message` | 성분과 원문 링크 표시 |
| `not_found` | 못 찾음 | `message` | 안내 문구 표시 |

주의: 후보 필드 이름이 `/info`는 `candidates`, `/prescription`·`/photo`는 `candidate_items`입니다.

| 필드 | 내용 |
| --- | --- |
| `translation` | `ok`, `no_api_key`, `failed`. `ok`가 아니면 `efficacy`·`cautions`가 `null`이니 `source`(한국어)를 씀 |
| `cautions[].kind` | `warning` 경고, `do_not` 금기, `consult` 복용 전 상담, `pregnancy` 임부·수유 |
| `amounts`, `per`, `per_ja` | 분량은 기준과 함께만 의미가 있음. `per`가 `null`이면 분량을 표시하지 않음 |
| `unrecognized_ingredients` | 사전에 없는 성분 (원문 표기) |
| `omitted` | 보여 주지 않은 조항 제목 |

## 4. `POST /v1/drug/ask`

요청

```json
{"item_seq": "202106092", "question": "お酒を飲んでもいいですか"}
```

`question`은 500자 이하. `item_seq` 대신 `name`(제품명)도 됩니다.

응답 (일부)

```json
{
  "status": "ok",
  "product": {"item_seq": "202106092", "name": "…", "url": "…"},
  "answer": "アルコールを摂取した人はこの薬を服用してはいけません [2]。…",
  "answer_status": "ok",
  "sources": [{"n": 1, "section": "사용상의주의사항", "title": "1. 경고", "text": "…", "score": 0.317}],
  "notes_ja": ["…"]
}
```

| 필드 | 내용 |
| --- | --- |
| `status` | `ok`, `no_document` (`message`만 옴) |
| `answer_status` | `ok`, `no_api_key`, `failed`. `ok`가 아니면 `answer`는 `null`, `sources`를 보여 줌 |
| `sources` | 근거 조각(한국어). 답의 `[1]`이 `n: 1` |

## 5. `GET /health`

```json
{"ok": true, "kr_products": 14643, "kr_source": "식약처 의약품 제품 허가정보"}
```

---

## 화면에 지켜야 할 것

- `notes_ja`와 원문 링크(`product.url`)를 함께 보여 줍니다.
- 분량은 기준(`per_ja`, 없으면 `per`)과 함께, 1회 복용량이 아니라고 표시합니다.
- 먹어도 된다거나 안전하다는 문구를 붙이지 않습니다.
- `cautions`가 비어도 "주의사항 없음"이라고 하지 않습니다.
- 약 사진은 이름과 생년월일을 가리고 찍도록 안내합니다.

## TypeScript에서 부르기

[clients/line-bot](../clients/line-bot/)의 두 파일을 씁니다.

| 함수 | 하는 일 |
| --- | --- |
| `createDrugClient()` | `photo`, `prescription`, `info`, `ask` 호출. 주소는 `KUSURI_DRUG_URL`, 제한 시간 60초 |
| `prescriptionMessage(res)` | `/photo`·`/prescription` 응답 → LINE 메시지 1개 |
| `infoMessage(res)` | `/info` 응답 → LINE 메시지 배열 (최대 5개) |
| `askMessage(res)` | `/ask` 응답 → LINE 메시지 1개 |
| `parseDrugPostback(data)` | 버튼 데이터 해석 |
| `errorMessage()` | 서버에 연결하지 못했을 때 |

버튼(postback) 데이터

| 값 | 뜻 |
| --- | --- |
| `drug:info:<item_seq>` | 그 약의 안내 |
| `drug:ask:<item_seq>` | 다음에 받은 글을 그 약에 대한 질문으로 처리 |
| `drug:none` | 후보 중에 없음 |
