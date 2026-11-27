# API 명세

| API | 하는 일 |
| --- | --- |
| `POST /v1/drug/similar` | 일본 약 → 비슷한 한국 약 |
| `POST /v1/drug/prescription` | 한국 처방전 → 성분, 일본 약과 겹치는 성분 |
| `POST /v1/drug/ask` | 한국 약 설명서 질문 ([rag.md](rag.md)) |

---

# 1. `POST /v1/drug/similar`

일본 약을 받아 비슷한 한국 약 목록을 돌려줍니다.

## 요청

```json
{"jan": "4987300058800"}
{"name": "ロキソニンS"}
{"name": "【第1類医薬品】ロキソニンS 12錠 解熱鎮痛薬 …"}
{"ingredients": ["Ibuprofen", "無水カフェイン"], "form": "oral"}
```

| 필드 | 내용 |
| --- | --- |
| `jan` | 바코드 숫자 |
| `name` | 제품명, 또는 OCR로 읽은 글자 전체 (안에서 제품명을 찾음) |
| `ingredients` | 성분명 목록 (일본어·한국어·영어 아무거나) |
| `form` | 제형 (선택): `oral` `patch` `topical` `eye` `nasal` `suppository` |

하나만 있어도 됩니다. 여럿이면 `jan` → `name` → `ingredients` 순으로 씁니다.

## 응답 상태 (`status`)

| status | 뜻 | 카드 쪽 처리 |
| --- | --- | --- |
| `ok` | 정상 | 결과 목록으로 카드 생성. 목록이 비어도 정상 ("見つかりませんでした") |
| `ambiguous` | 제품을 확정할 수 없음 (후보 1~5개) | `message`와 `candidates`로 Quick Reply → 고른 이름으로 다시 호출. 후보가 1개면 "この製品ですか？". "아니요" 선택지도 넣기 |
| `not_found` | 제품을 못 찾음 | "성분 표시 면을 찍어 주세요" → 성분을 읽어 `ingredients`로 다시 호출 |
| `no_ingredients` | 제품은 있는데 성분 데이터 없음 | "확인하지 못했습니다" |
| `unsupported_crude` | 한방약 | "한방약은 성분 비교를 지원하지 않습니다" |

## 결과 목록

| 필드 | 내용 | 카드 문구 예 |
| --- | --- | --- |
| `kr_similar` | 성분이 같거나 일부 겹치는 한국 일반약 | 同じ成分の韓国の薬 |
| `kr_same_class` | 성분은 다르지만 같은 종류의 약 | 成分は違いますが、同じ種類の薬 |
| `kr_rx_same` | 같은 성분이지만 한국에선 처방약 | 韓国では処方薬です |

`kr_similar`의 `tier`:
- `same`: 성분 구성이 같음
- `main`: 일부만 같음 (`missing`에 빠진 성분)

## 응답 예

`{"name": "バファリンA"}` — 목록은 1건씩만 표시

```json
{
  "status": "ok",
  "matched_by": "name_exact",
  "jp": {
    "name": "バファリンA", "maker": "ライオン株式会社", "form": "oral", "basis": "2錠中",
    "ingredients": [
      {"code": "aspirin", "ja": "アスピリン", "ko": "아스피린", "amount": "660mg"},
      {"code": "hydrotalcite", "ja": "合成ヒドロタルサイト", "ko": "히드로탈시트", "amount": "200mg"}
    ],
    "ingredients_scope": "full",
    "source_url": "https://www.pmda.go.jp/PmdaSearch/otcDetail/840001_J0601001404_05_01",
    "carry_candidates": []
  },
  "kr_similar": [{
    "name": "바이엘아스피린정500밀리그람", "company": "바이엘코리아(주)",
    "tier": "main", "score": 0.623, "form_match": true, "primary_match": true,
    "matched": [{"code": "aspirin", "ko": "아스피린"}],
    "missing": [{"code": "hydrotalcite", "ko": "히드로탈시트"}],
    "extra": [], "extra_unknown": [],
    "amounts": {"aspirin": "500mg"}, "per": "1정 중",
    "same_composition": {"count": 47, "names": ["보령바이오아스트릭스캡슐100밀리그램(아스피린장용과립)", "…"]}
  }],
  "kr_same_class": [{"name": "그날엔큐정", "tier": "class", "classes": ["antacid", "nsaid"]}],
  "kr_rx_same": [{"name": "디피아녹스서방캡슐", "matched": [{"ko": "아스피린"}]}],
  "kr_source": "식약처 의약품 제품 허가정보",
  "notes": []
}
```

## 카드에서 챙길 것

