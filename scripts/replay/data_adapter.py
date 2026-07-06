"""
data_adapter — 唯一数据源耦合点

职责：
    1) 从 panda-data（或本地 CSV 兜底）拉一天的分钟线
    2) 把一根 bar + 当前持仓 → B12 请求 dict

未来换 CTP / Wind / 券商 API 时，只需替换本文件。
"""
from __future__ import annotations
import csv
import os


# ── 数据源 1：panda-data（真实市场数据） ──────────────────────────────
def bars_from_panda_data(symbol: str, date: str) -> list[dict]:
    """
    调 panda_data.get_stock_min 拉一天 1 分钟线。

    Args:
        symbol: 品种代码，如 "600036" 或 "000001.SZ"
        date:   交易日 "YYYYMMDD"，如 "20260701"

    Returns:
        list of {datetime: "YYYY-MM-DD HH:MM:SS", close: float, ...}

    Raises:
        ImportError:  panda_data 不可用
        RuntimeError: 该日无数据
    """
    try:
        import panda_data  # type: ignore
    except ImportError as e:
        raise ImportError(
            "panda_data 未安装。可通过 bars_from_csv() 传本地 CSV 兜底。"
        ) from e

    df = panda_data.get_stock_min(
        symbol=symbol,
        start_date=date,
        end_date=date,
        frequency="1m",
    )
    if df is None or len(df) == 0:
        raise RuntimeError(f"panda_data 未返回 {symbol}@{date} 的分钟数据")
    records = df.to_dict("records")
    # 规范化 datetime 字段（有的实现里是 datetime，有的是 minute + date 拼）
    return [_normalize_bar(r) for r in records]


def _normalize_bar(r: dict) -> dict:
    """把不同来源的字段统一为 {datetime, open, close, high, low, volume}。"""
    dt = r.get("datetime")
    if not dt and "date" in r and "minute" in r:
        # 有些 panda_data 版本用 date=YYYYMMDD + minute=HHMMSS 拼
        d, m = str(r["date"]), str(r["minute"])
        # minute 可能是 "HH:MM" 或 "HHMM" 或 "HHMMSS"
        m = m.replace(":", "")
        if len(m) == 4:  # HHMM
            m = m + "00"
        dt = f"{d[:4]}-{d[4:6]}-{d[6:8]} {m[:2]}:{m[2:4]}:{m[4:6]}"
    return {
        "datetime": dt,
        "open": float(r.get("open", 0.0)),
        "close": float(r.get("close", 0.0)),
        "high": float(r.get("high", 0.0)),
        "low": float(r.get("low", 0.0)),
        "volume": float(r.get("volume", 0.0)),
    }


# ── 数据源 2：本地 CSV（兜底 / 测试） ──────────────────────────────
def bars_from_csv(path: str) -> list[dict]:
    """
    从本地 CSV 读分钟线。

    CSV 必须包含表头：datetime, close（其余可选）
    datetime 格式 "YYYY-MM-DD HH:MM:SS"

    用途：
        - panda-data 不可用时的兜底
        - test_replay.py 用固定数据做回归
    """
    if not os.path.isfile(path):
        raise FileNotFoundError(path)
    bars = []
    with open(path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            bars.append({
                "datetime": row["datetime"],
                "open": float(row.get("open") or row["close"]),
                "close": float(row["close"]),
                "high": float(row.get("high") or row["close"]),
                "low": float(row.get("low") or row["close"]),
                "volume": float(row.get("volume") or 0.0),
            })
    if not bars:
        raise RuntimeError(f"CSV {path} 无有效分钟数据")
    return bars


# ── B12 入参构造 ──────────────────────────────────────────────────────
def build_b12_input(
    bar: dict,
    code: str,
    sellable: int,
    locked: int,
    cash: float,
    entry_price: float | None,
    max_qty: int | None = None,
) -> dict | None:
    """
    一根 bar + 当前持仓 → B12 请求 dict。

    Args:
        bar:         data_adapter 规范化后的 bar
        code:        品种代码
        sellable:    当前可卖数量
        locked:      T+1 锁仓数量
        cash:        当前可用现金
        entry_price: 加权平均建仓价（None → pnl_pct 记 0）
        max_qty:     可选目标仓位上限

    Returns:
        B12 请求 dict；若 bar.close<=0 或 entry_price 无效 → None（跳过）
    """
    price = bar["close"]
    if price <= 0:
        return None

    time_str = bar["datetime"][11:16]  # "HH:MM"

    total = sellable + locked
    if total == 0 or entry_price is None or entry_price <= 0:
        # 空仓 → pnl_pct 无意义，B12 仍然接受（会走 hold 分支）
        pnl_pct = 0.0
    else:
        pnl_pct = round((price - entry_price) / entry_price, 6)

    req = {
        "code": code,
        "pnl_pct": pnl_pct,
        "sellable_qty": int(sellable),
        "locked_qty": int(locked),
        "price": float(price),
        "available_cash": float(cash),
        "time": time_str,
    }
    if max_qty is not None:
        req["max_qty"] = int(max_qty)
    return req
