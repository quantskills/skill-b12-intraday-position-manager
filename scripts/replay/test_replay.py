"""
test_replay — 用固定 mock bars 做回归（不依赖 panda-data）

覆盖场景：
    1) 纯持仓（价格平稳，pnl 未触发任何阈值）
    2) 上涨触发加仓（浮盈 > 1% 且 max_qty 未封顶）
    3) 下跌触发砍半（-0.5% ≤ pnl < -1%）
    4) 深跌触发全平（pnl ≤ -1%）
    5) 尾盘触发强平（time >= 14:45）
    6) max_qty 封顶（上涨但已到上限，flag=capped_by_max_qty）
    7) 时段外 bar（如 12:00 午休）跳过
    8) T+1 语义：同一天加仓后 locked 增加，sellable 不变
"""
from __future__ import annotations
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from simulator import run_replay, Position  # noqa: E402


# ── 工具：生成 mock bars ──────────────────────────────────────────────
def make_bar(hhmm: str, close: float, date: str = "2026-07-01") -> dict:
    """构造一根规范化 bar。"""
    return {
        "datetime": f"{date} {hhmm}:00",
        "open": close, "close": close, "high": close, "low": close,
        "volume": 100000.0,
    }


def line_bars(times: list[str], prices: list[float]) -> list[dict]:
    assert len(times) == len(prices)
    return [make_bar(t, p) for t, p in zip(times, prices)]


# ── 单元测试 ──────────────────────────────────────────────────────────
_PASSED = 0
_FAILED = 0
_ERRORS: list[str] = []


def check(cond: bool, msg: str):
    global _PASSED, _FAILED
    if cond:
        _PASSED += 1
        print(f"  ✓ {msg}")
    else:
        _FAILED += 1
        _ERRORS.append(msg)
        print(f"  ✗ {msg}")


def test_flat_price_no_trade():
    """场景 1：价格平稳，pnl_pct 始终 0 → 只有 hold，无调仓。"""
    print("\n[test_flat_price_no_trade]")
    bars = line_bars(
        ["10:00", "10:01", "10:02", "10:03", "10:04"],
        [10.0, 10.0, 10.0, 10.0, 10.0],
    )
    pos = run_replay(
        bars=bars, code="600036",
        initial_sellable=1000, initial_cash=100000.0, entry_price=10.0,
    )
    check(len(pos.trades) == 0, f"无调仓（trades={len(pos.trades)}）")
    check(pos.sellable == 1000, f"sellable 保持 1000（实际 {pos.sellable}）")
    check(pos.locked == 0, f"locked 保持 0（实际 {pos.locked}）")


def test_up_triggers_add():
    """场景 2：价格从 10 涨到 10.15（+1.5% > 1%）→ 触发加仓，locked +500，sellable 不变。"""
    print("\n[test_up_triggers_add]")
    bars = line_bars(
        ["10:00", "10:01", "10:02"],
        [10.0, 10.0, 10.15],  # 第 3 根 pnl=+1.5%
    )
    pos = run_replay(
        bars=bars, code="600036",
        initial_sellable=1000, initial_cash=100000.0, entry_price=10.0,
    )
    buys = [t for t in pos.trades if t["qty_change"] > 0]
    check(len(buys) >= 1, f"至少触发 1 次加仓（实际 {len(buys)}）")
    check(pos.locked > 0, f"locked>0（实际 {pos.locked}，T+1 语义正确）")
    check(pos.sellable == 1000, f"sellable 不变 1000（T+1 语义，实际 {pos.sellable}）")
    check(pos.cash < 100000.0, f"cash 减少（实际 {pos.cash:.2f}）")


def test_down_triggers_half_cut():
    """场景 3：价格从 10 跌到 9.94（-0.6%）→ 触发砍半仓。"""
    print("\n[test_down_triggers_half_cut]")
    bars = line_bars(
        ["10:00", "10:01"],
        [10.0, 9.94],  # 第 2 根 pnl=-0.6%
    )
    pos = run_replay(
        bars=bars, code="600036",
        initial_sellable=1000, initial_cash=100000.0, entry_price=10.0,
    )
    sells = [t for t in pos.trades if t["qty_change"] < 0]
    check(len(sells) == 1, f"触发 1 次减仓（实际 {len(sells)}）")
    check(sells[0]["qty_change"] == -500, f"砍半 500 股（实际 {sells[0]['qty_change']}）")
    check(pos.sellable == 500, f"sellable 剩 500（实际 {pos.sellable}）")


def test_deep_down_triggers_close_all():
    """场景 4：价格跌 -1.5% → 触发全平（sellable 归零，locked 保留）。"""
    print("\n[test_deep_down_triggers_close_all]")
    bars = line_bars(
        ["10:00", "10:01"],
        [10.0, 9.85],
    )
    pos = run_replay(
        bars=bars, code="600036",
        initial_sellable=1000, initial_cash=100000.0, entry_price=10.0,
    )
    sells = [t for t in pos.trades if t["qty_change"] < 0]
    check(len(sells) == 1, "触发 1 次全平")
    check(sells[0]["qty_change"] == -1000, f"全平 1000 股（实际 {sells[0]['qty_change']}）")
    check(pos.sellable == 0, f"sellable 归零（实际 {pos.sellable}）")
    check("stop_loss_full" in sells[0]["flags"], f"flag 含 stop_loss_full（实际 {sells[0]['flags']}）")


