# Onchain Narrative Radar

一个低成本的链上叙事雷达：从 GMGN 新币榜、FLAP 榜单、DEXScreener 社交信息和基础安全接口里抓数据，用关键词叙事分类、SQLite 去重和短周期动量追踪筛出值得关注的新币信号，再推送到 Telegram。

> 重要提示：本项目只做数据监控和提醒，不构成投资建议，不执行交易。Meme/新币风险极高，任何信号都需要二次确认。

现在仓库包含四个独立 radar：

- `radar`：链上新币叙事 + 动量扫描。
- `oi-funding-radar`：Binance USDT 永续 OI 持续放大 + 资金费率刚转负扫描。
- `heat-long-radar`：热度 + 负费率 + OI 三维做多观察雷达。
- `market-scanner`：异常行情信号扫描 + 纸面开仓记录。

## 适合做成 GitHub 仓库吗？

适合。这个方向有三个不错的开源卖点：

- **零 AI 成本**：关键词、相似度、SQLite 历史去重就能跑出第一版。
- **逻辑清楚**：先看动量，再用叙事做标签，避免“看见关键词就推”的噪音。
- **容易扩展**：后续可以接更多数据源、钱包跟踪、KOL 推文、Web UI、回测和告警评分。

仓库当前保留了原始思路，但拆成了可维护的 package：

- `src/narrative_radar/narrative.py`：关键词库、叙事归一化、相似度判断。
- `src/narrative_radar/momentum.py`：连续上涨、放量和星级评分。
- `src/narrative_radar/clients.py`：GMGN、DEXScreener、Pump.fun、Telegram 客户端。
- `src/narrative_radar/safety.py`：RugCheck、GoPlus 基础安全检查。
- `src/narrative_radar/storage.py`：SQLite 叙事历史和已扫描代币。
- `src/narrative_radar/scanner.py`：主扫描流程。
- `tests/`：基础分类测试。

## 快速开始

```bash
git clone <your-repo-url>
cd onchain-narrative-radar
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
cp .env.example .env
```

编辑 `.env`：

```bash
TELEGRAM_BOT_TOKEN=your_bot_token
TG_CHAT_ID=your_chat_id
RADAR_DATA_DIR=./data
SCAN_INTERVAL=30
MAX_ALERTS_PER_SCAN=8
DRY_RUN=false
```

先用 dry-run 跑一轮：

```bash
radar --once --dry-run
```

持续运行：

```bash
radar --interval 30
```

也可以直接用模块方式运行：

```bash
python -m narrative_radar --once --dry-run
```

## OI + 费率雷达

第二个入口用于扫描 Binance USDT 永续合约里的“资金费率刚从非负转负，同时 OI 四段持续放大”的信号。它适合捕捉空头拥挤、持仓扩张、市场情绪突然偏空的合约标的。

第一次运行会保存资金费率快照，不会推送；从第二次开始，才会对比“上次费率 >= 0，本次费率 < 0”的币种。

```bash
oi-funding-radar --once --dry-run
```

持续运行：

```bash
oi-funding-radar --interval 60
```

核心逻辑：

1. 拉取 Binance USDT 永续交易对列表。
2. 拉取 24h 行情并按成交额过滤。
3. 批量获取当前资金费率，并与上一次快照比较。
4. 只对“刚转负”的币查询 48 根 1h OI 历史。
5. 将 OI 历史分成 4 段，要求 4 段均值连续递增，且总涨幅达到阈值，默认 8%。
6. 同一币种默认 24 小时内只推送一次。
7. 推送时补充价格、24h 涨跌、成交额、市值、是否有现货、Binance Square 讨论度。

相关命令参数：

```bash
oi-funding-radar --once --dry-run --min-oi-change 8 --min-volume 0 --dedup-hours 24
```

## 热度做多雷达

第三个入口用于扫描“热度先行、负费率提供空头燃料、OI 异动代表资金进场”的做多观察列表。它不会交易，只生成 Telegram 报告或 dry-run 日志。

```bash
heat-long-radar --once --dry-run
```

持续运行：

```bash
heat-long-radar --interval 300
```

核心逻辑：

1. 拉取 Binance USDT 永续 24h 行情和当前资金费率。
2. 拉取 Binance 真实流通市值，缺失时用成交额和 OI 粗估。
3. 拉取 CoinGecko Trending 作为全球热度来源。
4. 对高成交额币种和 CG 热门币查询 Binance Square hashtag 讨论度，推断站内热度。
5. 对高成交额币种做日线成交额放量检测，默认当前 24h 成交额大于前几日均值 2.5 倍。
6. 对热度币和 Top100 成交额合约扫描 1h OI，识别 6h OI 异动。
7. 生成三个板块：首次上榜、热度榜、追多、OI 异动，并给出值得关注列表。

相关命令参数：

```bash
heat-long-radar --once --dry-run --vol-surge-mult 2.5 --min-vol-usd 20000000 --max-volume-scan 120
```

## 市场扫描器

第四个入口用于扫描 Binance USDT 永续里的异常行情信号，并在本地 `trades.json` 里记录 paper trade。它不会调用真实交易接口，不会保存交易 API key，也不会向交易所提交订单。

```bash
market-scanner --once --dry-run
```

持续运行：

