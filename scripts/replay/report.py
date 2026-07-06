"""
report — 输出 trades.csv / snapshots.csv / summary.txt

matplotlib 可选：装了就画一张 K 线 + 调仓标记，没装就跳过。
"""
from __future__ import annotations
import csv
import os


def _write_csv(path: str, rows: list[dict], columns: list[str]) -> None:
    """写 CSV。rows 为空时写一个空表头。"""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in columns})


def dump_trades(pos, out_path: str) -> None:
    cols = [
        "datetime", "time", "action", "qty_change", "price",
        "sellable_after", "locked_after", "cash_after",
        "flags", "market", "reason",
    ]
    _write_csv(out_path, pos.trades, cols)


def dump_snapshots(pos, out_path: str) -> None:
    cols = [
        "datetime", "price", "sellable", "locked", "total",
        "cash", "entry_price", "unrealized_pnl", "action",
    ]
    _write_csv(out_path, pos.snapshots, cols)


def dump_summary(
    pos,
    initial_sellable: int,
    initial_cash: float,
    entry_price: float | None,
    bars: list[dict],
    out_path: str,
) -> str:
    """输出摘要文本；同时返回字符串用于 stdout。"""
    trades = pos.trades
    n_buy = sum(1 for t in trades if t["qty_change"] > 0)
    n_sell = sum(1 for t in trades if t["qty_change"] < 0)
    n_snapshots = len(pos.snapshots)
    n_skip_session = sum(1 for s in pos.snapshots if s["action"] == "skip_session")

    final_price = bars[-1]["close"] if bars else 0.0
    # 未实现盈亏（按最后价评估剩余持仓）
    unrealized = pos.total * (final_price - (pos.entry_price or final_price))

    # 总权益 = 现金 + 剩余持仓市值
    equity_final = pos.cash + pos.total * final_price
    equity_initial = initial_cash + initial_sellable * (entry_price or 0.0)
    pnl_total = equity_final - equity_initial
    pnl_pct = (pnl_total / equity_initial * 100) if equity_initial else 0.0

    lines = [
        f"{'=' * 60}",
        f"B12 单日单品种回放摘要",
        f"{'=' * 60}",
        f"品种           : {pos.code}",
        f"起始持仓       : sellable={initial_sellable}  entry={entry_price}",
        f"起始现金       : {initial_cash:,.2f}",
        f"最终持仓       : sellable={pos.sellable}  locked={pos.locked}  total={pos.total}",
        f"最终现金       : {pos.cash:,.2f}",
        f"最终价格       : {final_price:.4f}",
        f"最终 entry_price: {pos.entry_price}",
        f"",
        f"起始权益       : {equity_initial:,.2f}",
        f"最终权益       : {equity_final:,.2f}",
        f"总盈亏         : {pnl_total:+,.2f}  ({pnl_pct:+.2f}%)",
        f"其中未实现盈亏 : {unrealized:+,.2f}",
        f"",
        f"bar 总数       : {n_snapshots}",
        f"  其中跳过时段 : {n_skip_session}",
        f"调仓次数       : {len(trades)}",
        f"  加仓         : {n_buy}",
        f"  减仓/强平    : {n_sell}",
        f"{'=' * 60}",
    ]
    text = "\n".join(lines)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return text


def dump_plot(pos, bars: list[dict], out_path: str) -> bool:
    """
    可选：画 K 线 + 调仓标记。matplotlib 缺失则返回 False。
    """
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False

    if not bars:
        return False

    xs = list(range(len(bars)))
    closes = [b["close"] for b in bars]

    fig, ax = plt.subplots(figsize=(14, 6))
    ax.plot(xs, closes, color="#333", linewidth=1.0, label="close")

    # 调仓点：按索引匹配 bar
    dt_to_idx = {b["datetime"]: i for i, b in enumerate(bars)}
    for t in pos.trades:
        idx = dt_to_idx.get(t["datetime"])
        if idx is None:
            continue
        color = "red" if t["qty_change"] > 0 else "green"
        marker = "^" if t["qty_change"] > 0 else "v"
        ax.scatter([idx], [t["price"]], color=color, marker=marker, s=60, zorder=3)

    # 每小时一个 x 轴刻度
    step = max(1, len(bars) // 12)
    ax.set_xticks(xs[::step])
    ax.set_xticklabels([bars[i]["datetime"][11:16] for i in xs[::step]], rotation=45)
    ax.set_title(f"B12 replay: {pos.code}  ({bars[0]['datetime'][:10]})")
    ax.set_xlabel("time")
    ax.set_ylabel("price")
    ax.grid(True, alpha=0.3)

    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    fig.tight_layout()
    fig.savefig(out_path, dpi=100)
    plt.close(fig)
    return True
