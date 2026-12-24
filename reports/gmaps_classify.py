#!/usr/bin/env python3
"""把 gmaps_saved.json 的地點分類成 食 / 衣 / 住 / 行 / 育 / 樂 / 其他。

分類依據（依序）：
1. 地點的 category 文字（Google 自己的分類，最準）
2. 清單名稱（你自己建的「食」「住」「衣」「樂」「育」清單）
3. 名稱關鍵詞
無法判斷的放「其他」並保留原始 category 供人工複核。

輸出：out/gmaps_saved_classified.md 與 out/gmaps_saved_classified.json
"""
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE / "out" / "gmaps_saved.json"
OUT_MD = HERE / "out" / "gmaps_saved_classified.md"
OUT_JSON = HERE / "out" / "gmaps_saved_classified.json"

CATS = ["食", "衣", "住", "行", "育", "樂", "其他"]

# category 文字裡的關鍵詞（Google 的類型標籤）
CAT_RULES = {
    "食": ["餐廳", "咖啡", "飲料", "小吃", "甜點", "烘焙", "麵", "飯", "燒肉", "火鍋",
           "早餐", "早午餐", "酒吧", "茶", "夜市", "壽司", "披薩", "漢堡", "拉麵", "便當",
           "食堂", "鵝肉", "燒餅", "港式", "冰", "豆花", "滷味", "米糕", "麵包", "酒",
           "餐", "食", "甜", "湯", "鍋", "烤", "果汁", "飲", "餅", "菜", "咖哩", "泡芙",
           "牛排", "牛扒", "美式", "義式", "意大利", "越南", "泰國", "印度", "日式", "韓式",
           "台式", "麵線", "水餃", "鍋貼", "粥", "羹", "粽", "油飯", "肉圓", "蚵仔",
           "燒烤", "串燒", "鐵板燒", "居酒屋", "bistro", "cafe", "restaurant", "buffet",
           "牛肉麵", "雞排", "炸雞", "壽喜", "定食", "丼", "吐司", "三明治", "鬆餅",
           "料理", "包點", "餃", "點心", "小吃店", "麵店", "飯店小吃"],
    "衣": ["服飾", "服裝", "鞋", "百貨", "購物中心", "商場", "批發", "市集", "眼鏡",
           "飾品", "珠寶", "內衣", "包包", "牛仔", "流行", "帽子", "服", "精品", "NET",
           "UNIQLO", "GU", "H&M", "ZARA", "adidas", "NIKE"],
    "住": ["飯店", "旅館", "民宿", "住宿", "汽車旅館", "旅店", "營地", "露營", "旅舍",
           "酒店", "hotel", "家具", "床墊", "名床", "租屋", "套房", "公寓", "雅房"],
    "行": ["車站", "捷運", "火車站", "高鐵", "機場", "停車", "加油站", "租車", "公車",
           "轉運", "客運", "碼頭", "充電", "機車行", "機車", "輪胎", "車行", "腳踏車"],
    "育": ["學校", "大學", "補習", "圖書", "書店", "書局", "學院", "教育", "研究所",
           "高中", "國小", "國中", "幼稚園", "教科", "畫室", "音樂教室"],
    "樂": ["公園", "景點", "遊樂", "電影院", "博物館", "美術館", "溫泉", "海灘", "沙灘",
           "步道", "廟", "寺", "觀光", "運動", "健身", "展覽", "藝文", "球場", "水族館",
           "動物園", "遊客中心", "山", "瀑布", "農場", "牧場", "風景", "夜景", "老街",
           "廣場", "影城", "樂園", "KTV", "泳池", "登山", "森林", "紀念館", "宮",
           "海水浴場", "商圈", "村", "Park", "Kannon", "砲台", "燈塔"],
}

# 清單名稱 → 類別（你自己分類過，優先度高）
LIST_HINTS = {"食": "食", "住": "住", "衣": "衣", "樂": "樂", "育": "育", "行": "行"}


def classify(name, category, lists):
    cat = (category or "")
    for c, words in CAT_RULES.items():
        if any(w in cat for w in words):
            return c, "category"
    for ln in lists:
        if ln in LIST_HINTS:
            return LIST_HINTS[ln], "list"
    for c, words in CAT_RULES.items():
        if any(w in name for w in words):
            return c, "name"
    return "其他", "unknown"


def main():
    data = json.loads(SRC.read_text(encoding="utf-8"))
    merged = {}
    for lst in data["lists"]:
        for p in lst["places"]:
            key = p["name"]
            rec = merged.setdefault(key, {"name": key, "category": p.get("category", ""),
                                          "rating": p.get("rating", ""),
                                          "price": p.get("price", ""),
                                          "status": p.get("status", ""),
                                          "lists": []})
            if lst["name"] not in rec["lists"]:
                rec["lists"].append(lst["name"])
            if not rec["category"] and p.get("category"):
                rec["category"] = p["category"]

    buckets = {c: [] for c in CATS}
    for rec in merged.values():
        c, why = classify(rec["name"], rec["category"], rec["lists"])
        rec["bucket"] = c
        rec["why"] = why
        buckets[c].append(rec)

    OUT_JSON.write_text(json.dumps({"fetched_at": data.get("fetched_at"),
                                    "buckets": buckets}, ensure_ascii=False, indent=1),
                        encoding="utf-8")

    lines = [f"# Google Maps 已儲存地點分類（{data.get('fetched_at','')}）", "",
             f"總計 **{len(merged)}** 個不重複地點（原始 {sum(len(l['places']) for l in data['lists'])} 筆，重複出現在多個清單的已合併）", "",
             "| 類別 | 數量 |", "|---|---|"]
    for c in CATS:
        lines.append(f"| {c} | {len(buckets[c])} |")

    for c in CATS:
        if not buckets[c]:
            continue
        lines += ["", f"## {c}（{len(buckets[c])}）", ""]
        for rec in sorted(buckets[c], key=lambda r: r["name"]):
            meta = " · ".join(x for x in [rec["category"], rec["rating"], rec["price"]] if x)
            lists = "、".join(rec["lists"][:3])
            lines.append(f"- **{rec['name']}**" + (f" — {meta}" if meta else "") + (f"  \n  ↳ 清單：{lists}" if lists else ""))

    unknown = [r for r in buckets["其他"] if r["why"] == "unknown"]
    if unknown:
        lines += ["", "---", "", f"### 待人工確認（{len(unknown)}）", ""]
        for rec in sorted(unknown, key=lambda r: r["name"]):
            lines.append(f"- {rec['name']}" + (f"（{rec['category']}）" if rec["category"] else ""))

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"完成：{len(merged)} 個地點")
    for c in CATS:
        print(f"  {c}: {len(buckets[c])}")
    print(f"→ {OUT_MD}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
