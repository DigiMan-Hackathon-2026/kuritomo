import base64
import io
import json
import unittest
from unittest import mock

from app import photo
from app.rag import answer

JPEG = base64.b64encode(b"\xff\xd8\xff\xe0test").decode()


def reply(drugs):
    body = {"candidates": [{"content": {"parts": [{"text": json.dumps({"drugs": drugs})}]}}]}
    return io.BytesIO(json.dumps(body).encode())


class DecodeTest(unittest.TestCase):
    def test_type_comes_from_the_file(self):
        self.assertEqual(photo.decode(JPEG)[1], "image/jpeg")
        self.assertEqual(photo.decode("data:image/gif;base64," + JPEG)[1], "image/jpeg")
        png = base64.b64encode(b"\x89PNG\r\n\x1a\nxx").decode()
        self.assertEqual(photo.decode(png)[1], "image/png")

    def test_rejects_other_input(self):
        for bad in ("not base64!", base64.b64encode(b"GIF89a").decode(),
                    base64.b64encode(b"\xff\xd8\xff" + b"0" * photo.MAX_BYTES).decode()):
            with self.assertRaises(photo.BadImage):
                photo.decode(bad)


class AnalyzeTest(unittest.TestCase):
    def run_with(self, drugs=None, error=None, key="x"):
        with mock.patch.object(answer, "api_key", return_value=key), mock.patch.object(answer, "model", return_value="m"), \
                mock.patch("urllib.request.urlopen", side_effect=error or (lambda *a, **k: reply(drugs))) as net:
            return photo.analyze(JPEG), net

    def test_read_names_are_checked_against_the_list(self):
        r, net = self.run_with([{"name": "레바미피드정", "strength": None}, {"name": "없는약이름정"},
                                {"name": "레바미피드정", "strength": None}, {"name": "  "}])
        self.assertEqual(r["status"], "ok")
        self.assertEqual([d["name"] for d in r["read"]], ["레바미피드정", "없는약이름정"])
        self.assertEqual([d["status"] for d in r["drugs"]], ["found", "not_found"])
        self.assertEqual(len(r["notes"]), len(r["notes_ja"]))
        self.assertIn("写真から読み取った", r["notes_ja"][0])
        sent = json.loads(net.call_args.args[0].data)
        self.assertEqual(sent["contents"][0]["parts"][0]["inlineData"]["mimeType"], "image/jpeg")

    def test_separate_strength_is_joined_only_without_numbers(self):
        self.assertEqual(photo.query({"name": "가나정", "strength": "500mg"}), "가나정 500mg")
        self.assertEqual(photo.query({"name": "가나정500", "strength": "500mg"}), "가나정500")
        self.assertEqual(photo.query({"name": "가나정", "strength": None}), "가나정")

    def test_nothing_read_and_failures(self):
        self.assertEqual(self.run_with([])[0]["status"], "no_drugs")
        self.assertEqual(self.run_with(error=OSError)[0]["status"], "read_failed")
        r, net = self.run_with([], key=None)
        self.assertEqual(r["status"], "read_failed")
        net.assert_not_called()


if __name__ == "__main__":
    unittest.main()
