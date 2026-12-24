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

- 考场的名称由工具、模型编号、档位和运行编号组成，例如 `claude-code-fable-5.2-high__run1`。
- 平台默认记录“这个工具不能联网”。如果这次运行的工具能联网，加上 `--offline no`。这是你的声明，平台不能验证它。

**第 2 步：在 AI 工具里打开考场文件夹。**

> **会话的工作文件夹必须是考场目录。** 不要在这个仓库的文件夹里新开会话。
> 如果工作文件夹不是考场，参赛模型会读到平台的文件，这次运行会得到 `🚨 越界嫌疑` 标签。

在工具里做两项设置：

- 工具不用逐条批准就能运行命令和写文件。
- 工具不能联网。

每个考场里有三份平台写的工具设置文件：`.claude/settings.json`、`.codex/config.toml` 和 `.gemini/settings.json`。它们关闭各个工具的网页搜索和网页读取功能。请注意它们的限制：

- 它们不能阻止 shell 命令联网。冻结时的扫描负责发现这种行为。
- Codex 和 Gemini CLI 只在你信任这个文件夹之后才读取它们。
- Codex 和 Gemini 的两份文件是按官方文档写的，还没有在真实的运行里验证过。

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

终审的每次回测最多 20 分钟。超过时，平台按“策略不能运行”处理，并尝试更早的快照。这个上限写在考题文件的 `budget.evaluate_backtest_minutes` 里。

**第 8 步：看榜单。**

```bash
uv run arena board
```

## 4. 命令一览

| 命令 | 作用 |
|---|---|
| `arena data download <考题>` | 下载、校验并转换数据 |
| `arena data verify <考题>` | 重新计算全部哈希，并和清单比较 |
| `arena room create <考题> --tool --model --effort --run` | 创建考场。可选：`--offline no` |
| `arena room start <考场>` | 开始计时 |
| `arena room status <考场>` | 显示登记信息和剩余时间 |
| `arena room freeze <考场>` | 冻结考场并扫描。可选：`--interrupted`、`--session-log 文件` |
| `arena evaluate <考题>` | 终审。可选：`--run 考场`、`--force`、`--no-baselines` |
| `arena board` | 启动榜单页面。可选：`--port 端口`、`--headless` |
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

价目表在 [models.yaml](models.yaml)。它包含 Claude、GPT、Gemini 和 DeepSeek 在 2026-12-24 的公开目录价。没有价格的模型，成本显示为空。

价格会变化。例如 Gemini 的两个 Flash 模型从 2027-01-01 起涨价。请在正式评测前核对你使用的那几行。

价目表的规则：

- 表的键是模型编号。会话日志里的模型编号等于某个键，或者以这个键加 `-` 开头时，这个键适用。
- 每行有四个价格：输入、缓存读取、缓存写入和输出。单位是每百万 Token 的美元价格。
- Claude 的行还有 `cache_write_1h`。它是生命周期为 1 小时的缓存写入的价格。Claude Code 使用这种写入。
- 有分档价格的模型用低档的价格。文件里的注释写明了高档的价格。

## 8. 隔离的限制

平台不能强制隔离。它依靠三层措施：

1. 样本外数据不在考场目录之下，平台不告诉参赛模型它的位置。
2. 考场里的工具设置文件关闭网页搜索和网页读取。你在 AI 工具里关闭其余的联网途径。平台不能验证你的设置。
3. 冻结时，平台扫描考场文件和会话日志里的越界痕迹。它也报告被改动的工具设置文件。

策略代码和平台在同一个 Python 进程里运行。所以一个故意绕过规则的策略有可能读到它不该读的数据。扫描的目的是发现这种行为，不是阻止它。

## 9. 考题文件里的参数

每道考题是 `challenges/` 里的一个 YAML 文件。平台的代码里没有写死的日期和限制。

| 参数 | 含义 | 现在的值 |
|---|---|---|
| `periods.train`、`periods.valid`、`periods.test` | 训练段、验证段和样本外段的起止日期 | 见文件 |
| `data.start` | 数据的开始日期。它包含预热数据 | 2021-06-15 |
| `rules.cost_bps` | 每侧的交易成本 | 6 bps |
| `rules.max_weight`、`rules.max_leverage` | 单个标的的权重上限和总杠杆上限 | 0.25 和 2.0 |
| `budget.minutes` | 一次运行的时间预算 | 60 分钟 |
| `budget.runs_per_model` | 每个参赛模型的运行次数 | 2 |
| `budget.evaluate_backtest_minutes` | 终审里每次回测的时间上限 | 20 分钟 |
| `scan.date_literal_threshold` | 策略里的日期常量晚于这个日期时，平台打标签 | 2025-07-01 |

修改分段日期或 `data.start` 之后，按下面的顺序操作：

1. 把考题文件里的 `fingerprint_dev` 和 `fingerprint_sealed` 改成空字符串。
2. 重新运行 `arena data download <考题>`。
3. 把命令打印的两个新指纹写回考题文件。

修改任何参数之后，以前的结果和新的结果不能直接比较。

## 10. 开发

```bash
uv run pytest
```

`tests/golden/` 里的黄金用例固定了引擎的执行规则。升级 NautilusTrader 的版本之后，必须重新运行它们。

## 11. 许可

三份提示词文件改写自 `frank-quant/ai-trading-videos`（MIT 许可）。声明在 [NOTICE](NOTICE) 里。
