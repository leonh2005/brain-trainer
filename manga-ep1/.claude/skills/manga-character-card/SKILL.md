---
name: manga-character-card
description: 從真人照片產出動漫角色定妝卡與角色參考圖。當任務要出角色卡、定妝圖、角色參考圖、把真人照片轉成動漫角色、鎖臉重繪，或修綠臉／年齡感／仰角構圖時使用。關鍵詞：角色卡、定妝、character card、IP-Adapter、InstantID、鎖臉、橙路、鮎川圓。
---

# 角色卡生成（橙路 AI 漫劇）

## 1. 用途

把一張真人參考照片轉成 1980s 復古動漫風格的角色定妝卡，放進 `chars/<角色>/`，作為後續分鏡生圖的一致性基準。

兩條路線，先選路線再動手：

| | 路線 A：diffusers + IP-Adapter | 路線 B：InstantID |
|---|---|---|
| 做什麼 | 參考圖的「畫風＋臉」一起轉譯 | 只鎖五官，構圖／鏡位／年齡由 prompt 控制 |
| 驗證狀態 | **已驗證**（`chars/hong-chengyi/stage*.png`） | **未驗證**（見 §5 第 6 點） |
| 何時用 | 預設首選 | A 出現仰角大頭、年齡被拉高等缺陷時 |

## 2. 前置條件

### 環境
- Python：`~/.venvs/studio/bin/python`（3.13.12）
- 已裝：torch 2.11.0（MPS）、diffusers 0.43.0、transformers 5.25.0、peft
- 16GB 統一記憶體：生圖期間不要同時跑 Draw Things 或其他生成任務

### 模型（2026-12-02 實查存在）

| 角色 | 路徑 | 大小 |
|---|---|---|
| 主模型（diffusers 腳本實際載入） | `/Volumes/1TOWC/ComfyUI/models/checkpoints/illustrious-xl-v1.0.safetensors` | 6.9GB |
| LoRA（Madoka／鮎川圓），weight **0.7** | `/Volumes/1TOWC/ComfyUI/models/loras/madoka_xl.safetensors` | 228MB |
| IP-Adapter（路線 A） | `/Volumes/1TOWC/ComfyUI/models/ipadapter/ip-adapter_sdxl_vit-h.safetensors` | 698MB |
| CLIP Vision **ViT-H（必須）** | `/Volumes/1TOWC/ComfyUI/models/clip_vision/clip_vision_vit_h.safetensors` | 2.53GB |

Draw Things 路線（`out/chars/*_dt.png` 用）的同組模型：
- `~/Library/Containers/com.liuliu.draw-things/Data/Documents/Models/candied_anime_illustriousxl_f16.ckpt`（5.1GB）
- `.../Models/lora_2855081.safetensors`（228MB，weight 0.7）

> **命名對照**：`storyboard.json` 的 `lora.model` 寫 `lora_2855081.safetensors`、`base_model` 寫 `candied_anime_illustriousxl_f16.ckpt`，那是 Draw Things 的命名。`/tmp` 的 diffusers 腳本實際載入的是 ComfyUI 那份 `illustrious-xl-v1.0` + `madoka_xl`；兩顆 LoRA 的 md5 相同（`8e126d06203a8656b73d305f6086d885`），是同一個檔。`scripts/gen_stills.py` 遇到 storyboard 指到不存在的檔會自動 fallback 並印警告。

### `/tmp/ipa_sdxl` 結構（路線 A 載入 IP-Adapter 用；/tmp 會被清空，重開機後要重建）

```bash
mkdir -p /tmp/ipa_sdxl/image_encoder
ln -sf /Volumes/1TOWC/ComfyUI/models/ipadapter/ip-adapter_sdxl_vit-h.safetensors /tmp/ipa_sdxl/
ln -sf /Volumes/1TOWC/ComfyUI/models/clip_vision/clip_vision_vit_h.safetensors /tmp/ipa_sdxl/image_encoder/model.safetensors
cp ~/CCProject/manga-ep1/.claude/skills/manga-character-card/assets/image_encoder_config.json \
   /tmp/ipa_sdxl/image_encoder/config.json
```

`config.json` 必須是 ViT-H 的 CLIPVisionConfig（hidden_size 1280、32 層、projection_dim 1024、image_size 224、patch_size 14）。skill 的 `assets/` 已留一份，別再從網路找。

### InstantID 模型（路線 B）

