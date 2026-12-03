# 橙路 EP1 整合工作流（2026-12-02 建立）

> 雙引擎（本機 M4 全跑）：**引擎 A＝Wan 2.2 i2v（AI 生成）**、**引擎 B＝Blender 程序化 3D（精確控制）**。
> 規劃層（劇本、角色、分鏡）沿用既有資產＋ shuohao-skills，不重做。
> 2026-12-02：Colab / Kaggle 已剔除（Colab HF 下載卡死＋notebook 存不住；Kaggle 排隊 4 小時未執行）。

## 主線（本機 M4 16GB，一支 4 秒鏡頭全流程約 3–5 分鐘）

| 步驟 | 工具 | 指令／skill | 輸出 |
|---|---|---|---|
| 1. 劇本 | `script.md`（既有）或 `novel-script` skill | — | `script.md` |
| 2. 分鏡 | `storyboard.json`（既有）或 `novel-storyboard` skill | — | `storyboard.json`（含 dur／motion／visual） |
| 3. 生圖 | diffusers SDXL+LoRA on MPS | skill `manga-stills` → `~/.venvs/studio/bin/python scripts/gen_stills.py` | `out/stills/{SC-xx}_{n}.png` |
| 4. 挑圖 | Claude 看圖 | skill `manga-qc` | `out/picks/{SC-xx}.png` |
| 5. 配音 | mlx-audio（Kokoro zh） | skill `manga-voice` → `~/.venvs/audio/bin/python scripts/gen_voice.py` | `out/voice/*.wav`＋`manifest.json` |
| 6. 真動態（**主幹**） | 本機 ComfyUI 8188 + **Wan 2.2 5B GGUF Q6**（MPS） | skill `manga-i2v`：`build_prompts.py --root <本目錄>` → `run_wan.py --root <本目錄> --shot SC-xx`（832×480×49 帧 ≈ 18 分鐘/支） | `out/i2v/clips/{SC-xx}.mp4` |
| 7. 組裝 | ffmpeg（**有 i2v 片用片、沒有退回靜圖運鏡**） | skill `manga-assemble` → `/usr/bin/python3 scripts/assemble.py` | `out/final/ep01_*.mp4` |

- 比例預設 1024×576（與既有場景卡一致）；要 4:3 復古電視比例：`gen_stills.py --size 1024x768`。
- 場景卡 `scenes/*.png`、角色參考 `chars/hong-chengyi/` 是 QC 與生圖的一致性基準。

## 引擎 B：Blender 程序化 3D（2026-12-02 建立）

精確可控的第二條產出引擎，與 Wan 2.2（AI 生成）互補：

- **適用**：硬表面（機械、道具、場景）、精確動作（轉頭、揮手、走路循環）、可參數化重複的鏡頭
- **不適用**：有機角色演技、需要 AI 質感的畫面（交給引擎 A）
- **範例**：`robot_anim.py`（約 200 行程序化建模＋keyframe 動畫；6 秒 144 帧、1280×720、Cycles Metal 48spp，渲染約 6 分鐘）
- **支援 skills**：`scenario-blender-expert`（入口協議）、`-animation`、`-lighting-rendering`、`-hard-surface`、`-hair`、`-previs-storyboard`
- **環境**：Blender 5.1.2（`/Applications/Blender.app`）＋ Python 3.11

## 提示詞層（2026-12-03 建立，跨專案通用）

- `storyboard.json` 的 `assets` registry：角色 `圖N`、場景 `@場景N`、道具 `@道具N`，跨鏡跨集複用同一編號；每鏡用 `scene`／`chars`／`props` 引用。
- i2v 提示詞六維（資產錨點 → 場景 → 進行式動作 → 重力回饋 → 生理應激 → 光影 → 相機 → 風格）與動作—反應切鏡規則，見 skill `manga-i2v` 的 `references/prompt-template.md`。
- 產物：`prompts/shots/SC-xx.txt`（自動組裝；動作／特效鏡需人工補細節）。

## 引擎 C（評估中，未採用）：h3-ncnn-vulkan

2026-12-03 實測 probe（`nihui/h3-ncnn-vulkan` 20261201，1573★）：

