import re
import unittest

from app import messages as msg
from app import prescription
from app.similar_service import similar

HANGUL = re.compile("[가-힣]")


class JapaneseMessageTest(unittest.TestCase):
    def test_japanese_texts_have_no_hangul(self):
        pairs = [v for k, v in vars(msg).items() if k.isupper()]
        self.assertTrue(pairs)
        for ko, ja in pairs:
            self.assertRegex(ko, HANGUL)
            self.assertNotRegex(ja, HANGUL)

    def test_notes_are_paired(self):
        for r in (similar(name="ロキソニソS"), similar(name="イブクイック頭痛薬"),
                  prescription.analyze(text="레바미피드정 없는약이름정")):
            self.assertEqual(len(r["notes"]), len(r["notes_ja"]), r.get("status"))
            self.assertTrue(r["notes_ja"])


if __name__ == "__main__":
    unittest.main()
