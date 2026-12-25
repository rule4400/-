#!/bin/bash
cd "$(dirname "$0")" || exit 1
PY=$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3)
if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
  echo "Python 3.10以上が必要です。https://www.python.org/downloads/ から入れてください。"
  read -r -p "Enterキーで閉じます"; exit 1
fi
if [ ! -f .venv/ok ]; then
  echo "初回の準備をしています。数分かかります。"
  "$PY" -m venv .venv && .venv/bin/python -m pip install -q -r requirements.txt && touch .venv/ok || {
    echo "準備に失敗しました。インターネット接続を確認してください。"; read -r -p "Enterキーで閉じます"; exit 1; }
fi
.venv/bin/python app.py
