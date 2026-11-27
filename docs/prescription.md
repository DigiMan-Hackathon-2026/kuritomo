# 약 이름 목록 확인 (`POST /v1/drug/prescription`)

약 이름들을 받아 각 약의 성분과 품목기준코드를 돌려줍니다. 경로 이름은 `prescription`이지만 처방전 사진은 다루지 않습니다.

## 요청

```json
{"drugs": ["타이레놀정500mg", "펠루비정"]}
```

| 필드 | 내용 |
| --- | --- |
| `drugs` | 약 이름 목록 (**권장**) |
| `text` | OCR 전문. `drugs`가 없을 때만 씀. 띄어쓰기가 든 이름은 놓칠 수 있고, 환자 이름이 약 이름으로 뽑힐 수 있음 |

## 응답

| 필드 | 내용 |
| --- | --- |
| `status` | `ok`, `no_drugs` (약 이름을 하나도 읽지 못함) |
| `drugs` | 약마다의 결과 |
| `notes`, `notes_ja` | 안내 문구 (한국어, 일본어) |

약마다의 필드

| 필드 | 내용 |
| --- | --- |
| `status` | `found`, `ambiguous`, `not_found` |
| `matched_by` | `product_name` (품목명), `ingredient_name` (성분명만 확인) |
| `item_seq` | 품목이 하나로 정해지면 품목기준코드, 아니면 `null` |
| `candidate_items` | 고를 수 있는 품목 (`item_seq`, `name`, `company`) |
| `ingredients` | 성분 (`ja`, `ko`, `en`) |
| `unrecognized_ingredients` | 사전에 없는 성분 (원문 표기) |
| `complete` | 성분을 전부 확인했는지 |

## 다음 단계

- `item_seq`가 있으면 [info.md](info.md)의 `/v1/drug/info`에 그대로 보냅니다.
- `null`이고 `candidate_items`가 있으면 사용자가 고르게 합니다 (함량이 다른 제품이 섞인 경우 등).
- `not_found`는 "확인하지 못한 약"으로 표시합니다.
