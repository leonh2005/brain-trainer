# -*- coding: utf-8 -*-
"""chip-tracker SQLite 存取層。"""

import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chip.db")

_DDL = """
CREATE TABLE IF NOT EXISTS lists (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL UNIQUE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS stocks (
    code      TEXT PRIMARY KEY,
    name      TEXT NOT NULL DEFAULT '',
    list_id   INTEGER NOT NULL REFERENCES lists(id),
    added_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
);
CREATE TABLE IF NOT EXISTS stock_lists (
    code      TEXT NOT NULL REFERENCES stocks(code) ON DELETE CASCADE,
    list_id   INTEGER NOT NULL REFERENCES lists(id) ON DELETE CASCADE,
    added_at  TEXT NOT NULL DEFAULT (datetime('now','localtime')),
    PRIMARY KEY (code, list_id)
);
CREATE TABLE IF NOT EXISTS daily (
    code           TEXT NOT NULL,
    date           TEXT NOT NULL,
    foreign_net    INTEGER,
    trust_net      INTEGER,
    dealer_net     INTEGER,
    total_net      INTEGER,
    margin_balance INTEGER,
    short_balance  INTEGER,
    close          REAL,
    change_pct     REAL,
    change_point   REAL,
    foreign_ratio  REAL,
    UNIQUE(code, date)
);
CREATE TABLE IF NOT EXISTS weekly_tdcc (
    code          TEXT NOT NULL,
    date          TEXT NOT NULL,
    big400_pct    REAL,
    whale_holders INTEGER,
    retail_pct    REAL,
    UNIQUE(code, date)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS daily_ext (
    code      TEXT NOT NULL,
    date      TEXT NOT NULL,
    turnover  REAL,
    amplitude REAL,
    amount    REAL,
    UNIQUE(code, date)
);
CREATE TABLE IF NOT EXISTS cyq_cache (
    code       TEXT PRIMARY KEY,
    date       TEXT NOT NULL,
    payload    TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chart_patterns (
    code       TEXT PRIMARY KEY,
    date       TEXT NOT NULL,
    patterns   TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS strategy_signals (
    run_at     TEXT NOT NULL,
    strategy   TEXT NOT NULL,
    code       TEXT NOT NULL,
    name       TEXT NOT NULL,
    date       TEXT NOT NULL,
    close      REAL,
    PRIMARY KEY (run_at, strategy, code)
);
CREATE TABLE IF NOT EXISTS backtest_stats (
    run_at      TEXT NOT NULL,
    strategy    TEXT NOT NULL,
    hold_days   INTEGER NOT NULL,
    year        TEXT NOT NULL,
    samples     INTEGER NOT NULL,
    win_rate    REAL,
    avg_return  REAL,
    max_drawdown REAL,
    PRIMARY KEY (run_at, strategy, hold_days, year)
);
"""

_DAILY_COLS = (
    "foreign_net", "trust_net", "dealer_net", "total_net",
    "margin_balance", "short_balance", "close", "change_pct", "change_point",
    "foreign_ratio", "open", "high", "low", "volume",
)


def get_conn(db_path: str = None) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path or DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    # WAL + busy_timeout：web 同步回補與排程 updater 可能同時寫入
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.executescript(_DDL)
    # 既有 DB 遷移：舊表補 foreign_ratio 欄（新表已含於 DDL）
    try:
        conn.execute("ALTER TABLE daily ADD COLUMN foreign_ratio REAL")
    except sqlite3.OperationalError:
        pass  # duplicate column
    try:
        conn.execute("ALTER TABLE daily ADD COLUMN change_point REAL")
    except sqlite3.OperationalError:
        pass  # duplicate column
    for col, typ in (("open", "REAL"), ("high", "REAL"), ("low", "REAL"), ("volume", "INTEGER")):
        try:
            conn.execute(f"ALTER TABLE daily ADD COLUMN {col} {typ}")
        except sqlite3.OperationalError:
            pass  # duplicate column
    _migrate_lists(conn)
    _migrate_multi_list(conn)
    return conn


# 清單優先序：同時屬於多個清單時，隔日沖優先（出場／訊號規則以隔日沖為主）
PRIORITY_LISTS = ("隔日沖", "庫存")


def _primary_from_memberships(conn, code: str) -> int | None:
    rows = conn.execute(
        "SELECT sl.list_id, l.name FROM stock_lists sl "
        "JOIN lists l ON l.id = sl.list_id WHERE sl.code = ?", (code,)
    ).fetchall()
    if not rows:
        return None
    for name in PRIORITY_LISTS:
        hit = next((r["list_id"] for r in rows if r["name"] == name), None)
        if hit is not None:
            return hit
    return min(r["list_id"] for r in rows)


def _migrate_multi_list(conn) -> None:
    """將既有 stocks.list_id 種入 stock_lists（一次性、idempotent）。"""
    conn.execute(
        "INSERT OR IGNORE INTO stock_lists (code, list_id, added_at) "
        "SELECT code, list_id, added_at FROM stocks"
    )
    conn.commit()


