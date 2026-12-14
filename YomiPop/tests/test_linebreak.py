import unittest

from yomipop.linebreak import break_lines


def wrap(text: str, width: int, char_width: int = 10) -> list[str]:
    """どの文字も char_width の幅として折り返す（GDI の代わり）。"""
    extents = [(i + 1) * char_width for i in range(len(text))]
    return [text[s:e] for s, e in break_lines(text, extents, width)]


class LineBreakTests(unittest.TestCase):
    def test_fits_on_one_line(self):
        self.assertEqual(["今日は"], wrap("今日は", 30))

    def test_empty_paragraph_is_one_empty_line(self):
        self.assertEqual([""], wrap("", 30))

    def test_japanese_breaks_anywhere(self):
        self.assertEqual(["アイウ", "エオカ", "キ"], wrap("アイウエオカキ", 30))

    def test_closing_punctuation_does_not_start_a_line(self):
        # 「ウ」のあとで切ると次の行が「。」で始まるので、「ウ」ごと次の行へ送る
        self.assertEqual(["アイ", "ウ。エ"], wrap("アイウ。エ", 30))

    def test_long_vowel_and_small_kana_do_not_start_a_line(self):
        self.assertEqual(["アイ", "コー", "ヒー"], wrap("アイコーヒー", 30))
        self.assertEqual(["アイ", "カッタ"], wrap("アイカッタ", 30))

    def test_opening_bracket_does_not_end_a_line(self):
        self.assertEqual(["アイ", "「ウ」"], wrap("アイ「ウ」", 30))

    def test_gives_up_on_rules_rather_than_leaving_an_empty_line(self):
        # 全部が行頭禁則の文字：どこで切っても違反になるので、ふつうに切る
        self.assertEqual(["ーーー", "ーー"], wrap("ーーーーー", 30))

    def test_english_breaks_between_words(self):
        self.assertEqual(["the quick", "brown fox"], wrap("the quick brown fox", 100))

    def test_word_longer_than_line_is_split(self):
        self.assertEqual(["abcde", "fghij", "k"], wrap("abcdefghijk", 50))

    def test_mixed_japanese_and_english(self):
        self.assertEqual(["iPhoneヲ", "3ダイ"], wrap("iPhoneヲ3ダイ", 70))

    def test_spaces_at_break_are_dropped(self):
        self.assertEqual(["ab", "cd"], wrap("ab   cd", 30))

    def test_at_least_one_character_per_line(self):
        self.assertEqual(["ア", "イ"], wrap("アイ", 5))


if __name__ == "__main__":
    unittest.main()
