"""약 이름 확인. 실행: python3 -m unittest"""
import unittest
from unittest import mock

from app import prescription as P

RX = "처방전 하늘피부과의원 록소프로펜나트륨정 60mg 1일 3회 3일분 레바미피드정 100mg 1일 3회 3일분 퓨시드산나트륨연고 2% 1일 2회 도포"
FAKE = [
    {"key": "1", "name": "가나정10밀리그램(세티리진염산염)", "ingredients": ["cetirizine"], "unmapped": []},
    {"key": "2", "name": "다라정5밀리그램(세티리진염산염)", "ingredients": ["cetirizine"], "unmapped": []},
    {"key": "3", "name": "다라정10밀리그램(로라타딘)", "ingredients": ["loratadine"], "unmapped": []},
    {"key": "4", "name": "위생약정", "ingredients": [], "unmapped": ["Some Extract"]},
]


def codes(d):
    return [i["code"] for i in d["ingredients"]]


class Resolve(unittest.TestCase):
    def setUp(self):
        P._index.cache_clear()
        self.patch = mock.patch("app.data.kr.products", return_value=FAKE)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        P._index.cache_clear()

    def test_name_without_dose(self):
        r = P.resolve("가나정")
        self.assertEqual((r["status"], codes(r)), ("found", ["cetirizine"]))

    def test_same_base_name_different_ingredients_asks(self):
        self.assertEqual(P.resolve("다라정")["status"], "ambiguous")
        self.assertEqual(codes(P.resolve("다라정10밀리그램(로라타딘)")), ["loratadine"])

    def test_typo_asks_not_confirms(self):
        r = P.resolve("가니정")
        self.assertNotEqual(r["status"], "found")

    def test_ingredient_name_exact_only(self):
        self.assertEqual(codes(P.resolve("레바미피드정")), ["rebamipide"])
        self.assertNotEqual(P.resolve("레바미피드복합플러스정")["status"], "found")

    def test_unknown_ingredient_not_complete(self):
        self.assertFalse(P.analyze(drugs=["위생약정"])["drugs"][0]["complete"])


class Analyze(unittest.TestCase):
    def test_extract_from_text(self):
        self.assertEqual(P.extract(RX), ["록소프로펜나트륨정", "레바미피드정", "퓨시드산나트륨연고"])

    def test_text_input_is_noted(self):
        r = P.analyze(text=RX)
        self.assertEqual((r["status"], len(r["drugs"]), len(r["notes"])), ("ok", 3, len(r["notes_ja"])))
        self.assertGreater(len(r["notes"]), len(P.analyze(drugs=["레바미피드정"])["notes"]))

    def test_no_drugs(self):
        self.assertEqual(P.analyze(text="ぼやけた写真")["status"], "no_drugs")