def recompute_primary(conn, code: str) -> None:
    """依優先序重算 stocks.list_id（主清單）。"""
    pid = _primary_from_memberships(conn, code)
    if pid is not None:
        conn.execute("UPDATE stocks SET list_id = ? WHERE code = ?", (pid, code))
    conn.commit()


def list_stock_lists(conn) -> list:
    """回傳所有 (code, list_id) 隸屬關係，附主清單 ID。"""
    rows = conn.execute(
        "SELECT sl.code, s.name, sl.list_id, s.list_id AS _unused, "
        "(SELECT st.list_id FROM stocks st WHERE st.code = sl.code) AS primary_list_id, "
        "sl.added_at FROM stock_lists sl "
        "JOIN stocks s ON s.code = sl.code "
        "ORDER BY sl.added_at, sl.code"
    ).fetchall()
    return [dict(r) for r in rows]


def add_membership(conn, code: str, list_id: int, name: str = "", set_primary: bool = False) -> None:
    """加入某清單的隸屬（不移除其他清單）；set_primary 時強制設為主清單。"""
    conn.execute(
        "INSERT OR IGNORE INTO stocks (code, name, list_id) VALUES (?, ?, ?)",
        (code, name or code, list_id),
    )
    if name:
        conn.execute("UPDATE stocks SET name = ? WHERE code = ? AND (name = '' OR name = ?)",
                     (name, code, code))
    conn.execute("INSERT OR IGNORE INTO stock_lists (code, list_id) VALUES (?, ?)", (code, list_id))
    if set_primary:
        conn.execute("UPDATE stocks SET list_id = ? WHERE code = ?", (list_id, code))
    else:
        recompute_primary(conn, code)
    conn.commit()


def remove_membership(conn, code: str, list_id: int) -> bool:
    """只移除單一清單的隸屬；無任何隸屬時一併移除 stocks 列。"""
    cur = conn.execute("DELETE FROM stock_lists WHERE code = ? AND list_id = ?", (code, list_id))
    removed = cur.rowcount > 0
    if removed:
        remaining = conn.execute("SELECT 1 FROM stock_lists WHERE code = ? LIMIT 1", (code,)).fetchone()
        if remaining:
            recompute_primary(conn, code)
        else:
            conn.execute("DELETE FROM stocks WHERE code = ?", (code,))
        conn.commit()
    return removed


def _migrate_lists(conn) -> None:
    """自訂多清單遷移：seed 預設清單 + 把舊版 stocks.list_type 換成 list_id（一次性，idempotent）。

    新建 DB 的 stocks 表由 _DDL 直接建成 list_id 版本，這裡只處理帶著舊
    list_type CHECK 欄位的既有 DB。
    """
    if conn.execute("SELECT COUNT(*) AS n FROM lists").fetchone()["n"] == 0:
        conn.execute("INSERT INTO lists (name, sort_order) VALUES ('庫存', 0), ('觀察', 1)")
        conn.commit()

    cols = [r[1] for r in conn.execute("PRAGMA table_info(stocks)").fetchall()]
    if "list_type" not in cols:
        return  # 新 schema 或已遷移過

    holding_id = conn.execute("SELECT id FROM lists WHERE name='庫存'").fetchone()["id"]
    watch_id = conn.execute("SELECT id FROM lists WHERE name='觀察'").fetchone()["id"]
    conn.execute("ALTER TABLE stocks RENAME TO stocks_old")
    conn.execute("""
        CREATE TABLE stocks (
            code      TEXT PRIMARY KEY,
            name      TEXT NOT NULL DEFAULT '',
            list_id   INTEGER NOT NULL REFERENCES lists(id),
            added_at  TEXT NOT NULL DEFAULT (datetime('now','localtime'))
        )
    """)
    conn.execute(
        "INSERT INTO stocks (code, name, list_id, added_at) "
        "SELECT code, name, CASE list_type WHEN 'holding' THEN ? ELSE ? END, added_at FROM stocks_old",
        (holding_id, watch_id),
    )
    conn.execute("DROP TABLE stocks_old")
    conn.commit()


def list_stocks(conn) -> list:
    rows = conn.execute(
        "SELECT code, name, list_id FROM stocks ORDER BY added_at"
    ).fetchall()
    return [dict(r) for r in rows]


def add_stock(conn, code: str, name: str, list_id: int) -> None:
    """加入清單（多清單支援：不再覆寫既有主清單，除非該股票尚無其他隸屬）。"""
    existed = conn.execute("SELECT 1 FROM stocks WHERE code = ?", (code,)).fetchone()
    if existed:
        conn.execute("UPDATE stocks SET name = ? WHERE code = ?", (name or code, code))
        add_membership(conn, code, list_id, name)
    else:
        add_membership(conn, code, list_id, name, set_primary=True)


