import unittest

from yomipop import google_response


class FreeEndpointTests(unittest.TestCase):
    def test_parse_real_response(self):
        # 2026-12 に実際に返ってきた応答（後半のメタデータは一部省略）
        body = ('[[["今天天气很好，不是吗？\\n看来明天要下雨了。","今日は良い天気ですね。\\n明日は雨が降るそうです。",null,null,3,'
                'null,null,[[],[],[],[]],[[["8610ded6","ja_en_2023q1.md"],true]]]],null,"ja",null,null,null,1,[],'
                '[["ja"],null,[1],["ja"]]]')
        self.assertEqual("今天天气很好，不是吗？\n看来明天要下雨了。", google_response.parse(body))

    def test_parse_joins_segments(self):
        body = '[[["第一句。","一文目。",null,null,3],["第二句。","二文目。",null,null,3]],null,"ja"]'
        self.assertEqual("第一句。第二句。", google_response.parse(body))

    def test_parse_rejects_unexpected(self):
        for body in ["<html>error</html>", '{"error":1}', '[null,null,"ja"]', '[[],null,"ja"]']:
            with self.subTest(body=body), self.assertRaises(ValueError):
                google_response.parse(body)


class OfficialApiTests(unittest.TestCase):
    def test_parse_v2(self):
        body = '{"data": {"translations": [{"translatedText": "今天天气很好。", "detectedSourceLanguage": "ja"}]}}'
        self.assertEqual("今天天气很好。", google_response.parse_v2(body))

    def test_parse_v2_rejects_unexpected(self):
        for body in ["<html></html>", '{"data": {}}', '{"data": {"translations": []}}', "[]"]:
            with self.subTest(body=body), self.assertRaises(ValueError):
                google_response.parse_v2(body)

    def test_error_message_v2(self):
        body = '{"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "errors": []}}'
        self.assertEqual("API key not valid. Please pass a valid API key.", google_response.error_message_v2(body))
        self.assertIsNone(google_response.error_message_v2("<html>"))


if __name__ == "__main__":
    unittest.main()
