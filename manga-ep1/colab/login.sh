#!/bin/bash
# Colab 登入 profile 初始化：用系統 Firefox 開一個獨立 profile，讓 Steven 手動登入 Google。
# 這個 profile 之後會被 Playwright persistent context 沿用（自動開 Colab notebook）。
set -e
PROFILE="$HOME/.local/share/colab-profile"

mkdir -p "$PROFILE"
echo "== Colab 登入 profile =="
echo "profile: $PROFILE"
echo
echo "接下來會開啟 Firefox 視窗："
echo "  1. 在該視窗登入 Google 帳號（就是你要跑 Colab 的那個）"
echo "  2. 登入後開 https://colab.research.google.com 確認看得到自己的 notebook"
echo "  3. 完成後關閉視窗"
echo
echo "注意：這個視窗是獨立 profile，不會影響你平常用的 Firefox。"
echo

# 注意：平常 Firefox 已開著時 `open -a Firefox --args` 不會吃參數（只會聚焦舊視窗），
# 所以直接叫 binary 帶 -no-remote 開獨立實例。
/Applications/Firefox.app/Contents/MacOS/firefox -profile "$PROFILE" -no-remote "https://colab.research.google.com" >/dev/null 2>&1 &

echo "Firefox 已開啟。登入完成並關閉視窗後，執行："
echo "  ~/.venvs/studio/bin/python ~/CCProject/manga-ep1/colab/check_login.py"