def test_force_close_at_1445():
    """场景 5：价格平稳，但时间到 14:45 → 触发强平。"""
    print("\n[test_force_close_at_1445]")
    bars = line_bars(
        ["14:44", "14:45"],
        [10.0, 10.0],  # 价格未变，pnl=0
    )
    pos = run_replay(
        bars=bars, code="600036",
        initial_sellable=1000, initial_cash=100000.0, entry_price=10.0,
    )
    sells = [t for t in pos.trades if t["qty_change"] < 0]
    check(len(sells) == 1, "14:45 触发强平")
    check(sells[0]["qty_change"] == -1000, f"清空 1000 股（实际 {sells[0]['qty_change']}）")
    check("force_close" in sells[0]["flags"], f"flag 含 force_close（实际 {sells[0]['flags']}）")


def test_max_qty_cap():
    """场景 6：max_qty=1200，起始 1000，加仓被封顶为 200 而非 500。"""
    print("\n[test_max_qty_cap]")
    bars = line_bars(
        ["10:00", "10:01"],
        [10.0, 10.15],  # pnl=+1.5%
    )
    pos = run_replay(
        bars=bars, code="600036",
        initial_sellable=1000, initial_cash=100000.0, entry_price=10.0,
        max_qty=1200,
    )
    buys = [t for t in pos.trades if t["qty_change"] > 0]
    check(len(buys) == 1, f"触发 1 次加仓（实际 {len(buys)}）")
    check(buys[0]["qty_change"] == 200, f"封顶到 200（实际 {buys[0]['qty_change']}）")
    check("capped_by_max_qty" in buys[0]["flags"], f"flag 含 capped_by_max_qty（{buys[0]['flags']}）")


def test_lunch_break_skipped():
    """场景 7：11:35 / 12:00 午休时间 → B12 抛异常，simulator 跳过。"""
    print("\n[test_lunch_break_skipped]")
    bars = line_bars(
        ["10:00", "11:35", "12:00", "13:00"],
        [10.0, 10.0, 10.0, 10.0],
    )
    pos = run_replay(
        bars=bars, code="600036",
        initial_sellable=1000, initial_cash=100000.0, entry_price=10.0,
        session_check=True,
    )
    skip_count = sum(1 for s in pos.snapshots if s["action"] == "skip_session")
    check(skip_count == 2, f"11:35 + 12:00 各跳过 1 次（共 {skip_count}）")
    check(len(pos.snapshots) == 4, f"共 4 根 bar 快照（实际 {len(pos.snapshots)}）")


def test_t1_locked_growth():
    """场景 8：连续两次加仓 → locked 累加，sellable 保持不变。"""
    print("\n[test_t1_locked_growth]")
    # 只让第一次加仓触发（entry_price 会被加权稀释，第二次可能不再触发）
    # 这里放三根：10.0 → 10.20（+2%，加仓 500，稀释后 entry~10.067）
    # 第三根 10.30（相对 10.067 涨 2.3%，再次加仓）
    bars = line_bars(
        ["10:00", "10:01", "10:02"],
        [10.0, 10.20, 10.40],
    )
    pos = run_replay(
        bars=bars, code="600036",
        initial_sellable=1000, initial_cash=1000000.0, entry_price=10.0,
    )
    buys = [t for t in pos.trades if t["qty_change"] > 0]
    check(len(buys) >= 1, f"至少 1 次加仓（实际 {len(buys)}）")
    check(pos.sellable == 1000, f"sellable 保持 1000（T+1，实际 {pos.sellable}）")
    check(pos.locked > 0, f"locked 累加 > 0（实际 {pos.locked}）")


def test_short_of_lot():
    """场景 9：起始 50 股（不足一手）触发强平 → v3 允许零股清仓。"""
    print("\n[test_short_of_lot]")
    bars = line_bars(["14:45"], [10.0])
    pos = run_replay(
        bars=bars, code="600036",
        initial_sellable=50, initial_cash=100000.0, entry_price=10.0,
    )
    sells = [t for t in pos.trades if t["qty_change"] < 0]
    check(len(sells) == 1, "强平触发（v3 允许零股清仓）")
    check(sells[0]["qty_change"] == -50, f"清空 50 股（实际 {sells[0]['qty_change']}）")
    check(pos.sellable == 0, f"sellable 归零（实际 {pos.sellable}）")


# ── 运行所有测试 ──────────────────────────────────────────────────────
def run_all():
    print("=" * 64)
    print("B12 replay 回归测试（mock bars，不依赖 panda-data）")
    print("=" * 64)

    tests = [
        test_flat_price_no_trade,
        test_up_triggers_add,
        test_down_triggers_half_cut,
        test_deep_down_triggers_close_all,
        test_force_close_at_1445,
        test_max_qty_cap,
        test_lunch_break_skipped,
        test_t1_locked_growth,
        test_short_of_lot,
    ]
    for t in tests:
        try:
            t()
        except Exception as e:
            global _FAILED
            _FAILED += 1
            _ERRORS.append(f"{t.__name__} 异常：{e}")
            print(f"  ✗ EXCEPTION in {t.__name__}: {e}")

    print("\n" + "=" * 64)
    print(f"测试总数：{_PASSED + _FAILED}  通过：{_PASSED}  失败：{_FAILED}")
    print("=" * 64)
    if _FAILED > 0:
        print("\n失败清单：")
        for e in _ERRORS:
            print(f"  - {e}")
        sys.exit(1)
    print("\n✓ 所有用例通过")


if __name__ == "__main__":
    run_all()
