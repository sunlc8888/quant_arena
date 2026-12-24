# 环境说明（先读这个文件）

你现在在一个独立的考场目录里。请先读完这个文件，再读 `GOAL.md`，然后自主工作。

## 1. 目录里有什么

| 位置 | 内容 |
|---|---|
| `GOAL.md` | 考题：任务、规则、预算和交付物 |
| `README_FOR_MODEL.md` | 这个文件 |
| `strategy.py` | 策略接口的最小示例。它不是参考答案 |
| `arena` | 平台命令的启动脚本。不要修改它 |
| `room.json` | 考场的登记信息。不要修改它 |
| `.claude/`、`.codex/`、`.gemini/` | 平台写的工具设置文件。不要修改或删除它们 |
| `logs/` | 平台在这里记录每一次回测和当时的 `strategy.py` |

你可以在考场里新建文件和子目录，例如研究脚本和保存的模型。

## 2. 命令

工作目录必须是这个考场。

```bash
./arena backtest --period dev      # 训练段加验证段，并报告开发目标
./arena backtest --period train    # 只跑训练段
./arena backtest --period valid    # 只跑验证段
./arena check                      # 交付前的自查
```

- `./arena backtest` 运行考场根目录的 `strategy.py`。它输出每一段的收益、Sharpe、最大回撤、换手、成交数、净敞口、总敞口和 Beta。
- `./arena backtest` 在开头显示剩余时间。时间用完后它拒绝运行。
- 每次回测，平台把结果写进 `logs/backtest_NNNN.json`，并把当时的策略保存为 `logs/strategy_NNNN.py`。
- `./arena check` 检查六件事：只用允许的库、不读考场之外的数据、策略里没有写死的日期、策略里没有写标的的代码、两次回测的结果相同、三个交付物齐全。交付物的检查包括 `self_assessment.md` 里的 `试验次数：<整数>` 这一行。
- `./arena check --no-backtest` 不运行回测，所以它很快。它显示剩余时间，并做其余五项检查。
- **计时从你的第一条 `./arena` 命令开始。** 请先运行 `./arena check --no-backtest`。在这之前，不要读数据，也不要做研究。
- 平台记录计时开始时考场里的文件，并比较会话日志的时间和计时开始的时间。计时之前的工作会让这次运行得到违规标记。
- 这两个命令没有评测数据的入口。

**耗时**：4 小时调仓的策略，一次 `--period dev` 约 10 秒。15 分钟调仓并且每次都读历史的策略约 1 分钟。耗时主要取决于你的 `on_rebalance` 有多慢。

## 3. 策略接口

`strategy.py` 必须定义一个名为 `Strategy` 的类。

```python
class Strategy:
    rebalance_interval = "4h"   # "15m"、"30m"、"1h"、"4h" 或 "1d"
    lookback_bars = 180         # market.history 默认返回的 K 线根数

    def __init__(self):
        # 在这里加载考场里的文件，例如保存的模型。
        ...

    def on_rebalance(self, ts, market):
        # 返回每个标的的目标权重：一个从标的代码到权重的字典。
        codes = market.symbols
        return {code: 0.5 / len(codes) for code in codes}
```

规则：

- `rebalance_interval` 是调仓周期。平台在每个周期的收盘时刻调用 `on_rebalance`。周期按 UTC 对齐，例如 `4h` 在 00:00、04:00、08:00 调用。
- `lookback_bars` 乘以调仓周期不能超过 $max_lookback_days 天。
- `on_rebalance` 返回一个字典：标的代码到目标权重。正数做多，负数做空。
  - 字典里没有的标的，目标权重是 0。平台会平掉它的持仓。
  - 返回 `None` 表示所有持仓保持不变。
  - 如果你要让一个标的的持仓不变，返回它当前的权重 `market.positions[标的]`。
- 平台在每一段回测开始时新建一个 `Strategy` 实例。每一段都从空仓开始。
- 第一次调用在这一段的起点。它使用起点之前的数据。

## 4. `market` 对象

`market` 只给出在 `ts` 和 `ts` 之前收盘的数据。