- `matched_by: "name_ocr"` → 헷갈리기 쉬운 글자(ソ/ン 등)를 같게 보고 찾은 결과입니다. 카드에 제품명을 한 번 보여 주세요.
- 제품이 확정되는 경우는 바코드 일치(`jan`), 이름 일치(`name_exact`), `name_ocr` 셋뿐입니다. OCR 전문처럼 다른 글자가 섞이면 `ambiguous`로 되묻습니다.
- `same_composition` → 성분 구성과 제형이 같은 다른 약의 개수와 이름(최대 3개)입니다. "同じ成分の薬がほか47件"처럼 쓰세요. 함량은 서로 다를 수 있습니다.
- `form_match: false` → "제형이 다릅니다 (예: 먹는 약 → 파스)"를 같이 보여 주세요.
- `caveat`가 있으면 → 일본 약 성분을 일부만 알고 있다는 뜻입니다. 문구를 그대로 보여 주세요.
- 성분표(`ingredients`)에 모르는 성분이 있으면 `same`이 나오지 않고, `jp.unknown_ingredients`와 `notes`에 알려 줍니다. 성분은 한 항목에 하나씩 보내 주세요.
- `item_seq` → 한국 약의 품목기준코드입니다. 설명서 질문에 그대로 보냅니다.
- 안내 문구는 한국어(`notes`, `caveat`)와 일본어(`notes_ja`, `caveat_ja`)가 함께 옵니다. 사용자에게는 일본어를 보여 주세요. 처방전 확인과 설명서 질문의 `notes`도 같습니다.
- 함량은 일본(`basis`, 예: 2錠中)과 한국(`per`, 예: 1정 중) 기준이 다릅니다. 나란히 보여 주기만 하고 비교하지 마세요.
- `carry_candidates` → 반입 주의 후보 성분입니다. 근거 확인 전이라 "확인 필요" 톤으로만 써 주세요.
- "대신 먹어도 된다"는 표현은 쓰지 않습니다.

## 필드 참고

| 필드 | 뜻 |
| --- | --- |
| `ingredients_scope` | `full` 전체 성분 / `selfmed_only` 공표 리스트 성분만 / `input` 직접 입력 / `none` 없음 |
| `primary_match` | 주성분이 맞았는지. `false`면 제산제·비타민 같은 보조 성분만 같음 |
| `extra` / `extra_unknown` | 한국 약에만 있는 성분 / 그중 사전에 없는 성분 (대부분 생약) |
| `crude_also` | 일본 약과 같은 생약이 한국 약에도 있음 |
| `skipped_crude` | 비교에서 뺀 일본 약의 생약 |
| `score` | 0~1. 겹치는 성분이 많고 드물수록 높음 |

---

# 2. `POST /v1/drug/prescription`

## 요청

```json
{"drugs": ["록소프로펜나트륨정", "무코스타정", "후시딘연고"], "my_jp": ["ロキソニンS"]}
```

| 필드 | 내용 |
| --- | --- |
| `drugs` | 처방전의 한국 약 이름 목록 (**권장**) |
| `text` | 처방전 OCR 전문. `drugs`가 없을 때만 씀. 띄어쓰기가 든 이름은 놓칠 수 있음 |
| `my_jp` | 가진 일본 약의 이름 또는 바코드 (선택) |
| `my_jp_ingredients` | 일본 약 성분표에서 읽은 성분명 (선택) |

## 응답 예

```json
{
  "status": "ok",
  "drugs": [{
    "input": "무코스타정", "status": "found", "matched_by": "product_name",
    "name": "무코스타정(레바미피드)",
    "ingredients": [{"code": "rebamipide", "ko": "레바미피드", "ja": "レバミピド", "cls": "gastroprotective"}],
    "unrecognized_ingredients": [], "complete": true
  }],
  "my_jp": [{"input": "ロキソニンS", "status": "found", "name": "ロキソニンS", "complete": true}],
  "overlap": {"status": "duplicate", "duplicates": [{"ingredient": {"ko": "록소프로펜"}, "kr_drug": "록소프로펜나트륨정", "jp_drug": "ロキソニンS"}], "same_class": [], "complete": true},
  "notes": ["읽은 약의 개수가 처방전과 같은지 확인해 주세요."]
}
```

## 약마다의 `status`

| status | 카드 쪽 처리 |
| --- | --- |
| `found` | 성분 표시. `unrecognized_ingredients`가 있으면 원문 그대로 함께 표시 |
| `ambiguous` | `candidates`로 되묻기 → 고른 이름으로 다시 호출 |
| `not_found` | "확인하지 못한 약"으로 표시 |

전체 `status`가 `no_drugs`면 약 이름을 하나도 읽지 못한 것입니다.

## 겹침 판정 `overlap.status`

| status | 뜻 | 카드 문구 예 |
| --- | --- | --- |
| `duplicate` | 같은 성분이 있음 | 同じ成分があります。薬剤師に相談してください |
| `same_class` | 같은 계열이 있음 | 同じ種類の薬があります。薬剤師に相談してください |
| `no_overlap_found` | 양쪽 성분을 모두 확인했고 겹치지 않음 | 同じ成分は見つかりませんでした |
| `cannot_confirm` | 성분을 다 알지 못함 | 確認できませんでした |
| `not_checked` | 일본 약을 보내지 않음 | - |

- **"안전합니다", "같이 먹어도 됩니다"는 쓰지 않습니다.** 겹침 확인은 상호작용 검사가 아닙니다.
- `duplicate`·`same_class`라도 `complete: false`면 확인하지 못한 성분이 남아 있습니다.
- 대부분의 일본 약은 성분을 일부만 알아서 `cannot_confirm`이 자주 나옵니다. 성분표를 `my_jp_ingredients`로 보내면 줄어듭니다.