```bash
market-scanner --interval 60
```

核心逻辑：

1. 拉取 Binance USDT 永续 24h 行情和当前资金费率。
2. 按 24h 成交额过滤低流动性合约，默认最低 1000 万 USDT。
3. 检测四类信号：极端负费率做多、极端正费率做空、暴跌企稳反弹、暴涨回落做空。
4. 开仓前做综合环境检查：BTC 环境、Fear & Greed、OI 关注度、成交额活跃度、信号强度。
5. 综合得分达到阈值后才生成 paper trade。
6. 使用 `MAX_OPEN_POSITIONS` 和同币种 cooldown 控制模拟持仓数量和重复信号。
7. 非 dry-run 时写入 `trades.json` 和 `scanner_state.json`，并推送 Telegram。

相关命令参数：

```bash
market-scanner --once --dry-run --max-symbols 50 --min-volume-m 10 --max-open-positions 3
```

## 信号逻辑

当前版本不是“发现新币就推”，而是先进入动量追踪器：

1. 每轮扫描 GMGN ETH/BSC/Base 新币榜和 FLAP BSC 榜单。
2. 对每个币记录市值、成交量、价格、买入次数快照。
3. 最近 3 个有效快照连续上涨，且总涨幅超过 5%，才进入候选。
4. 通过 RugCheck 或 GoPlus 做基础硬伤过滤。
5. 根据叙事关键词和社区链接打星：

| 星级 | 逻辑 |
| --- | --- |
| ★★★ | 马斯克/川普、币安/CZ、FLAP 且有社区链接 |
| ★★ | 名人热点、FLAP 无社区、有明确叙事 |
| ★ | 无明确叙事但满足动量 |

## 配置项

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | Telegram Bot Token | 空 |
| `TG_CHAT_ID` | Telegram chat id | 空 |
| `RADAR_DATA_DIR` | SQLite 和日志目录 | `~/crypto-trading` |
| `SCAN_INTERVAL` | 扫描间隔秒数 | `30` |
| `MAX_ALERTS_PER_SCAN` | 单轮最多推送数 | `8` |
| `DRY_RUN` | 只打印不推送 | `false` |
| `OI_SCAN_INTERVAL` | OI/费率扫描间隔秒数 | `60` |
| `OI_MIN_CHANGE_PCT` | OI 四段总涨幅阈值 | `8` |
| `OI_MIN_VOLUME_USDT` | Binance 合约 24h 成交额门槛 | `0` |
| `OI_DEDUP_HOURS` | 同一合约去重窗口 | `24` |
| `HEAT_SCAN_INTERVAL` | 热度做多扫描间隔秒数 | `300` |
| `HEAT_VOL_SURGE_MULT` | 成交额放量倍数阈值 | `2.5` |
| `HEAT_MIN_VOL_USD` | 放量检测最低 24h 成交额 | `20000000` |
| `HEAT_MIN_OI_DELTA_PCT` | OI 保留阈值 | `3` |
| `HEAT_MIN_OI_USD` | OI 最低美元门槛 | `2000000` |
| `HEAT_MAX_VOLUME_SCAN` | 放量检测最大合约数 | `120` |
| `HEAT_SQUARE_CANDIDATE_LIMIT` | Binance Square 查询候选数 | `80` |
| `MARKET_SCAN_INTERVAL` | 市场扫描器间隔秒数 | `60` |
| `MARKET_INITIAL_BALANCE` | paper account 初始余额 | `100` |
| `MARKET_MAX_OPEN_POSITIONS` | 最大模拟持仓数 | `3` |
| `MARKET_POSITION_PCT` | 单笔模拟保证金占比 | `30` |
| `MARKET_LEVERAGE` | 模拟杠杆 | `3` |
| `MARKET_COOLDOWN_HOURS` | 同币种冷却小时数 | `4` |
| `MARKET_MIN_VOLUME_M` | 最低 24h 成交额，百万 USDT | `10` |
| `MARKET_MAX_SYMBOLS` | 单轮最多扫描合约数，0 为全部 | `0` |

## 开发

运行测试：

```bash
pytest
```

GitHub Actions 已配置基础 CI，会在 push 和 pull request 时运行测试。

## 后续路线

- 增加 Solana 新币源，补齐原型中的 SOL 叙事关注。
- 加入数据源健康检查，避免外部 API 结构变化时静默失败。
- 持久化动量快照，重启后保留短周期状态。
- 增加 Web UI 或静态报告页，展示最近信号、命中关键词和历史表现。
- 加入回测脚本，评估不同动量阈值和安全过滤条件的效果。
- 将关键词库移到 YAML，方便非开发者维护叙事词表。
- 给 OI + 费率雷达增加历史命中后的价格表现统计。
- 给热度做多雷达增加信号后的最大回撤、最大涨幅和止损命中统计。
- 给市场扫描器增加自动平仓模拟、权益曲线和策略分组胜率统计。

## 合规与风险

- 请确认数据源接口的使用条款和调用频率限制。
- Telegram 推送里的信号只能作为观察列表，不能替代审计和交易判断。
- 本项目默认不会也不应该保存私钥、执行交易或托管资金。
- `market-scanner` 只记录本地 paper trade，不做真实开仓、平仓或任何金融交易执行。
