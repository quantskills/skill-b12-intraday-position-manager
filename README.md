# B12 日内仓位动态管理

当需要对日内多品种持仓做动态仓位管理时，使用此 skill。支持 A股/A股ETF/股指期货/商品期货/港股+ETF；区分 T+1/T+0、昨仓/今仓、保证金/现金，输出标准 8 字段调仓指令。

## 目录结构

```
build-b12-intraday-position-manager/
├── README.md                              ← 本文件（交付说明）
├── INSTALL_CLAUDE_CODE.md                 ← 安装指南
├── requirements.txt                       ← 依赖声明
├── build-b12-intraday-position-manager/   ← 开发产物
│   ├── SKILL.md                           ← 技能设计书（v2）
│   ├── scripts/
│   │   ├── build.py                       ← 主入口（run / validate_input）
│   │   ├── test.py                        ← 自测脚本
│   │   ├── classify.py                    ← 品种识别
│   │   ├── common.py                      ← 共享常量与工具
│   │   ├── specs.py                       ← 合约规格加载器
│   │   └── markets/
│   │       ├── __init__.py
│   │       ├── a_stock.py                 ← A股 + A股ETF（T+1）
│   │       ├── index_future.py            ← 股指期货（IF/IC/IH/IM）
│   │       ├── commodity_future.py        ← 商品期货（rb/cu/m/au/ag/i）
│   │       └── hk_stock.py                ← 港股+ETF（T+0）
│   └── references/
│       ├── api_guide.md                   ← 接口调用文档
│       └── contract_specs.json            ← 合约规格中央表
└── (无 production 目录：调用型 BUILD，实时返回)
```

## 快速开始

```bash
cd build-b12-intraday-position-manager/scripts
python3 build.py
python3 test.py
```

## 核心设计要点

1. **五级优先级决策**：强平（时间触发）→ 全平止损（浮亏 ≥ 1%）→ 砍半仓（浮亏 ≥ 0.5%）→ 加仓 50%（浮盈 > 1%）→ 持有。数量操作向下取整到品种最小交易单位（A股 100 股、期货 1 手）。

2. **T+1/T+0 仓位拆分**：输入 `sellable_qty + locked_qty` 替代单一 `current_qty`。T+1 品种（A股/ETF）当日新建仓位被锁定不可卖，强平和止损仅操作可卖部分；T+0 品种（期货/港股）全部仓位可操作。

3. **资金校验阻断**：加仓时按品种计算所需现金（A股/港股）或保证金（期货），不足时直接 `hold`，不降级到部分加仓，避免半仓指令导致执行不确定性。

4. **模块化规则引擎**：`classify.py` 识别品种 → `specs.py` 加载合约规格 → 各 `markets/*.py` 独立实现品种专属仓位逻辑。新增品种只需添加一个市场模块并补充 `contract_specs.json`。

5. **纯 Python 零依赖**：仅使用标准库（json/os/re/sys），无 pandas/numpy 等三方库依赖。

## 验收状态

- build.py 独立可运行 ✅
- validate_input 输入校验 ✅
- test.py 自测覆盖：正常输入、边界值、多品种批量、资金不足、强平触发 ✅

## 局限与后续优化方向

| 局限 | 说明 | 后续 |
|---|---|---|
| 仅多头 | 不处理空头/双向/套利/跨期组合 | v3 扩展 |
| 不感知涨跌停/停牌/流动性 | 执行失败由调用方回报 | 接入行情状态标志 |
| 手续费固定 fee_rate | 不计印花税、过户费、规费档位 | 细化费率模型 |
| 港股 lot_size 仅 6 支 | 未命中按 100 兜底 | 扩展覆盖表 |
| 不处理多币种 | 港股/A股汇率由调用方自行换算 | 接入汇率 |
| 商品期货品种有限 | 仅 rb/cu/m/au/ag/i | 补充 contract_specs.json |
| 不区分集合竞价/盘前盘后 | 时间阈值一刀切 | 接入交易时段日历 |