```
/tmp/instantid/
├── ip-adapter.bin                 1.69GB  身份 adapter
├── ControlNetModel/               2.4GB   config.json + diffusion_pytorch_model.safetensors
└── models/antelopev2/             5 個 onnx：1k3d68、2d106det、genderage、glintr100、scrfd_10g_bnkps
```

- `/tmp/instantid/antelopev2/`（上層那個）是**空目錄**，解壓殘留；insightface 實際吃的是 `/tmp/instantid/models/antelopev2/`（`FaceAnalysis(root="/tmp/instantid", name="antelopev2")` 會拼出 `models/antelopev2`）。
- 依賴：`pip install insightface onnxruntime opencv-python`。**2026-12-02 實查：`~/.venvs/studio` 內沒有這三個套件**，跑之前必須先補。本次 session 記錄 Python 3.14 有預編譯 wheel（未在此環境重裝驗證）。

## 3. 執行步驟

以下指令都可在 `~/CCProject/manga-ep1` 直接複製執行。範例用 `chars/hong-chengyi/ref_face.jpg`。

### 路線 A：第一段（IP-Adapter 出圖）

```bash
~/.venvs/studio/bin/python \
  ~/CCProject/manga-ep1/.claude/skills/manga-character-card/scripts/run_ipa_diffusers.py \
  /tmp/ipa_sdxl \
  ip-adapter_sdxl_vit-h.safetensors \
  ~/CCProject/manga-ep1/chars/hong-chengyi/ref_face.jpg \
  ~/CCProject/manga-ep1/chars/hong-chengyi/stage1_ipa050.png \
  0.5
```

參數順序：`ipa_dir ipa檔名 參考圖 輸出 scale`。

> ⚠ 第 5 個參數**一定要明給 0.5**。腳本預設值是 0.8，那是綠臉到溶解的區間。

### 路線 A：第二段（img2img 拉畫風）

```bash
~/.venvs/studio/bin/python \
  ~/CCProject/manga-ep1/.claude/skills/manga-character-card/scripts/stage2_img2img.py \
  /tmp/ipa_sdxl \
  ~/CCProject/manga-ep1/chars/hong-chengyi/stage1_ipa050.png \
  ~/CCProject/manga-ep1/chars/hong-chengyi/ref_face.jpg \
  ~/CCProject/manga-ep1/chars/hong-chengyi/stage2_s060.png \
  0.6 0.5
```

參數順序：`ipa_dir 第一段圖 參考圖 輸出 strength ipa_scale`。實測掃過 0.55 / 0.65 / 0.75 三檔，0.75 開始偏色；正式用 0.55–0.65。

> 此檔是依實測參數重建的（原始兩段式腳本沒留存），尚未實跑驗證；第一次用先確認輸出檔案大小正常。

### 路線 B：InstantID（未驗證）

```bash
~/.venvs/studio/bin/python \
  ~/CCProject/manga-ep1/.claude/skills/manga-character-card/scripts/run_instantid.py \
  ~/CCProject/manga-ep1/chars/hong-chengyi/ref_face.jpg \
  /tmp/instantid_out.png 832 1216 0.8 0.8
```

參數順序：`參考圖 輸出 寬 高 ipa_scale cn_scale`。

## 4. 參數速查表

| 參數 | 實測值 | 紅線／說明 |
|---|---|---|
| IP-Adapter scale（路線 A） | **0.5** | **不可超過 0.5**。超過 0.6 開始出現綠臉，0.85 臉部溶解。腳本預設 0.8，一定要覆寫 |
| CLIP Vision | ViT-H（2.4GB） | 不可配 `sdxl_models/image_encoder` 的 ViT-bigG（3.5GB），維度不符會報錯 |
| stage2 strength | 0.55–0.65 | 超過 0.7 開始偏色 |
| stage2 IP-Adapter scale | 0.5 | 與第一段同值鎖臉 |
| LoRA weight | 0.7 | 兩條路線共用 |
| 路線 A steps / cfg | 28 / 6.0 | 腳本寫死 |
| 路線 B steps / cfg | 30 / 5.0 | 腳本寫死，整條未驗證 |
| 路線 B ipa_scale / cn_scale | 0.8 / 0.8 | 腳本預設，未驗證。**不要套用路線 A 的 0.5 直覺**，兩者是不同 adapter |
| `face_emb` 形狀 | 3D，`[2, 1, N]` | 必須 `unsqueeze(0).unsqueeze(0).repeat(2,1,1)`（CFG 正負各一），2D 會報錯 |
| dtype / device | `float16` / `mps` | `face_emb` 也要 `.to(dtype=torch.float16, device="mps")` |
| 建議解析度 | 832×1216（直式角色卡） | **未驗證**：既有成功產出是 768×1024；路線 A 腳本把 768×1024 寫死，要 832×1216 得先改 width/height |
| 種子 | 20261202（A）／20261207（B） | 固定種子方便比較 |

