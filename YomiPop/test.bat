@echo off
rem 単体テスト（python.org の Python を py ランチャー経由で使う）
cd /d "%~dp0"
py -X utf8 -m unittest discover -s tests -v
