# -*- coding: utf-8 -*-
"""台股 SNR＋金亨俊新高法＋完整海龜（＋VWAP 待分鐘資料）統一回測 —— 參數集中管理。

依《台股 SNR＋新高法＋VWAP 統一回測規格.md》與《Malaysian SNR 台股量化策略規格書（完善版）.md》。
資料來源優先序：永豐 Shioaji（gateway）→ FinMind → 本機既有 DB（legacy_market.db）。
目前日線回測使用本機 DB（legacy_market.db 由 Shioaji snapshot 每日更新）；分鐘資料尚未接。
"""
import os

DB_PATH = os.environ.get('SPEC_DB', '/Volumes/1TOWC/tw-stock-data/legacy_market.db')
TABLE = os.environ.get('SPEC_TABLE', 'daily')

CAPITAL = 2_000_000.0
RISK_PCT = 0.005
MAX_POSITIONS = 10
MIN_RR = 2.0
MAX_HOLD_BARS = 20

# 交易成本（規格 §8 可調參數）
FEE_RATE = 0.001425 * 0.6
FEE_MIN = 20
TAX_RATE = 0.003
SLIPPAGE_TICKS = 1

# 流動性/價格（規格 §4）
MIN_PRICE = 10.0
MIN_TURNOVER_20D = 1e8

# 共振
RESONANCE_WINDOW_DAYS = 3   # 日線版；測 1、3、5

# 金亨俊新高法
JH_NEWHIGH_DAYS = 250
JH_HIGH_LOOKBACK = 10
JH_PULLBACK_MAX_PCT = 10.0
JH_PULLBACK_LOOKBACK = 5
JH_STOP_ATR = 1.5
JH_TARGET_R = 2.0

# 完整海龜
TT_N_DAYS = 20
TT_SYS1_ENTRY = 20
TT_SYS2_ENTRY = 55
TT_SYS1_EXIT = 10
TT_SYS2_EXIT = 20
TT_STOP_N = 2.0
TT_ADD_STEP_N = 0.5
TT_MAX_UNITS = 4

# SNR-A 日線
SNR_PIVOT_N = 3
SNR_ATR_N = 14
SNR_ZONE_ATR = 0.15
SNR_BREAK_ATR = 0.4
SNR_MAX_AGE = 120
SNR_SCORE_SCALED_MIN = 85  # 以可用日線構面滿分 80 分折算為 100 分制
SNR_STOP_EXTRA_ATR = 0.2

# 優先排序（額度不足時；規格 §9 固定規則，不得事後挑選）
TECH_MA_PERIODS = (5, 10, 20)
TECH_GAP_LOOKBACK = 5


def tick_size(price: float) -> float:
    """台股最小跳動單位（規格 §7 tick 對齊）。"""
    if price < 10:
        return 0.01
    if price < 50:
        return 0.05
    if price < 100:
        return 0.1
    if price < 500:
        return 0.5
    if price < 1000:
        return 1.0
    return 5.0
