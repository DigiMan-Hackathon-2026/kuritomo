"""비슷한 한국 약 찾기 (도일 범위). 실행: python3 -m unittest -v"""
import unittest

from app.data import jp
from app.data.forms import guess_form
from app.rules.normalize import normalize, split_panel
from app.rules.similar import find_similar
from app.similar_service import similar
from scripts.fetch_kr_otc import items, to_product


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


class JapanLookup(unittest.TestCase):
    def test_jan(self):
        r = jp.lookup(jan="4987300058800")
        self.assertEqual(r["status"], "found")
        self.assertEqual(r["product"]["name"], "イブクイック頭痛薬DX")
        self.assertEqual(r["product"]["ingredients"][0], "ibuprofen")   # 수동 보충으로 전체 4성분

    def test_fullwidth_name(self):
        self.assertEqual(jp.lookup(name="ロキソニンS")["product"]["name"], "ロキソニンS")

    def test_ambiguous(self):
        r = jp.lookup(name="イブクイック")
        self.assertEqual(r["status"], "ambiguous")
        self.assertGreaterEqual(len(r["candidates"]), 2)

    def test_pack_text_removed(self):
        r = jp.lookup(name="【第1類医薬品】ロキソニンS 12錠")
        self.assertEqual((r["matched_by"], r["product"]["name"]), ("name_exact", "ロキソニンS"))

    def test_name_inside_longer_text_asks(self):
        r = jp.lookup(name="【第1類医薬品】ロキソニンS 12錠 解熱鎮痛薬")
        self.assertEqual(r["status"], "ambiguous")
        self.assertEqual(r["candidates"][0], "ロキソニンS")

    def test_never_confirms_longer_name_as_shorter_product(self):
        # 이전에는 'アイリス'로 확정됐다
        r = jp.lookup(name="アイリス フォソ リフレベシュ")
        self.assertEqual(r["status"], "ambiguous")
        self.assertIn("アイリス フォン リフレッシュ", r["candidates"])

    def test_manual_full_composition_overrides_list(self):
        p = jp.lookup(name="パブロンゴールドA〈錠〉")["product"]
        self.assertEqual(p["ingredients_scope"], "full")
        self.assertEqual(len(p["ingredients"]), 7)

    def test_not_found(self):
        self.assertEqual(jp.lookup(name="存在しない薬")["status"], "not_found")

    def test_ocr_typos(self):
        # OCR이 자주 헷갈리는 글자: ソ/ン, 二(한자)/ニ, 口(한자)/ロ, 작은 ァ/ア, α/a, ツ/ッ
        for typo, name in [("ロキソニソS", "ロキソニンS"), ("ロキソ二ンS", "ロキソニンS"),
                           ("パブ口ンゴールドA錠", "パブロンゴールドA<錠>"), ("バフアリンA", "バファリンA"),
                           ("イブクイツク頭痛薬DX", "イブクイック頭痛薬DX")]:
            r = jp.lookup(name=typo)
            self.assertEqual((r["status"], r["product"]["name"]), ("found", name), typo)
            self.assertEqual(r["matched_by"], "name_ocr")

    def test_greek_letter_difference_asks(self):
        r = jp.lookup(name="キャベジンコーワa")
        self.assertEqual((r["status"], r["candidates"][0]), ("ambiguous", "キャベジンコーワα"))

    def test_typo_inside_ocr_text(self):
        r = jp.lookup(name="第1類医薬品 ロキソニソS 12錠")
        self.assertEqual(r["product"]["name"], "ロキソニンS")


