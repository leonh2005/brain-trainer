# Colab 自動化（重建中）

2026-12-02 的版本（profile + notebook）在同步時被刪，這裡是重建的骨架。

## 目前狀態

| 元件 | 狀態 |
|---|---|
| `wan_i2v_colab.ipynb` | ✅ GPU 檢查骨架（不含模型下載）|
| `login.sh` | ✅ 開獨立 Firefox profile 供手動登入 |
| `check_login.py` | ✅ 驗證 profile 能否被 Playwright 沿用 |
| `~/.local/share/colab-profile/` | ✅ 目錄已建，**待 Steven 手動登入** |
| 自動開 notebook + 送 prompt | ⬜ 等登入驗證通過再做 |

## Steven 要做的步驟（約 3 分鐘）

```bash
# 1. 開登入視窗（會彈出獨立 Firefox，不影響平常用的）
~/CCProject/manga-ep1/colab/login.sh

# 2. 在那個視窗登入 Google，開一次 colab.research.google.com 確認能進
#    完成後直接關閉視窗

# 3. 驗證
~/.venvs/studio/bin/python ~/CCProject/manga-ep1/colab/check_login.py
```

看到 `✓ 已登入` 就代表自動化基礎好了。

## 之後自動化會做的事（尚未實作）

1. Playwright 用這個 profile 開 Colab
2. 上傳 `wan_i2v_colab.ipynb` 到 Colab
3. 依序執行 cell、等待結果
4. 把輸出的影片抓回本機

## 為什麼要手動登入

Google 登入有 2FA、裝置驗證、可能的 CAPTCHA，自動填表會被擋且違反 Google 條款。
profile 登入一次後，Playwright 沿用 cookies 就能免登入操作。

## 已知風險

- Playwright 內建的 Firefox 是自己編譯的版本（juggler），偶爾讀不懂系統 Firefox 的 profile 格式。
  若 `check_login.py` 報「profile 不相容」，改用 `channel="firefox"` 或退回系統 Firefox 自動化（AppleScript）。
- Colab 免費層 GPU 不保證，搶不到就要換時段。
