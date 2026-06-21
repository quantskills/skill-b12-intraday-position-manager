# Claude Code Skill 安装说明

本包包含 1 个 Claude Code / Agent Skills 标准目录：

- `build-b12-intraday-position-manager`：BUILD 开发版（调用型），用于实时调仓决策。

## 安装到个人 Claude Code Skills

将上述目录复制到：

```text
~/.claude/skills/
```

Windows 示例：

```powershell
New-Item -ItemType Directory -Force "$HOME\.claude\skills"
Copy-Item ".\build-b12-intraday-position-manager" "$HOME\.claude\skills\" -Recurse -Force
```

安装后可在 Claude Code 中直接调用：

```text
/build-b12-intraday-position-manager
```

## 运行依赖

纯 Python 标准库，零框架依赖（无 pandas/numpy 等三方库）。

## 使用边界

- 本 skill 为调用型 BUILD，接收实时盈亏数据，返回标准化调仓指令。
- 不做数据拉取，输入由调用方传入。
- 不处理空头/双向/套利/跨期组合。
- 不感知涨跌停/停牌/流动性。