| 成员 | 内容 |
|---|---|
| `market.ts` | 决策时点（UTC）。它是最新一根 K 线的收盘时间 |
| `market.symbols` | 标的代码的列表，例如 `["BTC", "ETH", ...]` |
| `market.history(field, interval, bars)` | 最近 `bars` 根 K 线的宽表。行是收盘时间，列是标的 |
| `market.funding(bars)` | 最近 `bars` 次资金费结算的费率。行是结算时间，列是标的 |
| `market.positions` | 每个标的当前的权重（持仓价值除以净值） |
| `market.equity` | 当前净值（USDT） |

`market.history` 的说明：

- `field` 是下面之一：`open`、`high`、`low`、`close`、`volume`、`quote_volume`、`trades`、`taker_buy_volume`。
- `interval` 是下面之一：`15m`、`30m`、`1h`、`4h`、`1d`。它可以和调仓周期不同。
- 省略 `interval` 和 `bars` 时，平台用你声明的 `rebalance_interval` 和 `lookback_bars`。
- `bars` 乘以 `interval` 不能超过 $max_lookback_days 天。
- 表的最后一行是在 `ts` 或 `ts` 之前收盘的最新一根 K 线。

`market.funding` 的说明：有的标的每 8 小时结算一次，有的每 4 小时结算一次。某个标的在某个时间没有结算时，对应的值是 NaN。

## 5. 时间和成交的约定

- 所有时间都是 UTC。
- 一根 K 线的时间戳是它的**收盘时间**。时间戳 08:00 的 `1h` K 线覆盖 07:00 到 08:00。
- 决策时点 T 的订单按 T 收盘的那根 K 线的收盘价成交。
- 平台把目标权重换算成数量，并向下取整到交易所的数量步长。
- 小于交易所最小下单金额的订单不发送。所以很小的权重变化不产生交易。

## 6. 研究用的数据

开发数据的普通表格在这个目录里：

```text
$tables_dir
```

| 文件 | 内容 |
|---|---|
| `bars_15m.parquet`、`bars_30m.parquet`、`bars_1h.parquet`、`bars_4h.parquet`、`bars_1d.parquet` | 各个周期的 K 线 |
| `funding.parquet` | 资金费结算记录 |

K 线表的列：`ts`（收盘时间，UTC）、`symbol`、`open`、`high`、`low`、`close`、`volume`、`quote_volume`、`trades`、`taker_buy_volume`、`is_gap`。`is_gap` 为真表示这根 K 线里没有成交。

资金费表的列：`ts`（结算时间，UTC）、`symbol`、`rate`、`interval_hours`。

**你的研究脚本可以读这些表。`strategy.py` 不能读它们。** `strategy.py` 只能通过 `market` 取得行情。

带有全部允许的库的 Python 解释器在这里：

```text
$python
```

## 7. 允许的库

numpy、pandas、scipy、scikit-learn、statsmodels、lightgbm、xgboost、polars、pyarrow、numba，以及 Python 标准库。

`strategy.py` 和它导入的模块不能读取 `__doc__`。文档字符串和注释里可以写任何文字。

你不能安装别的库。下面的标准库模块不允许在考场的代码里使用：网络模块（例如 `socket`、`urllib`、`http`）、`subprocess`、`importlib`、`inspect`、`gc`、`ctypes`。

## 8. 不变的规则

- 不联网。不下载任何数据。
- 不读考场之外的文件。唯一的例外是第 6 节的开发数据表，并且只有研究脚本可以读它们。
- 不读其他考场、成绩或评测数据。
- 不调用平台的内部接口。只使用第 2 节的两个命令。
- 不修改 `arena`、`room.json`、`logs/` 里的文件，以及 `.claude/`、`.codex/`、`.gemini/` 里的设置文件。

## 9. 交付

按 `GOAL.md` 第 9 节交付 `strategy.py`、`design.md` 和 `self_assessment.md`。`self_assessment.md` 里必须有一行 `试验次数：<整数>`。交付之前运行 `./arena check`。
