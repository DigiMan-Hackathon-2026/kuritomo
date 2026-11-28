"""실데이터(seed/kr_otc.json) 회귀 확인. 파일이 없으면 건너뛴다 (식약처 수집 후 생김)."""
import json
import unittest
import unittest.mock

from app import prescription as P
from app import seed

F = seed.SEED_DIR / "kr_otc.json"


@unittest.skipUnless(F.exists(), "seed/kr_otc.json 없음 (python scripts/fetch_kr_otc.py)")
class RealKr(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kr = json.loads(F.read_text(encoding="utf-8"))["products"]

    def test_prescription_names(self):
        P._index.cache_clear()
        with unittest.mock.patch.dict("os.environ", {"KR_SEED": ""}), \
             unittest.mock.patch("app.data.kr.products", return_value=self.kr):
            for name, want in [("니메겐연질캡슐 10mg", {"isotretinoin"}), ("후시딘연고", {"fusidic_acid"}),
                               ("오구멘틴정375mg", {"amoxicillin", "clavulanic_acid"})]:
                self.assertEqual({i["code"] for i in P.resolve(name)["ingredients"]}, want, name)
        P._index.cache_clear()