class Similar(unittest.TestCase):
    KR = [
        {"name": "A정", "otc": True, "form": "oral", "ingredients": ["ibuprofen"]},
        {"name": "B정", "otc": True, "form": "oral", "ingredients": ["ibuprofen", "caffeine"]},
        {"name": "C파스", "otc": True, "form": "patch", "ingredients": ["ibuprofen"]},
        {"name": "D정", "otc": True, "form": "oral", "ingredients": ["aspirin"]},
        {"name": "E정", "otc": True, "form": "oral", "ingredients": ["acetaminophen", "caffeine"]},
        {"name": "F정", "rx": True, "form": "oral", "ingredients": ["loxoprofen"]},
    ]

    def test_same_first_and_form_preferred(self):
        r = find_similar(["ibuprofen"], self.KR, jp_form="oral")
        self.assertEqual([x["name"] for x in r["kr_similar"]][:2], ["A정", "C파스"])
        self.assertEqual(r["kr_similar"][0]["tier"], "same")
        self.assertFalse(r["kr_similar"][1]["form_match"])

    def test_common_ingredient_weighs_less(self):
        # 카페인은 흔해서 가중치가 낮다 → 이부프로펜+카페인 약은 이부프로펜이 맞은 B가 카페인만 맞은 E보다 위
        r = find_similar(["ibuprofen", "caffeine"], self.KR, jp_form="oral")
        names = [x["name"] for x in r["kr_similar"]]
        self.assertEqual(names[0], "B정")
        self.assertLess(names.index("A정"), names.index("E정"))

    def test_class_tier_and_rx(self):
        r = find_similar(["loxoprofen"], self.KR)
        self.assertEqual(r["kr_similar"], [])
        self.assertTrue(all(x["tier"] == "class" for x in r["kr_same_class"]))
        self.assertEqual(r["kr_rx_same"][0]["name"], "F정")

    def test_crude_only(self):
        self.assertEqual(find_similar(["ephedra_herb"], self.KR)["status"], "unsupported_crude")

    def test_unknown_kr_ingredients_lower_score_and_not_same(self):
        # 생약 여러 개 + 멘톨인 약이 '멘톨 단일제'처럼 1등이 되면 안 된다
        kr = [{"name": "생약드링크", "otc": True, "ingredients": ["menthol"],
               "unmapped": ["Cinnamon Bark", "Ginger", "Clove"]},
              {"name": "멘톨정", "otc": True, "ingredients": ["menthol"]}]
        r = find_similar(["menthol"], kr)
        self.assertEqual(r["kr_similar"][0]["name"], "멘톨정")
        drink = r["kr_similar"][1]
        self.assertEqual(drink["tier"], "main")
        self.assertEqual(drink["extra_unknown"], ["Cinnamon Bark", "Ginger", "Clove"])
        self.assertLess(drink["score"], r["kr_similar"][0]["score"])

    def test_same_composition_grouped(self):
        kr = [{"name": f"이부{i}", "otc": True, "form": "oral", "ingredients": ["ibuprofen"]} for i in range(6)]
        kr += [{"name": "복합", "otc": True, "form": "oral", "ingredients": ["ibuprofen", "caffeine"]},
               {"name": "파스", "otc": True, "form": "patch", "ingredients": ["ibuprofen"]}]
        r = find_similar(["ibuprofen"], kr)["kr_similar"]
        self.assertEqual([x["name"] for x in r], ["이부0", "파스", "복합"])
        self.assertEqual(r[0]["same_composition"], {"count": 5, "names": ["이부1", "이부2", "이부3"]})

    def test_primary_ingredient_ranks_above_adjunct(self):
        # バファリンA = 아스피린 + 히드로탈시트(제산, 보조). 제산제 단일제가 아스피린보다 위에 오면 안 된다
        kr = [{"name": "제산제", "otc": True, "ingredients": ["hydrotalcite"]},
              {"name": "아스피린정", "otc": True, "ingredients": ["aspirin"]},
              {"name": "아스피린정2", "otc": True, "ingredients": ["aspirin"]}]
        r = find_similar(["aspirin", "hydrotalcite"], kr)
        self.assertEqual(r["kr_similar"][0]["name"], "아스피린정")
        self.assertEqual(r["kr_similar"][0]["same_composition"]["names"], ["아스피린정2"])
        self.assertTrue(r["kr_similar"][0]["primary_match"])
        self.assertFalse(r["kr_similar"][-1]["primary_match"])

    def test_sedative_is_adjunct(self):
        # 新セデス錠: 진정 보조 성분만 맞은 약이 진통 성분이 맞은 약보다 위로 오면 안 된다
        kr = [{"name": "보조만", "otc": True, "ingredients": ["apronalide", "caffeine", "ibuprofen"]},
              {"name": "진통", "otc": True, "ingredients": ["ethenzamide", "acetaminophen", "caffeine"]}]
        kr += [{"name": f"흔한{i}", "otc": True, "ingredients": ["acetaminophen", "ethenzamide", "caffeine"]}
               for i in range(5)]   # 진통 성분이 흔해서 가중치가 낮은 상황
        r = find_similar(["ethenzamide", "acetaminophen", "apronalide", "caffeine"], kr)["kr_similar"]
        self.assertEqual(r[0]["name"], "진통")
        self.assertFalse(r[-1]["primary_match"])

    def test_same_crude_not_penalized(self):
        # 일본 약의 생약은 비교에서 빼지만, 한국 약에도 같은 생약이 있으면 감점하지 않는다 (카베진코와알파정)
        kr = [{"name": "한국판", "otc": True, "ingredients": ["mmsc", "perilla_herb"]},
              {"name": "다른생약", "otc": True, "ingredients": ["mmsc", "ephedra_herb"]}]
        r = find_similar(["mmsc", "perilla_herb"], kr)
        top = r["kr_similar"][0]
        self.assertEqual((top["name"], top["tier"], top["extra"]), ("한국판", "same", []))
        self.assertEqual([c["code"] for c in top["crude_also"]], ["perilla_herb"])
        self.assertEqual(r["kr_similar"][1]["tier"], "main")

    def test_rx_same_composition_first_and_no_injection(self):
        kr = [{"name": "복합정", "rx": True, "form": "oral", "ingredients": ["loxoprofen", "caffeine"]},
              {"name": "단일주사", "rx": True, "form": "injection", "ingredients": ["loxoprofen"]},
              {"name": "단일정", "rx": True, "form": "oral", "ingredients": ["loxoprofen"]}]
        self.assertEqual([x["name"] for x in find_similar(["loxoprofen"], kr)["kr_rx_same"]], ["단일정", "복합정"])


