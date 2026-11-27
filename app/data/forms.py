"""제품명에서 제형 추정. 같은 제형끼리 먼저 보여 주기 위해 쓴다 (정제 ↔ 파스 혼동 방지)."""
import re
import unicodedata

_JA = [
    ("eye", r"点眼|目薬|アイ.*(?:滴|ドロップ)"),
    ("nasal", r"点鼻|鼻炎スプレー|ナザール"),
    ("suppository", r"坐薬|坐剤"),
    ("patch", r"テープ|パップ|プラスター|パッチ|(?<!軟)膏"),
    ("topical", r"クリーム|軟膏|ゲル|ローション|外用液|スプレー"),
    ("oral", r"錠|カプセル|顆粒|細粒|散|シロップ|ドリンク|内服液|ゼリー|丸|トローチ|ドロップ"),
]
_KO = [
    ("injection", r"주사|주\(|수액"),
    ("eye", r"점안"),
    ("oral", r"현탁|내복액|시럽|츄어블|(?:정|캡슐|과립)(?:$|\(|[0-9])"),   # '겔포스엠현탁액'이 외용제로 가지 않게 먼저 본다
    ("nasal", r"점비|나잘|비강"),
    ("suppository", r"좌제|좌약|좌약제"),
    ("patch", r"파스|플라스타|플라스터|카타플라스마|패취|패치|첩부"),
    ("topical", r"크림|연고|겔|로션|외용액|스프레이"),
    ("oral", r"정|캡슐|과립|산$|시럽|내복액|현탁액|츄어블|액$"),
]


def guess_form(name: str) -> str | None:
    n = unicodedata.normalize("NFKC", name or "")
    for form, pat in (_KO if re.search(r"[가-힣]", n) else _JA):
        if re.search(pat, n):
            return form
    return None
