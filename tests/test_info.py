import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import info, permit, prescription, translate
from app.rag import answer

EE = '<DOC><SECTION title=""><ARTICLE title="1. 두통" /></SECTION></DOC>'


def article(title, *lines):
    body = "".join(f"<PARAGRAPH><![CDATA[{x}]]></PARAGRAPH>" for x in lines)
    return f'<ARTICLE title="{title}">{body}</ARTICLE>'


def nb(*articles, title=""):
    return f'<SECTION title="{title}">{"".join(articles)}</SECTION>'


NB = "<DOC>" + nb(
    article("1. 다음 환자에는 투여하지 말 것.", "1) 위궤양 환자", "2) 15세 미만"),
    article("2. 이상반응", "발진"),
    article("3. 임부에 대한 투여", "투여하지 않는다"),
    article("4. 경고", "간 손상"),
    article("5. 저장상의 주의사항", "실온 보관")) + "</DOC>"


class ClassifyTest(unittest.TestCase):
    def test_titles(self):
        for title, want in (
                ("1. 경고", "warning"),
                ("2. 다음과 같은 사람은 이 약을 복용하지 말 것", "do_not"),
                ("3. 이 약을 복용하는 동안 다음의 약을 복용하지 말 것.", "do_not"),
                ("3. 다음 환자에는 신중히 투여할 것", "consult"),
                ("4. 다음과 같은 사람은 이 약을 복용하기 전에 의사, 약사와 상의 할 것", "consult"),
                ("7. 임부 및 수유부에 대한 투여", "pregnancy"),
                ("5. 다음과 같은 경우 이 약의 복용을 즉각 중지하고 의사와 상의할 것", None),
                ("4. 이상반응", None), ("6. 상호작용", None), ("11. 보관 및 취급상의 주의사항", None)):
            self.assertEqual(info.kind(title), want, title)

    def test_all_lines_of_shown_articles_and_order(self):
        shown, omitted = info.cautions(NB, "가나정")
        self.assertEqual([c["kind"] for c in shown], ["warning", "do_not", "pregnancy"])
        self.assertEqual(shown[1]["items"], ["1) 위궤양 환자", "2) 15세 미만"])
        self.assertEqual(omitted, ["2. 이상반응", "5. 저장상의 주의사항"])

    def test_picks_the_section_of_this_dosage_form(self):
        xml = "<DOC>" + "".join(nb(article("1. 사용하지 말 것", x), title=f"({x})") for x in ("정제", "연고제")) + "</DOC>"
        self.assertEqual([c["items"] for c in info.cautions(xml, "가나연고(성분)")[0]], [["연고제"]])
        self.assertEqual(len(info.cautions(xml, "가나액")[0]), 2)   # 못 고르면 전부
        ee = '<DOC><ARTICLE title="">' + "".join(
            f"<PARAGRAPH>{x}</PARAGRAPH>" for x in ("(정제)", "골수염", "(연고제)", "농가진")) + "</ARTICLE></DOC>"
        self.assertEqual(info.efficacy(ee, "가나연고"), ["(연고제)", "농가진"])
        self.assertEqual(info.efficacy(ee, "가나정"), ["(정제)", "골수염"])
        self.assertEqual(len(info.efficacy(ee, "가나액")), 4)

    def test_broken_document(self):
        self.assertEqual((info.cautions("<DOC>", "a"), info.efficacy(None)), (([], []), []))


class TranslationCheckTest(unittest.TestCase):
    def test_rejects_lost_numbers_and_hangul(self):
        self.assertTrue(translate.good("15세 미만, 1일 4,000mg", "15歳未満、1日4000mg"))
        self.assertTrue(translate.good("2차 감염", "二次感染"))
        self.assertTrue(translate.good("태아순환지속증(PEC)", "胎児循環持続症（PEC）"))
        for src, ja in (("(PEC)", "(PFC)"), ("15세 미만", "子供"), ("1일 1회", "1日に服用"), ("두통", "두통"), ("두통", ""), ("두통", None)):
            self.assertFalse(translate.good(src, ja), (src, ja))

    def _reply(self, items):
        body = {"candidates": [{"content": {"parts": [{"text": json.dumps(items)}]}}]}
        return io.BytesIO(json.dumps(body).encode())

    def test_missing_line_is_retried_then_fails(self):
        with mock.patch.object(answer, "api_key", return_value="x"), mock.patch(
                "urllib.request.urlopen", side_effect=lambda *a, **k: self._reply([{"i": 0, "ja": "頭痛"}])) as net:
            self.assertEqual(translate.translate(["두통", "치통"]), (None, "failed"))
            self.assertEqual(net.call_count, 2)

    def test_retry_fills_the_missing_line(self):
        replies = [self._reply([{"i": 0, "ja": "頭痛"}]), self._reply([{"i": 1, "ja": "歯痛"}])]
        with mock.patch.object(answer, "api_key", return_value="x"), \
                mock.patch("urllib.request.urlopen", side_effect=replies):
            self.assertEqual(translate.translate(["두통", "치통"]), (["頭痛", "歯痛"], "ok"))


