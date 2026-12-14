"""実際の Microsoft IME で読みを取る。日本語 IME が入っていない環境ではスキップする。"""

import unittest

from yomipop import kana
from yomipop.app import MAX_READING_CHARS, describe
from yomipop.ime import ImeReader


class ImeReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ime = ImeReader()
        if not cls.ime.available:
            raise unittest.SkipTest(f"日本語 IME がありません: {cls.ime.error}")

    @classmethod
    def tearDownClass(cls):
        cls.ime.close()

    def test_reads(self):
        cases = [
            ("今日は良い天気ですね", "キョウハヨイテンキデスネ"),
            ("紅葉狩り", "モミジガリ"),
            ("iPhone 15を3台買った", "iPhone 15ヲ3ダイカッタ"),
            ("コーヒーを飲む", "コーヒーヲノム"),
            ("ひらがなだけ", "ヒラガナダケ"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(expected, self.ime.read(text))

    def test_long_text_is_read_sentence_by_sentence(self):
        # 1 回で IME に渡すと何も返らない長さ（125 字）
        text = ("吾輩は猫である。名前はまだ無い。どこで生れたかとんと見当がつかぬ。何でも薄暗いじめじめした所で"
                "ニャーニャー泣いていた事だけは記憶している。吾輩はここで始めて人間というものを見た。"
                "しかもあとで聞くとそれは書生という人間中で一番獰悪な種族であったそうだ。")
        reading = self.ime.read(text)
        self.assertTrue(reading.startswith("ワガハイハネコデアル。ナマエハマダナイ。"), reading)
        self.assertFalse(kana.has_kanji(reading), reading)


class _FakeIme:
    def __init__(self, available=True, reading="ヨミ"):
        self.available = available
        self._reading = reading
        self.asked = None

    def read(self, text):
        self.asked = text
        return self._reading


class DescribeTests(unittest.TestCase):
    """選んだ文から、読みと注記を決める部分（IME は偽物）。"""

    def test_reading(self):
        self.assertEqual(("ヨミ", None), describe("読み", _FakeIme()))

    def test_no_japanese(self):
        self.assertEqual((None, "日本語が含まれていません"), describe("Hello", _FakeIme()))

    def test_ime_missing(self):
        reading, note = describe("読み", _FakeIme(available=False))
        self.assertIsNone(reading)
        self.assertIn("IME", note)

    def test_ime_failed(self):
        self.assertEqual((None, "読みを取得できませんでした"), describe("読み", _FakeIme(reading=None)))

    def test_long_text_is_cut(self):
        ime = _FakeIme()
        reading, _ = describe("字" * (MAX_READING_CHARS + 5), ime)
        self.assertEqual("ヨミ…", reading)
        self.assertEqual(MAX_READING_CHARS, len(ime.asked))


if __name__ == "__main__":
    unittest.main()
