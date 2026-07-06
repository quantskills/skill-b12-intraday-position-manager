"""B12 replay 子包 —— 离线单品种单日回放。

模块划分：
    data_adapter — panda-data / CSV → 分钟 bars（**唯一数据源耦合点**）
    simulator    — Position 状态机 + run_replay 主循环
    report       — trades.csv / snapshots.csv / summary.txt 输出
    main         — CLI 入口
"""
