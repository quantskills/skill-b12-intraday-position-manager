"""
main — CLI 入口

用法：
    # panda-data 拉真实数据
    python scripts/replay/main.py --symbol 600036 --date 20260701 \\
        --initial-qty 1000 --initial-cash 100000 --entry-price 10.0 \\
        --out ./replay_out/

    # 本地 CSV 兜底
    python scripts/replay/main.py --csv tests/fixtures/sample.csv --code 600036 \\
        --initial-qty 1000 --initial-cash 100000 --entry-price 10.0 \\
        --out ./replay_out/
"""
from __future__ import annotations
import argparse
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from data_adapter import bars_from_panda_data, bars_from_csv  # noqa: E402
from simulator import run_replay  # noqa: E402
from report import dump_trades, dump_snapshots, dump_summary, dump_plot  # noqa: E402


def parse_args():
    p = argparse.ArgumentParser(description="B12 单品种单日回放 CLI")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--symbol", help="品种代码（走 panda_data）")
    src.add_argument("--csv", help="本地 CSV 数据文件路径")

    p.add_argument("--date", help="交易日 YYYYMMDD（--symbol 时必填）")
    p.add_argument("--code", help="品种代码（--csv 时必填，用于 B12 品种识别）")

    p.add_argument("--initial-qty", type=int, default=0, help="起始可卖持仓")
    p.add_argument("--initial-cash", type=float, default=100000.0, help="起始现金")
    p.add_argument("--entry-price", type=float, default=None, help="起始建仓价")
    p.add_argument("--max-qty", type=int, default=None, help="目标仓位上限（可选）")

    p.add_argument("--out", default="./replay_out", help="输出目录")
    p.add_argument("--no-session-check", action="store_true",
                   help="关闭 B12 时段校验（回测/离线场景推荐开启）")
    p.add_argument("--no-plot", action="store_true", help="跳过画图")
    return p.parse_args()


def main():
    args = parse_args()

    # ── 拉数据 ──
    if args.symbol:
        if not args.date:
            print("[ERR] --symbol 模式必须传 --date YYYYMMDD", file=sys.stderr)
            sys.exit(2)
        code = args.symbol
        bars = bars_from_panda_data(args.symbol, args.date)
    else:
        if not args.code:
            print("[ERR] --csv 模式必须传 --code CODE", file=sys.stderr)
            sys.exit(2)
        code = args.code
        bars = bars_from_csv(args.csv)

    if not bars:
        print("[ERR] 无 bar 数据", file=sys.stderr)
        sys.exit(1)

    print(f"[INFO] 加载 {len(bars)} 根 bar（{bars[0]['datetime']} → {bars[-1]['datetime']}）")

    # ── 起始建仓价推断 ──
    entry_price = args.entry_price
    if args.initial_qty > 0 and entry_price is None:
        entry_price = bars[0]["close"]
        print(f"[INFO] entry_price 未指定，用首根 bar close={entry_price:.4f}")

    # ── 回放 ──
    pos = run_replay(
        bars=bars,
        code=code,
        initial_sellable=args.initial_qty,
        initial_cash=args.initial_cash,
        entry_price=entry_price,
        max_qty=args.max_qty,
        session_check=not args.no_session_check,
    )

    # ── 输出 ──
    out_dir = args.out
    os.makedirs(out_dir, exist_ok=True)
    dump_trades(pos, os.path.join(out_dir, "trades.csv"))
    dump_snapshots(pos, os.path.join(out_dir, "snapshots.csv"))
    summary = dump_summary(
        pos, args.initial_qty, args.initial_cash, entry_price,
        bars, os.path.join(out_dir, "summary.txt"),
    )
    print(summary)

    if not args.no_plot:
        ok = dump_plot(pos, bars, os.path.join(out_dir, "replay.png"))
        if ok:
            print(f"[INFO] 画图已保存：{out_dir}/replay.png")
        else:
            print(f"[INFO] matplotlib 不可用，跳过画图")

    print(f"[INFO] trades.csv / snapshots.csv / summary.txt 已写入 {out_dir}/")


if __name__ == "__main__":
    main()
