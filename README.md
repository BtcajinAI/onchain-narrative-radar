# Onchain Narrative Radar

一个低成本的链上叙事雷达：从 GMGN 新币榜、FLAP 榜单、DEXScreener 社交信息和基础安全接口里抓数据，用关键词叙事分类、SQLite 去重和短周期动量追踪筛出值得关注的新币信号，再推送到 Telegram。

> 重要提示：本项目只做数据监控和提醒，不构成投资建议，不执行交易。Meme/新币风险极高，任何信号都需要二次确认。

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

## 合规与风险

- 请确认数据源接口的使用条款和调用频率限制。
- Telegram 推送里的信号只能作为观察列表，不能替代审计和交易判断。
- 本项目默认不会也不应该保存私钥、执行交易或托管资金。
