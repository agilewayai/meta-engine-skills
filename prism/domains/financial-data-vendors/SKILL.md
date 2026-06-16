---
name: financial-data-vendors
description: "金融数据Vendor抽象层 — 统一多数据源（yfinance、Alpha Vantage、FRED、Polymarket）的接口，支持自动fallback和工具级vendor路由。蒸馏自 TradingAgents dataflows 架构。"
version: 1.0.0
author: SynapseOS (distilled from TradingAgents by TauricResearch)
source: "https://github.com/TauricResearch/TradingAgents"
category: financial
---

# 📊 金融数据Vendor抽象层
> **分类**: Prism 专家层 — 领域化工具 | **来源**: TradingAgents dataflows/

## 定位

在Prism专家层提供统一的金融数据访问接口。无论底层用yfinance、Alpha Vantage还是FRED，上层分析Agent调用统一的工具签名。支持vendor自动fallback和工具级精细路由。

## 从TradingAgents蒸馏的核心架构

### Vendor配置模型

```yaml
# 类别级默认vendor
data_vendors:
  core_stock_apis: yfinance            # 股票行情
  technical_indicators: yfinance       # 技术指标
  fundamental_data: yfinance           # 基本面
  news_data: yfinance                  # 新闻
  macro_data: fred                     # 宏观数据（需FRED_API_KEY）
  prediction_markets: polymarket       # 预测市场（无需key）

# 工具级覆盖（优先级高于类别级）
tool_vendors:
  get_stock_data: "yfinance,alpha_vantage"  # 主vendor + fallback链
```

### 数据源能力矩阵

| 能力 | yfinance | Alpha Vantage | FRED | Polymarket |
|------|----------|---------------|------|------------|
| 股票行情(OHLCV) | ✅ | ✅ | ❌ | ❌ |
| 技术指标(MACD/RSI) | ✅ (stockstats) | ✅ | ❌ | ❌ |
| 基本面(财报) | ✅ | ✅ | ❌ | ❌ |
| 新闻 | ✅ | ✅ | ❌ | ❌ |
| 宏观指标(GDP/CPI) | ❌ | ❌ | ✅ | ❌ |
| 预测市场 | ❌ | ❌ | ❌ | ✅ |
| 社交媒体情绪 | ❌ | ❌ | ❌ | ❌ |
| 免费额度 | 无限制(非官方) | 25次/天(免费) | 无限 | 无限 |
| API Key要求 | ❌ | ✅ | ✅ | ❌ |

### Vendor选择决策树

```
需要什么数据？
├── 股票行情/技术指标
│   ├── 有Alpha Vantage Key？→ Alpha Vantage（稳定）
│   └── 无 → yfinance（免费，但Yahoo可能限流）
├── 宏观数据(GDP/CPI/利率)
│   └── FRED（需FRED_API_KEY）
├── 预测市场定价
│   └── Polymarket（免费，直接访问）
└── 新闻
    ├── 有Alpha Vantage Key？→ Alpha Vantage News
    └── 无 → yfinance News（有限）
```

### Fallback机制

```python
# 优先用主vendor，失败时自动fallback到链上的下一个
vendor_chain = ["alpha_vantage", "yfinance"]

for vendor in vendor_chain:
    try:
        data = fetch_from(vendor, ticker, date)
        if data and is_valid(data):
            return data
    except VendorError:
        continue
raise AllVendorsFailedError(f"All vendors failed for {ticker}")
```

## 标准化工具接口

蒸馏自TradingAgents的`agent_utils.py`，以下工具接口可直接在Hermes工具层使用：

### 1. `get_stock_data(ticker, start_date, end_date)`
```json
{
  "ticker": "NVDA",
  "start_date": "2026-06-01",
  "end_date": "2026-06-10",
  "output": {
    "open": [...], "high": [...], "low": [...], "close": [...], "volume": [...]
  }
}
```

### 2. `get_indicators(ticker, date)`
```json
{
  "ticker": "NVDA",
  "date": "2026-06-10",
  "output": {
    "rsi": 45.2, "macd": -1.3, "sma_20": 203.5, "sma_50": 198.2,
    "bollinger_upper": 215.0, "bollinger_lower": 190.0
  }
}
```

### 3. `get_fundamentals(ticker)`
```json
{
  "ticker": "NVDA",
  "output": {
    "pe_ratio": 30.69, "eps": 6.53, "market_cap": "4.85T",
    "revenue_growth": "85%", "profit_margin": "55%"
  }
}
```

### 4. `get_news(ticker, date, limit=20)`
```json
{
  "ticker": "NVDA",
  "date": "2026-06-10",
  "output": [
    {"title": "...", "source": "...", "sentiment": "positive", "summary": "..."}
  ]
}
```

### 5. `get_macro_indicators()`
```json
{
  "output": {
    "cpi_yoy": 4.2, "ppi_yoy": 6.5, "fed_funds_rate": 5.50,
    "unemployment": 3.8, "gdp_growth": 2.8
  }
}
```

### 6. `get_prediction_markets(query)`
```json
{
  "query": "Fed rate cut September 2026",
  "output": {"probability": "35%", "volume": "$2.1M"}
}
```

## 使用方式

### 在Agent分析中调用

```
当分析NVDA时：
1. 调用 get_stock_data("NVDA", "2026-06-01", "2026-06-10") 获取行情
2. 调用 get_indicators("NVDA", "2026-06-10") 获取技术指标
3. 调用 get_fundamentals("NVDA") 获取估值数据
4. 调用 get_news("NVDA", "2026-06-10") 获取新闻情绪
5. 调用 get_macro_indicators() 获取宏观背景
```

### Vendor配置参考

见 [`references/vendor-config.yaml`](references/vendor-config.yaml)

## 安全注意事项

1. API Key永远存储在环境变量中，不硬编码
2. yfinance是非官方API，有随时变更/限流风险——用于非关键分析
3. Alpha Vantage免费额度有限（25次/天）——优先用于关键查询
4. FRED数据有延迟（通常1-2个月），不适合作高频分析
5. Polymarket数据是预测市场定价，不是客观概率——需交叉验证

---

*蒸馏自：TradingAgents dataflows/ | 维护者：SynapseOS*
