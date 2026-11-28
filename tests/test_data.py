"""성분명 정규화, 제형 추정, 식약처 응답 변환."""
import unittest

from app.data.forms import guess_form
from app.rules import basis
from app.rules.normalize import normalize
from scripts.fetch_kr_otc import amounts, items, to_product


class Normalize(unittest.TestCase):
    def test_longest_match_first(self):
        self.assertEqual(normalize("イブプロフェンピコノール"), "ibuprofen_piconol")
        self.assertEqual(normalize("サリチル酸メチル"), "methyl_salicylate")
        self.assertEqual(normalize("ジヒドロコデインリン酸塩"), "dihydrocodeine")

    def test_ja_ko_prefix_salt(self):
        self.assertEqual(normalize("ロキソプロフェンナトリウム水和物"), "loxoprofen")
        self.assertEqual(normalize("록소프로펜나트륨수화물"), "loxoprofen")
        self.assertEqual(normalize("dl-メチルエフェドリン塩酸塩"), "methylephedrine")
        self.assertEqual(normalize("無水カフェイン"), "caffeine")
        self.assertEqual(normalize("l-멘톨"), "menthol")
        self.assertIsNone(normalize("なぞの成分"))

    def test_word_boundary_and_kr_spellings(self):
        # 식약처 원문 대조로 찾은 오매칭
        self.assertEqual(normalize("Dexibuprofen"), "dexibuprofen")
        self.assertEqual(normalize("Pseudoephedrine Hydrochloride"), "pseudoephedrine")
        self.assertIsNone(normalize("Buspirone Hydrochloride"))
        self.assertEqual(normalize("[M202904]니코틴아마이드"), "nicotinamide")
        self.assertEqual(normalize("[M222865]수도에페드린염산염"), "pseudoephedrine")
        self.assertEqual(normalize("염화나트륨"), "sodium_chloride")
        self.assertEqual(normalize("Tocopherol Acetate Powder 50%"), "tocopherol")

    def test_salts_and_languages(self):
        self.assertEqual(normalize("Chlorpheniramine Maleate"), "chlorpheniramine")
        self.assertEqual(normalize("[M040702]아세트아미노펜"), "acetaminophen")
        self.assertEqual(normalize("Acetylsalicylic Acid"), "aspirin")
        self.assertEqual(normalize("ペミロラストカリウム"), "pemirolast")


class Forms(unittest.TestCase):
    def test_guess(self):
        self.assertEqual(guess_form("ロキソニンS温感テープ"), "patch")
        self.assertEqual(guess_form("ロイヒつぼ膏"), "patch")
        self.assertEqual(guess_form("ベトネベート軟膏"), "topical")
        self.assertEqual(guess_form("타이레놀정500밀리그람"), "oral")
        self.assertEqual(guess_form("신신파스아렉스"), "patch")
        self.assertEqual(guess_form("겔포스엠현탁액"), "oral")
        self.assertEqual(guess_form("제일에페드린염산염주사액4%"), "injection")


class MfdsParser(unittest.TestCase):
    def test_parse_response(self):
        resp = {"header": {"resultCode": "00"}, "body": {"totalCount": 2, "items": [
            {"ITEM_SEQ": "1", "ITEM_NAME": "테스트정", "ENTP_NAME": "가", "ETC_OTC_CODE": "일반의약품",
             "MAIN_INGR_ENG": "Ibuprofen|Caffeine Anhydrous", "MAIN_ITEM_INGR": "[M1]이부프로펜|[M2]무수카페인"},
            {"ITEM_SEQ": "2", "ITEM_NAME": "취소정", "ETC_OTC_CODE": "일반의약품", "CANCEL_NAME": "취소"},
        ]}}
        its, total = items(resp)
        self.assertEqual(total, 2)
        p = to_product(its[0])
        self.assertTrue(p["otc"])
        self.assertEqual(p["ingredients"], ["ibuprofen", "caffeine"])
        self.assertEqual(p["form"], "oral")
        self.assertIsNone(to_product(its[1]))

    def test_amounts_and_filters(self):
        it = {"ITEM_SEQ": "3", "ITEM_NAME": "게보린정", "ETC_OTC_CODE": "일반의약품", "MAKE_MATERIAL_FLAG": "완제의약품",
              "MAIN_ITEM_INGR": "[M040353]아세트아미노펜|[M223183]카페인무수물", "TOTAL_CONTENT": "1정 중",
              "MATERIAL_NAME": "총량 : 1정|성분명 : 아세트아미노펜|분량 : 300.0|단위 : 밀리그램|규격 : USP|성분정보 : ;"
                               "총량 : 1정|성분명 : 카페인무수물|분량 : 50|단위 : 밀리그램|규격 : KP|성분정보 :",
              "BAR_CODE": "8806478000403,8806478000410", "ATC_CODE": "N02BE51"}
        p = to_product(it)
        self.assertEqual((p["amounts"], p["per"]), ({"acetaminophen": "300mg", "caffeine": "50mg"}, "1정"))
        self.assertEqual(p["barcodes"][0], "8806478000403")
        self.assertIsNone(to_product(it | {"ITEM_NAME": "게보린정(수출용)"}))
        self.assertIsNone(to_product(it | {"MAKE_MATERIAL_FLAG": "원료의약품"}))

    def test_amounts_keep_their_basis(self):
        def row(total, name, qty):
            return f"총량 : {total}|성분명 : {name}|분량 : {qty}|단위 : 밀리그램"

        syrup = ";".join([row("이 약 100mL 중", "클로르페니라민말레산염", 15), row("이 약 20mL 중", "클로르페니라민말레산염", 3)])
        self.assertEqual(amounts(syrup), ({"chlorpheniramine": "15mg"}, "이 약 100mL 중"))
        two_tablets = ";".join([row("1정500밀리그램", "카페인무수물", 50), row("1정600밀리그램", "카페인무수물", 30)])
        self.assertEqual(amounts(two_tablets), ({}, None))
        self.assertEqual(amounts(row("", "카페인무수물", 50)), ({}, None))

    def test_basis_in_japanese(self):
        for ko, ja in (("이 약 100mL 중", "100mL"), ("1정615.04밀리그램", "1錠"), ("이 약 1정(110mg) 중", "1錠"),
                       ("1,000밀리리터 중", "1,000mL"), ("1캡슐", "1カプセル"), ("1그램", "1g"), ("1,3층", None),
                       ("", None), (None, None)):
            self.assertEqual(basis.ja(ko), ja, ko)


if __name__ == "__main__":
    unittest.main()