def list_lists(conn) -> list:
    rows = conn.execute(
        "SELECT id, name, sort_order FROM lists ORDER BY sort_order, id"
    ).fetchall()
    return [dict(r) for r in rows]


def add_list(conn, name: str) -> int:
    try:
        cur = conn.execute("INSERT INTO lists (name) VALUES (?)", (name,))
    except sqlite3.IntegrityError:
        raise ValueError(f"清單「{name}」已存在")
    conn.commit()
    return cur.lastrowid


def delete_list(conn, list_id: int) -> None:
    row = conn.execute("SELECT name FROM lists WHERE id = ?", (list_id,)).fetchone()
    if not row:
        raise ValueError("清單不存在")
    if row["name"] in ("庫存", "觀察"):
        raise ValueError("預設清單無法刪除")
    codes = [r["code"] for r in conn.execute(
        "SELECT code FROM stock_lists WHERE list_id = ?", (list_id,)
    ).fetchall()]
    conn.execute("DELETE FROM stock_lists WHERE list_id = ?", (list_id,))
    conn.execute("DELETE FROM stocks WHERE list_id = ?", (list_id,))
    conn.execute("DELETE FROM lists WHERE id = ?", (list_id,))
    for code in codes:
        recompute_primary(conn, code)
    conn.commit()


def remove_stock(conn, code: str) -> None:
    conn.execute("DELETE FROM stocks WHERE code = ?", (code,))
    conn.commit()


def upsert_daily(conn, code: str, date: str, **cols) -> None:
    cols = {k: v for k, v in cols.items() if k in _DAILY_COLS}
    if not cols:
        return
    names = ", ".join(cols)
    placeholders = ", ".join("?" for _ in cols)
    updates = ", ".join(f"{k}=COALESCE(excluded.{k}, {k})" for k in cols)
    conn.execute(
        f"INSERT INTO daily (code, date, {names}) VALUES (?, ?, {placeholders}) "
        f"ON CONFLICT(code, date) DO UPDATE SET {updates}",
        (code, date, *cols.values()),
    )


def upsert_weekly(conn, code: str, date: str, big400_pct, whale_holders, retail_pct) -> None:
    conn.execute(
        "INSERT INTO weekly_tdcc (code, date, big400_pct, whale_holders, retail_pct) "
        "VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(code, date) DO UPDATE SET "
        "big400_pct=COALESCE(excluded.big400_pct, big400_pct), "
        "whale_holders=COALESCE(excluded.whale_holders, whale_holders), "
        "retail_pct=COALESCE(excluded.retail_pct, retail_pct)",
        (code, date, big400_pct, whale_holders, retail_pct),
    )


def get_prev_close(conn, code: str, before_date: str):
    """指定日期之前最近一筆有收盤價的紀錄，回傳 (date, close) 或 None。"""
    row = conn.execute(
        "SELECT date, close FROM daily WHERE code = ? AND date < ? AND close IS NOT NULL "
        "ORDER BY date DESC LIMIT 1",
        (code, before_date),
    ).fetchone()
    return (row["date"], row["close"]) if row else None


def get_daily_history(conn, code: str, days: int = 30) -> list:
    rows = conn.execute(
        "SELECT * FROM daily WHERE code = ? ORDER BY date DESC LIMIT ?",
        (code, days),
    ).fetchall()
    return [dict(r) for r in rows]


def get_weekly_history(conn, code: str, weeks: int = 12) -> list:
    rows = conn.execute(
        "SELECT * FROM weekly_tdcc WHERE code = ? ORDER BY date DESC LIMIT ?",
        (code, weeks),
    ).fetchall()
    return [dict(r) for r in rows]


def latest_daily_date(conn, code: str):
    row = conn.execute(
        "SELECT MAX(date) AS d FROM daily WHERE code = ?", (code,)
    ).fetchone()
    return row["d"]


def latest_weekly_date(conn):
    row = conn.execute("SELECT MAX(date) AS d FROM weekly_tdcc").fetchone()
    return row["d"]


def get_meta(conn, key: str):
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_meta(conn, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    conn.commit()


def streak(values: list) -> int:
    """連續買超天數：從最新往回數連續 > 0 的天數（values 依日期新到舊）。"""
    count = 0
    for v in values:
        if v is None or v <= 0:
            break
        count += 1
    return count


def price_streak(values: list) -> int:
    """連漲跌天數：正數＝連漲天數，負數＝連跌天數，0＝平盤或無資料（values 依日期新到舊）。"""
    if not values or values[0] is None or values[0] == 0:
        return 0
    up = values[0] > 0
    count = 0
    for v in values:
        if v is None or v == 0 or (v > 0) != up:
            break
        count += 1
    return count if up else -count


def price_streak_pct(values: list, streak: int) -> float | None:
    """連漲跌期間累計漲跌幅（複利），streak 為 price_streak() 的結果。"""
    n = abs(streak)
    if n == 0:
        return None
    cum = 1.0
    for v in values[:n]:
        cum *= 1 + v / 100
    return round((cum - 1) * 100, 2)
