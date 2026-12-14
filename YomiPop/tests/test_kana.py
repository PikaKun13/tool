import unittest

from yomipop import kana


class KanaTests(unittest.TestCase):
    def test_to_katakana_converts_hiragana_only(self):
        self.assertEqual("キョウハ良イテンキ。ABC", kana.to_katakana("きょうは良いてんき。ABC"))
        self.assertEqual("ヴヵヶヽヾ", kana.to_katakana("ゔゕゖゝゞ"))
        self.assertEqual("コーヒー", kana.to_katakana("こーひー"))

    def test_restore_width_undoes_ime_full_width_for_half_width_original(self):
        # IME は英数字と空白を全角にして返す
        self.assertEqual("iPhone 15をさんだいかった", kana.restore_width("ｉＰｈｏｎｅ　１５をさんだいかった", "iPhone 15を3台買った"))
        self.assertEqual("わたしはがくせいです。Hello!", kana.restore_width("わたしはがくせいです。Ｈｅｌｌｏ！", "私は学生です。Hello!"))

    def test_restore_width_keeps_characters_that_were_full_width_in_original(self):
        self.assertEqual("ほんとう？OK", kana.restore_width("ほんとう？ＯＫ", "本当？OK"))
        self.assertEqual("いち　に", kana.restore_width("いち　に", "一　二"))

    def test_has_japanese(self):
        self.assertTrue(kana.has_japanese("日本"))
        self.assertTrue(kana.has_japanese("カタカナ"))
        self.assertTrue(kana.has_japanese("ﾊﾝｶｸ"))
        self.assertFalse(kana.has_japanese("Hello, world! 123"))
        self.assertTrue(kana.has_kanji("𠮷"))           # 第 2 面の漢字
        self.assertFalse(kana.has_kanji("ひらがなとカタカナ"))

    def test_truncate(self):
        self.assertEqual(("ab", True), kana.truncate("abc", 2))
        self.assertEqual(("abc", False), kana.truncate("abc", 3))
        self.assertEqual(("ab𠮷", False), kana.truncate("ab𠮷", 3))      # 𠮷 は 1 文字

    def test_split_by_sentence_with_closing_brackets(self):
        self.assertEqual(["「行こう。」", "と彼は言った。", "本当？！", "うん"],
                         kana.split("「行こう。」と彼は言った。本当？！うん"))

    def test_split_keeps_newlines_as_own_pieces(self):
        self.assertEqual(["一行目", "\r\n", "二行目", "\n\n", "三"], kana.split("一行目\r\n二行目\n\n三"))

    def test_split_long_sentence_prefers_commas_and_never_exceeds_limit(self):
        text = "吾輩は猫である、" * 30 + "名" * 79 + "𠮷𠮷𠮷" + "名" * 100
        pieces = kana.split(text, 80)
        self.assertEqual(text, "".join(pieces))
        for piece in pieces:
            self.assertTrue(1 <= len(piece) <= 80, piece)
        self.assertTrue(pieces[0].endswith("、"))

    def test_split_empty_and_short(self):
        self.assertEqual([], kana.split(""))
        self.assertEqual(["上手"], kana.split("上手"))


if __name__ == "__main__":
    unittest.main()
