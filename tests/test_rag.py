import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app import permit, prescription
from app.rag import answer, docs, service

XML = """<DOC title="사용상의주의사항" type="NB"><SECTION title="">
<ARTICLE title="1. 복용하지 말 것"><PARAGRAPH><![CDATA[1) 위궤양 환자]]></PARAGRAPH>
<PARAGRAPH tagName="table"><![CDATA[<tbody><tr><td>15세 미만</td></tr></tbody>]]></PARAGRAPH></ARTICLE>
<ARTICLE title="2. 직사광선을 피해 보관할 것" /></SECTION></DOC>"""


class ParseTest(unittest.TestCase):
    def test_articles_stay_separate(self):
        got = docs.parse(XML, "NB")
        self.assertEqual([c["title"] for c in got], ["1. 복용하지 말 것", "2. 직사광선을 피해 보관할 것"])
        self.assertEqual(got[0]["text"], "1) 위궤양 환자\n15세 미만")   # 표 태그 제거

    def test_long_text_is_split_without_loss(self):
        body = " ".join(f"문장{i}." for i in range(400))
        got = docs.parse(f'<DOC><SECTION><ARTICLE title="t"><PARAGRAPH>{body}</PARAGRAPH></ARTICLE></SECTION></DOC>', "NB")
        self.assertGreater(len(got), 1)
        self.assertTrue(all(len(c["text"]) <= docs.LIMIT for c in got))
        self.assertEqual(" ".join(c["text"] for c in got).split(), body.split())

    def test_short_sections_are_merged(self):
        xml = '<DOC><SECTION><ARTICLE title="1. 두통" /><ARTICLE title="2. 해열" /></SECTION></DOC>'
        self.assertEqual(docs.parse(xml, "EE"), [{"section": "효능효과", "title": "", "text": "1. 두통\n2. 해열"}])

    def test_empty(self):
        self.assertEqual(docs.parse("", "UD"), [])


class PromptTest(unittest.TestCase):
    def test_no_key_means_no_call(self):
        with mock.patch.object(answer, "api_key", return_value=None), mock.patch("urllib.request.urlopen") as net:
            self.assertEqual(answer.generate("약", "q", []), (None, "no_api_key"))
            net.assert_not_called()

    def test_failure_keeps_sources_usable(self):
        with mock.patch.object(answer, "api_key", return_value="x"), \
                mock.patch("urllib.request.urlopen", side_effect=OSError):
            self.assertEqual(answer.generate("약", "q", []), (None, "failed"))

    def test_sources_are_numbered_in_prompt(self):
        body = answer.request_body("약", "질문", [{"n": 1, "section": "용법용량", "title": "", "text": "1일 3회"}])
        self.assertIn("[1] 용법용량", body["contents"][0]["parts"][0]["text"])


class FakeEmbedder:
    """모델 없이 검색 흐름을 확인하는 글자 빈도 벡터."""
    name = "fake"

    def passages(self, texts):
        return [self.query(t) for t in texts]

    def query(self, text):
        import numpy as np
        v = np.zeros(64, dtype=np.float32)
        for ch in text:
            v[ord(ch) % 64] += 1
        return v / (np.linalg.norm(v) or 1)


DOCS = {s: {"name": n, "company": "c", "changed": "20260101", "url": "u",
            "chunks": [{"section": "용법용량", "title": "", "text": f"{n} 1일 3회"},
                       {"section": "사용상의주의사항", "title": "보관", "text": f"{n} 서늘한 곳"}]}
        for s, n in (("1", "가나정(성분)"), ("2", "다라정"))}


@unittest.skipUnless(importlib.util.find_spec("qdrant_client"), "qdrant-client 없음")
class ServiceTest(unittest.TestCase):
    def setUp(self):
        from app.rag import store
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        index = store.Index(DOCS, FakeEmbedder(), Path(tmp.name))
        self.addCleanup(index.close)
        for target, name, value in ((service, "index", lambda: index), (service, "docs", lambda: DOCS),
                                    (answer, "api_key", lambda: None)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_only_that_product_is_searched(self):
        r = service.ask("보관", item_seq="2")
        self.assertEqual((r["status"], r["answer"], r["answer_status"]), ("ok", None, "no_api_key"))
        self.assertTrue(r["sources"] and all("다라정" in s["text"] for s in r["sources"]))

    def test_name_without_parentheses(self):
        self.assertEqual(service.ask("보관", name="가나정")["product"]["item_seq"], "1")

    def test_product_without_prepared_document_is_added_on_demand(self):
        item = {"EE_DOC_DATA": '<DOC><SECTION><ARTICLE title="보관 두통" /></SECTION></DOC>'}
        with mock.patch.object(prescription, "product", return_value={"key": "7", "name": "마바정"}), \
                mock.patch.object(permit, "get", return_value=item):
            for _ in range(2):   # 두 번 물어도 조각이 중복되지 않는다
                r = service.ask("보관", item_seq="7")
                self.assertEqual([s["text"] for s in r["sources"]], ["보관 두통"])

    def test_unknown_product(self):
        for kw in ({"item_seq": "9"}, {"name": "가나"}, {}):
            self.assertEqual(service.ask("q", **kw)["status"], "no_document")


if __name__ == "__main__":
    unittest.main()
