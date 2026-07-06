"""
simulator — Position 状态机 + run_replay 主循环

设计要点：
    1) 单品种、单日、离线（对齐 Q1-Q3）
    2) T+1 语义：加仓当日进 locked，本日不转 sellable（跨日超出回放范围）
    3) entry_price 用加权平均维护，加仓稀释、减仓保持
    4) 时段外 bar 由 B12 抛 ValueError，回放器 catch 后跳过（不做 hold）
    5) 成交假设：分钟 close 直接成交，无滑点/未成交/涨跌停约束（乐观回放）
"""
from __future__ import annotations
import os
import sys
from typing import Callable

# 允许作为 `python scripts/replay/main.py` 或 `python -m scripts.replay.main` 运行
_HERE = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(_HERE)
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from build import run as b12_run  # noqa: E402


class Position:
    """
    单品种持仓状态机。

    Attributes:
        code:         品种代码
        sellable:     可卖数量（T+1 品种为历史仓位）
        locked:       锁仓数量（A股/ETF 表示今日新买入被 T+1 锁定）
        entry_price:  加权平均建仓价，None 表示空仓
        cash:         当前可用现金/保证金
        trades:       调仓日志 list of dict
        snapshots:    每 tick 快照 list of dict
    """

    def __init__(
        self,
        code: str,
        initial_sellable: int = 0,
        initial_locked: int = 0,
        initial_cash: float = 0.0,
        entry_price: float | None = None,
    ):
        self.code = code
        self.sellable = int(initial_sellable)
        self.locked = int(initial_locked)
        self.cash = float(initial_cash)
        self.entry_price = entry_price
        self.trades: list[dict] = []
        self.snapshots: list[dict] = []

    @property
    def total(self) -> int:
        return self.sellable + self.locked

    def apply(self, instr: dict, bar: dict) -> None:
        """
        根据 B12 指令更新持仓和现金。

        规则：
            qty_change > 0 (buy)  → 新买入进 locked（T+1），entry_price 加权更新
            qty_change < 0 (sell) → 从 sellable 扣减，entry_price 保持
            qty_change == 0       → 什么都不做（含 hold 和封顶）
        """
        qty_change = int(instr["qty_change"])
        price = float(bar["close"])

        if qty_change > 0:
            # 加仓：新买入进 locked，加权平均更新 entry_price
            old_total = self.total
            new_total = old_total + qty_change
            if self.entry_price is None or old_total == 0:
                self.entry_price = price
            else:
                self.entry_price = (
                    (self.entry_price * old_total + price * qty_change) / new_total
                )
            self.locked += qty_change
            self.cash -= self._buy_cost(qty_change, price, instr)
        elif qty_change < 0:
            sell_qty = -qty_change
            # 从 sellable 扣（B12 保证不会卖超 sellable）
            self.sellable -= sell_qty
            self.cash += sell_qty * price
            # entry_price 保持不变（成本法）
            # 若清空所有持仓，entry_price 归零
            if self.total == 0:
                self.entry_price = None

        # 记录 trade（含 hold）
        if qty_change != 0:
            self.trades.append({
                "datetime": bar["datetime"],
                "time": instr["time"],
                "action": instr["action"],
                "qty_change": qty_change,
                "price": price,
                "sellable_after": self.sellable,
                "locked_after": self.locked,
                "cash_after": round(self.cash, 2),
                "reason": instr["reason"],
                "flags": ",".join(instr.get("flags", [])),
                "market": instr.get("market", ""),
            })

    def _buy_cost(self, qty: int, price: float, instr: dict) -> float:
        """从 B12 输出的 cash_req 拿实际所需现金（含手续费）。fallback 无手续费。"""
        cash_req = instr.get("cash_req")
        if cash_req and cash_req > 0:
            return float(cash_req)
        return qty * price

    def snapshot(self, bar: dict, action: str = "hold") -> None:
        """记录一根 bar 的持仓快照。"""
        self.snapshots.append({
            "datetime": bar["datetime"],
            "price": bar["close"],
            "sellable": self.sellable,
            "locked": self.locked,
            "total": self.total,
            "cash": round(self.cash, 2),
            "entry_price": round(self.entry_price, 4) if self.entry_price else None,
            "unrealized_pnl": round(
                self.total * (bar["close"] - (self.entry_price or bar["close"])), 2
            ),
            "action": action,
        })


def run_replay(
    bars: list[dict],
    code: str,
    initial_sellable: int,
    initial_cash: float,
    entry_price: float | None,
    max_qty: int | None = None,
    session_check: bool = True,
    input_builder: Callable | None = None,
) -> Position:
    """
    执行单品种单日回放。

    Args:
        bars:              规范化后的分钟 bar 序列
        code:              品种代码
        initial_sellable:  起始可卖持仓（假设为历史仓位，即刻可卖）
        initial_cash:      起始现金
        entry_price:       起始建仓价（若 initial_sellable > 0，必须非 None）
        max_qty:           可选目标仓位上限
        session_check:     是否让 B12 校验时段（默认 True，非交易时段跳过）
        input_builder:     可选自定义 build_b12_input（测试用）

    Returns:
        Position（含 trades 和 snapshots）
    """
    if input_builder is None:
        from data_adapter import build_b12_input
        input_builder = build_b12_input

    pos = Position(
        code=code,
        initial_sellable=initial_sellable,
        initial_locked=0,
        initial_cash=initial_cash,
        entry_price=entry_price,
    )

    for bar in bars:
        req = input_builder(
            bar=bar, code=code,
            sellable=pos.sellable, locked=pos.locked,
            cash=pos.cash, entry_price=pos.entry_price,
            max_qty=max_qty,
        )
        if req is None:
            # 无效 bar（价格异常等），仅快照
            pos.snapshot(bar, action="skip")
            continue

        try:
            results = b12_run(req, session_check=session_check)
        except (ValueError, KeyError, TypeError):
            # 时段外或校验失败：跳过 tick，仅快照
            pos.snapshot(bar, action="skip_session")
            continue

        instr = results[0]
        pos.apply(instr, bar)
        pos.snapshot(bar, action=instr["action"])

    return pos