| 項目 | 結果 |
|---|---|
| macOS binary | ✅ universal（arm64 原生），MoltenVK 1.4.2 內嵌，M4 GPU 辨識成功 |
| bf16 storage | ⚠️ M4 不支援（`bf16-p/s=1/0`），模型是 BF16 → 執行時轉換，速度風險 |
| 模型體積 | 135GB（T2VA 128GB ＋ FL2VA 2.9GB 起）；外接碟剩 152GB，下載後剩約 17GB |
| 速度（桌機獨顯參考） | RX9060XT T2VA 51s/it、FL2VA 25.5s/it（rough-mode 3 快 24%）；M4 估 2-3 倍慢 |
| 獨有能力 | 立體聲同步生成、FL2VA 首尾幀控制、Ref2VA 多模態參考、LoRA |

**結論**：**M4 16GB 實測跑不動（2026-12-04）**。四次參數組合全部失敗：

| 嘗試 | 參數 | 結果 |
|---|---|---|
| 1 | 832×480, vram 9000 | Text encoder 需 8.4GB，binary 算的可用只有 7.15GB（free + inactive/2）|
| 2 | 640×384, vram 5000 | Text encoder 過，DiT core 記憶體不足 |
| 3 | + `H3_WEIGHT_TMPDIR` 外接碟 | Text encoder 載入成功，仍卡 DiT |
| 4 | vram 3500 / kv-cache 1024 | Text encoder 最低需求（945 MiB）分配不足 |

根因：統一記憶體下 binary 檢查 `ram_available >= plan.ram + plan.vram`，兩個 46GB/38GB 模型分階段載入仍需各 ~5GB，16GB Mac 扣掉系統常駐到不了。**要有 ≥24GB RAM 的機器才可行**。130GB 模型暫留外接碟。

## 備援／互補


- **Toonflow 試鏡台**：`~/CCProject/toonflow-manga-ep1`（畫布1，SC-01～05 節點，供應商 `comfyui` v2.0.2 接本機 VM ComfyUI 18188）。LTX 在 4 核 CPU 上只適合低解析度草稿，正式版不上這條。

## 環境

| 用途 | 位置 |
|---|---|
| 生圖 | `~/.venvs/studio`（torch 2.11 MPS、diffusers 0.43、peft 已裝） |
| 配音 | `~/.venvs/audio`（mlx-audio 0.6.9＋misaki[zh]） |
| i2v | `/Volumes/1TOWC/ComfyUI`（0.46.4 + ComfyUI-GGUF；`models/diffusion_models/Wan2.2-TI2V-5B-Q6_K.gguf` 4.2GB；encoder `umt5_xxl_fp8_e4m3fn_scaled`；VAE `wan2.2_vae`） |
| 3D 引擎 | Blender 5.1.2（`/Applications/Blender.app`）＋ Python 3.11；程序化腳本 `robot_anim.py` |
| 模型 | `/Volumes/1TOWC/ComfyUI/models/`：`illustrious-xl-v1.0.safetensors`、`madoka_xl.safetensors` |
| 驗證截圖 | `verify/YYYY-MM-DD_描述.png`（Claude 產生，不放桌面） |

## 已知坑（實測）

0. **交付定義**：「影片成品」＝真動態 i2v；`assemble` 的靜圖運鏡版只是毛片/預覽，交付時必須標明「毛片」。角色比對以使用者提供的原作截圖或本人照片為準。

1. **MPS 黑圖**：在 MPS 上對 VAE 升 float32 或開 attention/vae slicing → 輸出全黑（1.7KB PNG）。維持 fp16 原生即可。
2. **storyboard 指到的模型不在碟上**：`candied_anime_illustriousxl_f16.ckpt`、`lora_2855081.safetensors` 不存在；`gen_stills.py` 會自動回退到 illustrious/madoka 並印警告。
3. `assemble.py` 跑在系統 `/usr/bin/python3`（3.9）：已加 `from __future__ import annotations`。
4. 16GB 統一記憶體：生圖與其他生成任務（DT、其他 session）不要同時跑。
5. Kokoro 缺 `misaki[zh]` 時**靜默不出檔**（只有 --verbose 才看到錯誤）。
6. **Draw Things API 不會持久化**：每次重啟 App 後要手動到「設定→高級→HTTP API 伺服器」把 Server Online 打開（DT 的紅色＝關，與 iOS 相反），並確認 `nc -z 127.0.0.1 7859` 通過再批次。
