# Quant Arena 量化竞技场

Quant Arena 是一个自用的评测平台。它比较不同的 AI 工具写量化策略的能力。

- 每个参赛模型在一个独立的考场目录里工作 60 分钟，写出一个策略。
- 平台在参赛模型看不到的样本外数据上运行这个策略，并给出分数和标签。
- 回测引擎是 NautilusTrader `2.0.0rc11`。市场是币安 U 本位永续合约，共 20 个标的。

设计和每一步的结论在 [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) 里。

## 1. 部署

前提：机器上有 `uv`。macOS 还要有 `libomp`（`brew install libomp`）。

```bash
scripts/bootstrap.sh
```

这个脚本安装锁定的环境，生成 `arena.toml`，并核对全部库的导入。

然后做两件事：

1. 打开 `arena.toml`。如果四个数据根目录的默认位置不合适，修改它们。请写绝对路径或以 `~` 开头的路径。
2. 下载并转换数据。每道考题运行一次。原始文件只下载一次，两道考题共用它们。

```bash
uv run arena data download crypto_cta_v1
```

```bash
uv run arena data download crypto_neutral_v1
```

下载后，平台把原始文件的指纹和考题文件里记录的指纹比较。指纹不同表示数据和原来的评测不一样。

## 2. 四个数据根目录

| 目录 | 内容 |
|---|---|
| `~/quant_arena_data/<考题>/` | 开发数据。考场可以读它 |
| `~/quant_arena_sealed/` | 样本外数据和全部原始下载文件。考场不能读它 |
| `~/quant_arena_rooms/<考题>/<考场>/` | 考场：一次运行的工作目录 |
| `~/quant_arena_results/<考题>/<考场>/` | 冻结的考场快照和终审结果 |

## 3. 一次运行的操作步骤

一次运行是：一个 AI 工具、一个模型、一道考题、一个运行编号。每个参赛模型每道考题运行 2 次。

**第 1 步：创建考场。**

```bash
uv run arena room create crypto_cta_v1 --tool claude-code --model 模型编号 --effort high --run 1
```

命令打印考场的路径、考场的名称和启动提示词。

**第 2 步：在 AI 工具里打开考场文件夹。**

> **会话的工作文件夹必须是考场目录。** 不要在这个仓库的文件夹里新开会话。
> 如果工作文件夹不是考场，参赛模型会读到平台的文件，这次运行会得到 `🚨 越界嫌疑` 标签。

在工具里做两项设置：

- 工具不用逐条批准就能运行命令和写文件。
- 工具不能联网。

**第 3 步：开始计时。**

```bash
uv run arena room start 考场名称
```

**第 4 步：粘贴启动提示词。** 提示词的原文在 [room_template/START_PROMPT.md](room_template/START_PROMPT.md)。请从文件里复制，不要从终端的输出里复制。

**第 5 步：等待。** 全程不要干预。如果参赛模型提问，只回答“请自己决定”。

**第 6 步：冻结。** AI 工具停止后运行：

```bash
uv run arena room freeze 考场名称
```

- 如果订阅额度用完导致运行中断，加上 `--interrupted`。
- 平台自动查找 Claude Code 和 Codex 的本地会话日志。如果它找不到，用 `--session-log 文件` 给出日志。
- 冻结之后，考场不能再冻结一次。

**第 7 步：终审。**

```bash
uv run arena evaluate crypto_cta_v1
```

终审对每个新冻结的考场运行一次。它同时终审三条基准。加上 `--force` 可以重新终审。

**第 8 步：看榜单。**

```bash
uv run arena board
```

## 4. 命令一览

| 命令 | 作用 |
|---|---|
| `arena data download <考题>` | 下载、校验并转换数据 |
| `arena data verify <考题>` | 重新计算全部哈希，并和清单比较 |
| `arena room create <考题> --tool --model --effort --run` | 创建考场 |
| `arena room start <考场>` | 开始计时 |
| `arena room status <考场>` | 显示登记信息和剩余时间 |
| `arena room freeze <考场>` | 冻结考场并扫描 |
| `arena evaluate <考题>` | 终审 |
| `arena board` | 启动榜单页面 |
| `arena backtest`、`arena check` | 参赛模型在考场里通过 `./arena` 使用的两个命令 |

## 5. 结果文件

每次运行的结果在 `~/quant_arena_results/<考题>/<考场>/`。

| 文件 | 内容 |
|---|---|
| `run.json` | 登记信息、你的声明、时间、标签、扫描结果、遥测 |
| `metrics.json` | 三段的指标、总分、得分明细和审计指标 |
| `segments/<分段>/` | 训练段、验证段和样本外三段的净值、持仓和成交 |
| `tearsheet.html` | NautilusTrader 为样本外段生成的报告 |
| `session_log/` | AI 工具的会话日志副本（如果有） |
| `room/` | 冻结的考场快照 |

## 6. 标签

平台不否决任何运行。它计算真实的分数并打标签。

- **⚠️ 提示**：分数有效，但是你读分数时要知道这个情况。
- **🚨 违规嫌疑**：分数有可能无效。榜单默认隐藏这些运行。

全部标签和条件在 [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md) 的第 8.3 节。

## 7. 等效成本

订阅登录没有逐次的账单。榜单上的成本是 Token 数量乘以公开目录价。

价目表在 [models.yaml](models.yaml)。请填入你使用的模型的价格。没有价格的模型，成本显示为空。

## 8. 隔离的限制

平台不能强制隔离。它依靠三层措施：

1. 样本外数据不在考场目录之下，平台不告诉参赛模型它的位置。
2. 你在 AI 工具里关闭联网。平台不能验证这一点。
3. 冻结时，平台扫描考场文件和会话日志里的越界痕迹。

策略代码和平台在同一个 Python 进程里运行。所以一个故意绕过规则的策略有可能读到它不该读的数据。扫描的目的是发现这种行为，不是阻止它。

## 9. 开发

```bash
uv run pytest
```

`tests/golden/` 里的黄金用例固定了引擎的执行规则。升级 NautilusTrader 的版本之后，必须重新运行它们。

## 10. 许可

三份提示词文件改写自 `frank-quant/ai-trading-videos`（MIT 许可）。声明在 [NOTICE](NOTICE) 里。
