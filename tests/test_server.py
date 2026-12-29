import unittest

from server import create_app, extract_prompt


class MockClient:
    token = "test-token"
    userid = "12345"

    def chat_stream(self, query, history=None, session_id=""):
        yield "你好"
        yield "世界"


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app(client=MockClient(), api_key="secret")
        self.client = self.app.test_client()
        self.headers = {"Authorization": "Bearer secret"}

    def test_extract_prompt_merges_system_and_history(self):
        query, history, idx = extract_prompt([
            {"role": "system", "content": "你是助手"},
            {"role": "user", "content": "第一句"},
            {"role": "assistant", "content": "回复一"},
            {"role": "user", "content": "第二句"},
        ])
        self.assertEqual(query, "你是助手\n\n第二句")
        self.assertEqual([h["role"] for h in history], ["user", "assistant"])
        self.assertEqual(idx, 3)

    def test_auth_and_health(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/v1/models").status_code, 401)
        self.assertEqual(
            self.client.get("/v1/models", headers=self.headers).status_code, 200
        )

    def test_chat_non_stream_and_stream(self):
        resp = self.client.post(
            "/v1/chat/completions",
            json={"model": "kugou-ai", "messages": [{"role": "user", "content": "hi"}]},
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.get_json()["choices"][0]["message"]["content"], "你好世界")

        resp = self.client.post(
            "/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": "hi"}],
                "stream": True,
            },
            headers=self.headers,
        )
        self.assertEqual(resp.status_code, 200)
        body = resp.data.decode("utf-8")
        self.assertIn("data: [DONE]", body)
        self.assertIn("世界", body)


if __name__ == "__main__":
    unittest.main()
