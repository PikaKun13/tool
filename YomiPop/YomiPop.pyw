"""YomiPop：どのアプリでも、文字を選んで Ctrl + 右クリックすると読みをカタカナで表示する。

ダブルクリックで起動（.pyw なのでコンソールは開かない）。python.org の Python 3.10 以降が必要。
"""

import sys

from yomipop.app import main

sys.exit(main(sys.argv[1:]))
