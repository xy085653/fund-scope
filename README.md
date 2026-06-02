# fund-scope 🎯

> 基金实时监控桌面客户端 — 每日净值跟踪 / 多基金总览 / 持仓盈亏

基于 PySide6 的中文基金桌面监控工具，支持天天基金网实时数据。

## 功能

| 功能 | 说明 |
|------|------|
| **实时估值** | 交易时段显示实时净值和涨跌幅（红涨绿跌） |
| **多基金切换** | 标签式切换，支持添加任意基金代码 |
| **今日总览** | 一目了然看全所有基金今日涨跌排行 |
| **净值走势图** | matplotlib 绘制近 60 日净值曲线 |
| **区间统计** | 近 5 日 / 近 20 日涨跌幅自动计算 |
| **持仓盈亏** | 输入买入成本，自动算收益 |
| **自动刷新** | 可选 30 秒 / 1 分 / 5 分 / 手动 |
| **数据持久化** | 历史净值自动保存 CSV，持仓信息本地存储 |

## 快速开始

```bash
# 依赖
pip install PySide6 matplotlib requests

# 启动
python fund_client.py
```

## 一键添加快捷方式

```bash
start python fund_client.py
```

## 文件结构

```
fund-scope/
├── fund_client.py          # 主程序 (桌面客户端)
├── fund_monitor.py         # 命令行版监控脚本
├── schedule_fund.bat       # Windows 定时任务
├── fund_list.json          # 自选基金列表
└── fund_data/
    ├── fund_history.csv    # 历史净值数据
    └── positions.json      # 持仓数据
```

## 数据来源

[天天基金网](https://fund.eastmoney.com/) (eastmoney.com) 公开接口

## License

MIT
