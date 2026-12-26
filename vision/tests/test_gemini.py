"""Gemini transport against a local stand-in server. No external request."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading
import unittest
from unittest.mock import patch

from pthoven_vision import gemini

MOVES = dict(keep=60, slower=50)


def reply(answer, finish="STOP"):
    text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
    return dict(
        candidates=[dict(finishReason=finish, content=dict(parts=[dict(text=text)]))],
        usageMetadata=dict(totalTokenCount=321),
    )


class GeminiTests(unittest.TestCase):
    def setUp(self):
        test = self
        self.status, self.answer, self.seen = 200, None, None

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.seen = self.path, self.headers["x-goog-api-key"], body
                self.send_response(test.status)
                self.end_headers()
                self.wfile.write(json.dumps(test.answer).encode())

            def log_message(self, *_):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        url = patch.object(gemini, "URL", f"http://127.0.0.1:{server.server_port}/{{}}:generateContent")
        url.start()
        self.addCleanup(url.stop)
        self.coach = gemini.Gemini("test-key\n", "some-model")

    def fails(self, text):
        with self.assertRaisesRegex(gemini.GeminiError, text) as caught:
            self.coach({}, MOVES)
        self.assertNotIn("test-key", str(caught.exception))

    def test_request_and_answer(self):
        self.answer = reply(dict(tempo="slower", message=" 천천히 해보세요. "))
        self.assertEqual(self.coach(dict(bpm=60), MOVES), ("slower", "천천히 해보세요.", 321))
        path, key, body = self.seen
        self.assertEqual((path, key), ("/some-model:generateContent", "test-key"))
        self.assertEqual(json.loads(body["contents"][0]["parts"][0]["text"]), dict(bpm=60))
        schema = body["generationConfig"]["responseJsonSchema"]
        self.assertEqual(schema["properties"]["tempo"]["enum"], ["keep", "slower"])

    def test_bad_replies_are_refused(self):
        for answer, error in (
            (reply(dict(tempo="faster", message="빠르게 해보세요.")), "rules"),
            (reply(dict(tempo="keep", message="90% 맞았어요.")), "rules"),
            (reply(dict(tempo="keep", message=" ")), "rules"),
            (reply("not json"), "unexpected"),
            (reply(dict(tempo="keep", message="좋아요."), "MAX_TOKENS"), "MAX_TOKENS"),
            (dict(promptFeedback=dict(blockReason="SAFETY")), "unexpected"),
        ):
            with self.subTest(error=error, answer=answer):
                self.answer = answer
                self.fails(error)

    def test_http_error(self):
        self.status, self.answer = 429, dict(error=dict(message="quota"))
        self.fails("HTTP 429 .*quota")

    def test_no_connection(self):
        with patch.object(gemini, "URL", "http://127.0.0.1:1/{}"):
            self.fails("URLError")


if __name__ == "__main__":
    unittest.main()
