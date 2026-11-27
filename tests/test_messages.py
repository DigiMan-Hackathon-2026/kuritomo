import re
import unittest

from app import messages as msg
from app import prescription

HANGUL = re.compile("[가-힣]")


class JapaneseMessageTest(unittest.TestCase):
    def test_japanese_texts_have_no_hangul(self):
        pairs = [v for k, v in vars(msg).items() if k.isupper()]
        self.assertTrue(pairs)
        for ko, ja in pairs:
            self.assertRegex(ko, HANGUL)
            self.assertNotRegex(ja, HANGUL)

    def test_notes_are_paired(self):
        r = prescription.analyze(text="레바미피드정 없는약이름정")
        self.assertEqual(len(r["notes"]), len(r["notes_ja"]))
        self.assertTrue(r["notes_ja"])


if __name__ == "__main__":
    unittest.main()