## 5. 已知的坑（實測）

1. **scale 綠臉是漸進的**：0.5 正常 → 超過 0.6 開始泛綠 → 0.85 五官溶解。不要「先試 0.8 再降」。
2. **encoder 配錯報維度錯**：`ip-adapter_sdxl_vit-h.safetensors` 只能配 ViT-H CLIP Vision。`sdxl_models/image_encoder/`（bigG，約 3.5GB）是給 bigG 版 adapter 的。用錯會在 `load_ip_adapter` 或第一次 forward 時炸維度。
3. **不可呼叫 `enable_attention_slicing()`**：會撞 `SlicedAttnProcessor` 缺參數的錯誤。另外 MPS 上對 VAE 升 float32、或開 attention/vae slicing，會輸出全黑圖（PNG 只有 ~1.7KB）。
4. **兩段式第二段超過 0.7 偏色**：0.75 的樣張已經肉眼可見色偏，別再往上加。
5. **IP-Adapter 會複製構圖、姿態、年齡**：仰角自拍會生出仰角大頭；參考圖幾歲、產出就幾歲，不能靠 prompt 調。這是路線 A 的本質，不是參數沒調好——要改構圖就換路線 B。
6. **路線 B 尚未驗證成功**：只差最後一個 dtype 錯誤（`face_emb` 的 shape/dtype）剛修好、還沒完整跑完。回報成功前不要把它寫進正式流程。
7. **`face_emb` 一定要 repeat 2 份**：CFG 需要正負各一份，少 repeat 會在 pipeline 內報 batch 不一致。
8. **antelopev2 有兩個路徑**：上層空目錄 `/tmp/instantid/antelopev2/` 是解壓殘留，模型在 `models/antelopev2/`；放錯位置 insightface 會說找不到模型。
9. **依賴不在 studio venv**：`insightface`、`onnxruntime`、`cv2` 目前都沒裝（實查 ModuleNotFoundError）。
10. **參考圖要先確認偵測得到臉**：`run_instantid.py` 偵測不到會直接 `sys.exit(1)`；多人照會取最大那張臉。
11. **`/tmp` 會被清空**：`ipa_sdxl`、`instantid` 兩包模型與 symlink 重開機後都要重建（本 skill 只留 config.json，模型本體在外接碟 / 下載來源）。
12. **輸出不能指到來源**：skill 版兩支腳本會拒絕 `OUT == REF/INIT`，避免把參考照片或第一段圖覆寫掉（原始 /tmp 版沒這個保護；指令裡的輸出檔名別手滑改成來源檔）。
13. **手機直拍的 EXIF 方向不會自動轉正**：`Image.open(...).convert("RGB")` 不理 orientation，轉 90 度的照片會原樣餵給 CLIP。現有 `ref_face.jpg` 沒有 EXIF；換圖前先轉正（或在腳本加 `ImageOps.exif_transpose`）。
14. **首次跑需要網路或 HF 快取**：`from_single_file` 的 SDXL config 是從 Hub 抓 `stabilityai/stable-diffusion-xl-base-1.0`（單檔 checkpoint 沒有完整 config），不是完全離線。

## 6. 驗證方式

1. **檔案大小**：正常 PNG 數百 KB；若只剩幾 KB（MPS 黑圖約 1.7KB），直接重跑（檢查有沒有偷開 slicing）。
2. **尺寸**：`sips -g pixelWidth -g pixelHeight <檔>`，應為 768×1024（或你指定的值）。
3. **目視 checklist**：
   - 臉部無綠斑、無溶解，五官完整
   - 髮型／眼鏡／服裝符合 prompt（短黑髮、細黑框眼鏡、白襯衫）
   - 白底、無背景、無 scenery
   - 年齡感與角色設定相符（15 歲高中生）
   - 畫風是 cel shading、flat colors、clean lineart
4. **跟參考圖對照**：開 `ref_face.jpg` 與產出並排，確認是同一個人「動漫化」，不是換臉失敗。
5. **兩段式要比對**：第一段（stage1）與第二段（stage2）並排，確認拉畫風後沒有偏色、臉沒跑掉。
6. **基準樣張**：`chars/hong-chengyi/stage1_ipa050.png`、`stage2_s055.png`、`stage2_s065.png`、`stage2_s075.png`（768×1024）。新產出應該落在這組的風格與品質區間。
