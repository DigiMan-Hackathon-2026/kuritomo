"""실데이터(seed/kr_otc.json) 회귀 확인. 파일이 없으면 건너뛴다 (식약처 수집 후 생김)."""
import json
import unittest
import unittest.mock

from app import seed
from app.data import jp
from app.rules.similar import find_similar

F = seed.SEED_DIR / "kr_otc.json"


@unittest.skipUnless(F.exists(), "seed/kr_otc.json 없음 (python scripts/fetch_kr_otc.py)")
class RealKr(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kr = json.loads(F.read_text(encoding="utf-8"))["products"]

    def top(self, name, n=2):
        prod = jp.lookup(name=name)["product"]
        return find_similar(prod["ingredients"], self.kr, jp_form=prod.get("form"))["kr_similar"][:n]

    def test_eve_dx_same_composition(self):
        t = self.top("イブクイック頭痛薬DX", 1)[0]
        self.assertEqual(t["tier"], "same")   # 그날엔큐정: 이부프로펜·산화마그네슘·알릴이소프로필아세틸요소·카페인

    def test_cabagin_korean_version(self):
        names = [x["name"] for x in self.top("キャベジンコーワα")]
        self.assertTrue(any("카베진코와알파" in n for n in names))

    def test_prescription_names(self):
        from app import prescription as P
        P._index.cache_clear()
        with unittest.mock.patch.dict("os.environ", {"KR_SEED": ""}), \
             unittest.mock.patch("app.data.kr.products", return_value=self.kr):
            for name, want in [("니메겐연질캡슐 10mg", {"isotretinoin"}), ("후시딘연고", {"fusidic_acid"}),
                               ("오구멘틴정375mg", {"amoxicillin", "clavulanic_acid"})]:
                self.assertEqual({i["code"] for i in P.resolve(name)["ingredients"]}, want, name)
        P._index.cache_clear()

    def test_shin_sedes_analgesic_first(self):
        codes = {x["code"] for x in self.top("新セデス錠", 1)[0]["matched"]}
        self.assertTrue({"ethenzamide", "acetaminophen"} <= codes)

    def test_bufferin_aspirin_first(self):
        self.assertIn("아스피린", self.top("バファリンA", 1)[0]["name"])

    def test_loxonin_only_patch_in_kr_otc(self):
        t = self.top("ロキソニンS", 1)[0]
        self.assertEqual((t["tier"], t["form_match"]), ("same", False))
