import cm_mobile01

SAMPLE = (
    "[![Image 3: Xbox Series X 1TB 主機](https://x/img.jpg) Xbox Series X 1TB 台灣公司貨 0人詢問中 15,900元]"
    "(https://www.mobile01.com/marketcommodity.php?id=2331378)\n"
    "[![Image 4: XBOX Series S](https://x/img2.jpg) XBOX Series S 1TB 0人詢問中 9,000元]"
    "(https://www.mobile01.com/marketcommodity.php?id=2331000)\n"
    "[![Image 5: Xbox Series X 保護貼](https://x/img3.jpg) Xbox Series X 保護貼 0人詢問中 300元]"
    "(https://www.mobile01.com/marketcommodity.php?id=2331222)\n"
)


def test_parse_mobile01_keeps_console_and_drops_accessory():
    items = cm_mobile01.parse_mobile01(SAMPLE, 1796400000, "xsx")
    assert [i["uid"] for i in items] == ["mobile01|xsx|2331378"]
    assert items[0]["price"] == 15900


def test_parse_mobile01_respects_price_floor():
    items = cm_mobile01.parse_mobile01(SAMPLE, 1796400000, "ps5_pro")
    assert items == []
