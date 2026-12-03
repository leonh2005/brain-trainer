# Wan 2.2 i2v 提示詞模板（橙路 EP1）

> 吸收自 XiaoLuo-AI-Drama-Skill 的「動作—反應切鏡」與「六維物理表演」。
> 適用引擎：本機 ComfyUI + Wan2.2-TI2V-5B-Q6_K.gguf（umt5 編碼器，英文提示詞）。

## 組裝公式（固定順序，不可換）

1. **資產錨點** — 角色 `[圖N]` 的 anchor 原文照抄，不簡寫
2. **場景錨點** — `@場景N` 的空間與光線
3. **進行中的動作** — 正在發生的物理行為，不用「已完成的靜態結果」
4. **重力及碰撞回饋** — 衣襬摆動、髮絲慣性、塵土、接觸變形
5. **微表情與生理應激** — 瞳孔變化、睫毛顫動、喉結滾動、鼻翼微翕、指節收緊、重心後撤
6. **光影變化** — 主光方向、閃爍、逆光輪廓
7. **相機運動** — 由 `motion` 欄位映射
8. **風格標籤** — `1980s retro anime style, cel shading, flat colors, clean lineart`（固定尾段）

## 動作—反應切鏡（單鏡套用）

- `action` 鏡：只寫「正在發生的動作」，收在動作中段，不寫結果
- `reaction` 鏡：畫面重心放在生理應激，動作僅為背景（如「靜止中瞳孔收縮」）
- 反應鏡不得遞迴（反應鏡裡的人不再觸發下一層反應）
- 判斷方式：本鏡 `visual` 若為「施壓動作」→ action；若為「承受方」→ reaction

## 六維自檢（每鏡提示詞寫完逐項打勾）

- [ ] 主體與構圖：誰、在哪、畫面占比
- [ ] 動作進行式：現在進行中，非完成式
- [ ] 重力回饋：布料/頭髮/物件有質量感
- [ ] 微表情：至少一個可見的生理訊號
- [ ] 光影：光源方向與本鏡是否一致
- [ ] 相機：與 `motion` 欄位一致

## motion → 相機描述對照

| motion | 英文相機句 |
|---|---|
| static | `static camera, subtle handheld breathing` |
| zoom_in_slow | `slow dolly in, 5% push toward subject` |
| zoom_out_slow | `slow dolly out, subject recedes` |
| track_back | `camera tracking backward as subject walks away` |
| pan_left / pan_right | `slow horizontal pan following subject` |
| medium_slowmo | `slow motion, 0.5x speed, suspended particles` |
| fade_in | `fade in from black` |

## 範例：SC-05（物件特寫，action）

```
[圖1] 1boy, short black hair, school uniform untucked shirt. @場景1 long stone staircase,
afternoon sunlight through tree leaves. A red straw hat [@道具1] frozen mid-air above the
stairs, a hand reaching toward it slowly. Hat brim trembling in a light breeze, dust motes
drifting through the sunbeam. Fingers spread wide, just short of contact. Warm afternoon
light flickering as leaves sway. Slow dolly in, 5% push toward subject.
1980s retro anime style, cel shading, flat colors, clean lineart.
```

## 範例：SC-08（reaction 鏡）

```
[圖2] Madoka_Ayukawa, 1girl, solo, black hair, straight hair, bangs, long hair, green eyes.
@場景1 stone stairs at sunset. Face close-up, holding still. Green eyes fixed downward,
pupils contracting slightly, lower lip pressed thin, one slow blink. Black bangs stirring
in the evening wind. Sunset rim light on the jawline, warm falloff. Static camera, subtle
handheld breathing. 1980s retro anime style, cel shading, flat colors, clean lineart.
```

## Negative（固定段，不改）

```
low quality, worst quality, blurry, static, text, watermark, subtitles,
extra fingers, bad hands, bad face, deformed, mutation, fused fingers,
messy background, photorealistic, realistic, 3d, live action, extra limbs,
multiple views, turnaround sheet, split screen
```

> 新增 `multiple views, turnaround sheet, split screen`：防止模型把角色設定圖拼版畫進單鏡。

## 使用方式

```bash
python3 prompts/build_wan_prompts.py        # 產生 prompts/shots/SC-xx.txt（72 份）
python3 run_wan_local.py --shot SC-05       # 用 out/picks/SC-05.png + 對應提示詞生成
```

關鍵鏡（SC-46 巴掌、SC-61 慢動作投籃、SC-69 路燈光暈）組完提示詞後需人工加一層生理/物理細節，其餘可用通用版。