class ResolveItemTest(unittest.TestCase):
    PRODUCTS = [{"key": k, "name": n, "ingredients": ["acetaminophen"]} for k, n in
                (("1", "가나정160밀리그램"), ("2", "가나정500밀리그램"), ("3", "다라정"))]

    def setUp(self):
        by_full, by_base = {}, {}
        for p in self.PRODUCTS:
            by_full.setdefault(prescription.full_key(p["name"]), []).append(p)
            by_base.setdefault(prescription.base_key(p["name"]), []).append(p)
        index = {"by_key": {p["key"]: p for p in self.PRODUCTS}, "by_full": by_full, "by_base": by_base}
        patch = mock.patch.object(prescription, "_index", lambda: index)
        patch.start()
        self.addCleanup(patch.stop)

    def test_strength_decides_the_item(self):
        self.assertEqual(prescription.resolve("가나정500mg")["item_seq"], "2")
        self.assertEqual(prescription.resolve("다라정")["item_seq"], "3")

    def test_unclear_strength_is_not_decided(self):
        for query in ("가나정", "가나정650mg", "다라정999mg"):
            r = prescription.resolve(query)
            self.assertIsNone(r["item_seq"], query)
            self.assertTrue(r["candidate_items"], query)


class InfoTest(unittest.TestCase):
    PRODUCT = {"key": "1", "name": "가나정", "company": "c", "ingredients": ["acetaminophen"], "unmapped": ["Foo"]}
    DOC = {"EE_DOC_DATA": EE, "NB_DOC_DATA": NB, "CHANGE_DATE": "20260101"}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.doc = self.DOC
        for target, name, value in (
                (info, "CACHE", Path(tmp.name)), (permit, "get", lambda seq: self.doc),
                (prescription, "product", lambda seq: self.PRODUCT if seq == "1" else None),
                (answer, "api_key", lambda: "x"), (answer, "model", lambda: "m")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_translation_keeps_structure_and_is_cached(self):
        with mock.patch.object(translate, "translate", side_effect=lambda x: ([f"訳{n}" for n in range(len(x))], "ok")) as t:
            first, second = info.info("1"), info.info("1")
        self.assertEqual(t.call_count, 1)
        self.assertEqual(first, second)
        self.assertEqual((first["status"], first["translation"], first["unrecognized_ingredients"]), ("ok", "ok", ["Foo"]))
        self.assertEqual([len(c["items"]) for c in first["cautions"]], [1, 2, 1])
        self.assertEqual(first["efficacy"], ["訳0"])
        self.assertEqual(len(first["notes"]), len(first["notes_ja"]))

    def test_failed_translation_keeps_korean_source(self):
        with mock.patch.object(translate, "translate", return_value=(None, "failed")):
            r = info.info("1")
        self.assertEqual((r["translation"], r["cautions"], r["efficacy"]), ("failed", None, None))
        self.assertEqual(r["source"]["cautions"][1]["items"], ["1) 위궤양 환자", "2) 15세 미만"])

    def test_no_document_still_returns_ingredients(self):
        self.doc = None
        r = info.info("1")
        self.assertEqual(r["status"], "no_document")
        self.assertEqual(r["ingredients"][0]["code"], "acetaminophen")

    def test_missing_cautions_is_said_out_loud(self):
        self.doc = {"EE_DOC_DATA": EE, "NB_DOC_DATA": ""}
        with mock.patch.object(translate, "translate", return_value=(["頭痛"], "ok")):
            r = info.info("1")
        self.assertTrue(any("없다는 뜻이 아닙니다" in n for n in r["notes"]))

    def test_unknown_inputs(self):
        for kw in ({}, {"item_seq": "9"}, {"name": "  "}):
            self.assertEqual(info.info(**kw)["status"], "not_found", kw)


class PermitTest(unittest.TestCase):
    def test_rejects_non_numeric_item(self):
        with mock.patch("urllib.request.urlopen") as net:
            self.assertIsNone(permit.get("../.env"))
            net.assert_not_called()

    def test_stale_copy_survives_api_failure(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(permit, "CACHE", Path(tmp)), \
                mock.patch.object(permit, "TTL", -1), mock.patch("app.env.get", return_value="x"), \
                mock.patch.object(permit, "fetch", side_effect=OSError):
            permit.save(Path(tmp) / "1.json", {"ITEM_SEQ": "1"})
            self.assertEqual(permit.get("1"), {"ITEM_SEQ": "1"})
            self.assertIsNone(permit.get("2"))


if __name__ == "__main__":
    unittest.main()