class Service(unittest.TestCase):
    def test_bufferin_to_aspirin(self):
        r = similar(name="バファリンA")   # 전체 성분: 아스피린 + 합성히드로탈시트(제산)
        top = r["kr_similar"][0]
        self.assertIn("아스피린", top["name"])
        self.assertEqual(top["tier"], "main")
        self.assertEqual([m["code"] for m in top["missing"]], ["hydrotalcite"])

    def test_list_only_product_not_called_same(self):
        r = similar(name="イブクイック頭痛薬")   # 리스트에만 있음 (세제 대상 성분 = 이부프로펜만)
        top = r["kr_similar"][0]
        self.assertEqual(r["jp"]["ingredients_scope"], "selfmed_only")
        self.assertEqual(top["tier"], "main")    # 전체 성분을 모르므로 same으로 단정하지 않음
        self.assertIn("caveat", top)
        self.assertTrue(r["notes"])

    def test_full_composition_can_be_same(self):
        r = similar(name="ロイヒつぼ膏")   # 수동 보충(전체 성분) → 등급 낮추지 않음
        self.assertNotIn("caveat", r["kr_similar"][0])

    def test_ambiguous_passthrough(self):
        self.assertEqual(similar(name="イブクイック")["status"], "ambiguous")

    def test_crude_parts_skipped_but_rest_compared(self):
        r = similar(name="キャベジンコーワα")
        self.assertEqual(r["status"], "ok")
        self.assertEqual({x["code"] for x in r["skipped_crude"]}, {"perilla_herb", "swertia_herb"})
        self.assertEqual(r["jp"]["basis"], "6錠中")

    def test_amounts_from_manual(self):
        r = similar(name="バファリンA")
        amt = {i["code"]: i["amount"] for i in r["jp"]["ingredients"]}
        self.assertEqual(amt, {"aspirin": "660mg", "hydrotalcite": "200mg"})

    def test_no_ingredient_data(self):
        from unittest import mock
        fake = {"status": "found", "matched_by": "name_exact", "product": {
            "name": "X", "ingredients": [], "ingredients_scope": "none", "source": "test"}}
        with mock.patch("app.data.jp.lookup", return_value=fake):
            self.assertEqual(similar(name="X")["status"], "no_ingredients")

    def test_ocr_note(self):
        r = similar(name="ロキソニソS")
        self.assertEqual(r["matched_by"], "name_ocr")
        self.assertTrue(any("헷갈리기" in n for n in r["notes"]))

    def test_single_candidate_asks_yes_no(self):
        r = similar(name="ヒフーヂER軟膏")
        self.assertEqual((r["status"], r["candidates"]), ("ambiguous", ["ヒフールER軟膏"]))
        self.assertEqual(r["message"]["ko"], "이 제품이 맞나요?")

    def test_ingredients_input(self):
        r = similar(ingredients=["Ibuprofen", "なぞ成分"])
        self.assertEqual(r["jp"]["unknown_ingredients"], ["なぞ成分"])
        self.assertTrue(r["kr_similar"])

    def test_unknown_ingredient_is_never_same(self):
        known = similar(ingredients=["イブプロフェン"])
        self.assertEqual(known["kr_similar"][0]["tier"], "same")
        self.assertEqual(known["notes"], [])
        # 목록의 다른 항목이든, 한 문자열에 붙어 오든 모르는 성분이 있으면 same이 아니다
        for ings in (["イブプロフェン", "なぞ成分"], ["イブプロフェン、なぞ成分"]):
            r = similar(ingredients=ings)
            self.assertEqual(r["jp"]["unknown_ingredients"], ["なぞ成分"])
            self.assertNotIn("same", [x["tier"] for x in r["kr_similar"]])
            self.assertIn("caveat", r["kr_similar"][0])
            self.assertTrue(r["notes"])
            self.assertIn("なぞ成分", r["notes_ja"][0])
            self.assertIn("caveat_ja", r["kr_similar"][0])

    def test_panel_split_keeps_amounts(self):
        self.assertEqual(split_panel(["アスコルビン酸 1,000mg", "A、B,C"]), ["アスコルビン酸 1,000mg", "A", "B", "C"])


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
        self.assertEqual(p["amounts"], {"acetaminophen": "300mg", "caffeine": "50mg"})
        self.assertEqual(p["barcodes"][0], "8806478000403")
        self.assertIsNone(to_product(it | {"ITEM_NAME": "게보린정(수출용)"}))
        self.assertIsNone(to_product(it | {"MAKE_MATERIAL_FLAG": "원료의약품"}))


if __name__ == "__main__":
    unittest.main()
