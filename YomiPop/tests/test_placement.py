import unittest

from yomipop import placement

# 作業領域 1920x1040（下にタスクバー）
L, T, R, B = 0, 0, 1920, 1040


class PlacementTests(unittest.TestCase):
    def test_below_right_of_cursor_when_it_fits(self):
        fx, fy = placement.decide(500, 300, 400, 200, R, B, 2)
        self.assertEqual((False, False), (fx, fy))
        self.assertEqual((502, 302), placement.compute(500, 300, 400, 200, L, T, R, B, 2, fx, fy))

    def test_flips_left_and_up_near_bottom_right_corner(self):
        fx, fy = placement.decide(1800, 1000, 400, 200, R, B, 2)
        self.assertEqual((True, True), (fx, fy))
        self.assertEqual((1398, 798), placement.compute(1800, 1000, 400, 200, L, T, R, B, 2, fx, fy))

    def test_growing_popup_keeps_direction_but_stays_on_screen(self):
        # 下向きに開いたあと、訳が出て背が伸びた：向きは変えず、はみ出す分だけ上にずらす
        self.assertEqual((502, 540), placement.compute(500, 600, 400, 500, L, T, R, B, 2, False, False))
        # 上向きに開いたあと背が伸びた：下端はマウスの上のまま、上に伸びる
        self.assertEqual((502, 498), placement.compute(500, 900, 400, 400, L, T, R, B, 2, False, True))


if __name__ == "__main__":
    unittest.main()
