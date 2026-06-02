"""
基金每日涨跌监控脚本 (Windows GBK 兼容版)
用法: python fund_monitor.py
     python fund_monitor.py --history    # 查看历史记录
     python fund_monitor.py --report     # 生成汇总报告

数据来源: 天天基金网 (EastMoney)
"""

import requests
import json
import csv
import os
import sys
import time
import re
from datetime import datetime, timedelta
from pathlib import Path

# Windows GBK 编码兼容: 替换不支持的字符
_EMOJI_MAP = {
    "📊": "[图表]", "📈": "[走势]", "🔍": "[搜索]", "📥": "[下载]",
    "✅": "[OK]", "⚠": "[警告]", "🟢": "[涨]", "🔴": "[跌]",
    "💰": "[收益]", "📅": "[日期]", "⏱": "[时间]", "💡": "[提示]",
    "🏦": "[基金]", "📉": "[跌]", "📋": "[列表]", "📝": "[记录]",
    "📂": "[文件夹]", "🔗": "[链接]", "📞": "[联系]", "📧": "[邮件]",
}

# Windows GBK 编码兼容: 替换不支持的字符
_EMOJI_MAP = {
    "📊": "[图表]", "📈": "[走势]", "🔍": "[搜索]", "📥": "[下载]",
    "✅": "[OK]", "⚠": "[警告]", "🟢": "[涨]", "🔴": "[跌]",
    "💰": "[收益]", "📅": "[日期]", "⏱": "[时间]", "💡": "[提示]",
    "🏦": "[基金]", "📉": "[跌]", "📋": "[列表]", "📝": "[记录]",
    "📂": "[文件夹]", "🔗": "[链接]", "📞": "[联系]", "📧": "[邮件]",
}

def println(text):
    """安全打印，过滤 GBK 不支持的字符，然后换行"""
    try:
        encoded = text.encode("gbk", errors="replace")
        sys.stdout.write(encoded.decode("gbk") + "\n")
    except:
        clean = ""
        for ch in text:
            try:
                ch.encode("gbk")
                clean += ch
            except UnicodeEncodeError:
                clean += _EMOJI_MAP.get(ch, "")
        sys.stdout.write(clean + "\n")
    sys.stdout.flush()

# ===================== 配置区 =====================

# 要监控的基金代码列表 (可扩展)
FUND_CODES = [
    "017560",  # 你的自选基金
    # 在这里加更多基金代码，如:
    # "000001",  # 示例
]

# 数据文件路径
DATA_DIR = Path(__file__).parent / "fund_data"
HISTORY_FILE = DATA_DIR / "fund_history.csv"
REPORT_FILE = DATA_DIR / "fund_report.txt"

# 请求头 (模拟浏览器)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://fund.eastmoney.com/",
}

# ===================== 核心函数 =====================

def ensure_data_dir():
    """确保数据目录存在"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)


def fetch_fund_info(fund_code):
    """获取基金基本信息 (名称、类型、经理等)"""
    url = f"https://fund.eastmoney.com/pingzhongdata/{fund_code}.js"
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        r.encoding = "utf-8"
        text = r.text

        # 从js中提取基金名称
        name = ""
        for line in text.split("\n"):
            if "fS_name" in line:
                import re
                match = re.search(r'fS_name\s*=\s*"([^"]+)"', line)
                if match:
                    name = match.group(1)
                    break
            if "fS_code" in line and not name:
                match = re.search(r'fS_code\s*=\s*"([^"]+)"', line)
                if match:
                    code_found = match.group(1)

        return {"code": fund_code, "name": name or f"基金{fund_code}"}
    except Exception as e:
        return {"code": fund_code, "name": f"基金{fund_code}", "error": str(e)}


def fetch_history_nav(fund_code, page_size=60):
    """获取历史净值数据

    返回: [{"date": "2024-01-01", "nav": 1.2345, "accNav": 1.5678, "dailyChange": 0.12}, ...]
    """
    url = (
        f"https://api.fund.eastmoney.com/f10/lsjz"
        f"?callback=jQuery&fundCode={fund_code}&pageIndex=1&pageSize={page_size}"
    )
    try:
        r = requests.get(url, headers=HEADERS, timeout=15)
        r.encoding = "utf-8"
        text = r.text

        # 提取 JSON (去掉 callback 包裹)
        start = text.find("(")
        end = text.rfind(")")
        if start >= 0 and end > start:
            json_str = text[start + 1 : end]
            data = json.loads(json_str)
        else:
            # 尝试直接解析
            data = json.loads(text)

        records = data.get("Data", {}).get("LSJZList", [])
        results = []
        for rec in records:
            nav_str = rec.get("DWJZ", "")
            acc_nav_str = rec.get("LJJZ", "")
            daily_change_str = rec.get("JZZZL", "")

            # 处理可能为空的字段
            nav = float(nav_str) if nav_str else 0
            acc_nav = float(acc_nav_str) if acc_nav_str else 0
            daily_change = float(daily_change_str) if daily_change_str else None

            results.append({
                "date": rec.get("FSRQ", ""),
                "nav": nav,
                "accNav": acc_nav,
                "dailyChange": daily_change,  # 涨跌幅 (%)
            })

        return results
    except Exception as e:
        println(f"  ⚠ 获取基金 {fund_code} 净值失败: {e}")
        return []


def fetch_realtime_nav(fund_code):
    """获取实时估值 (交易时段有效)"""
    url = f"https://fundgz.1234567.com.cn/js/{fund_code}.js"
    try:
        r = requests.get(url, headers=HEADERS, timeout=10)
        r.encoding = "utf-8"
        text = r.text
        start = text.index("{")
        end = text.rindex("}")
        data = json.loads(text[start : end + 1])
        return {
            "fundCode": data.get("fundcode", ""),
            "fundName": data.get("name", ""),
            "estimatedNav": float(data.get("gsz", 0)),        # 实时估值
            "estimatedChange": float(data.get("gszzl", 0)),   # 实时涨跌幅 (%)
            "lastNav": float(data.get("dwjz", 0)),            # 昨日净值
            "updateTime": data.get("gztime", ""),             # 更新时间
        }
    except Exception as e:
        return None


def read_history():
    """读取本地历史记录"""
    records = []
    if HISTORY_FILE.exists():
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                records.append(row)
    return records


def save_to_history(records):
    """追加新的监控记录到 CSV"""
    ensure_data_dir()

    fieldnames = ["date", "fund_code", "fund_name", "nav", "daily_change", "acc_nav"]
    existing = read_history()
    existing_keys = {(r["date"], r["fund_code"]) for r in existing}

    # 只追加不重复的记录
    new_records = [r for r in records if (r["date"], r["fund_code"]) not in existing_keys]
    if not new_records:
        return False

    with open(HISTORY_FILE, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if not existing:
            writer.writeheader()
        writer.writerows(new_records)

    println(f"  ✅ 已保存 {len(new_records)} 条新记录到 {HISTORY_FILE}")
    return True


def print_daily_report(fund_data_map):
    """打印今日监控报告"""
    today = datetime.now().strftime("%Y-%m-%d")
    now = datetime.now().strftime("%H:%M:%S")

    println("\n" + "=" * 60)
    println(f" 📊 基金监控日报 — {today} {now}")
    println("=" * 60)

    for code, info in fund_data_map.items():
        name = info.get("name", code)
        history = info.get("history", [])
        realtime = info.get("realtime")

        println(f"\n 🏦 {name} ({code})")

        if realtime and realtime["estimatedChange"] is not None:
            chg = realtime["estimatedChange"]
            sign = "+" if chg >= 0 else ""
            println(f"    【实时估值】 {realtime['estimatedNav']:.4f}  ({sign}{chg:.2f}%)")
            println(f"      ⏱ 更新时间: {realtime['updateTime']}")

        if history:
            latest = history[0]
            chg = latest["dailyChange"]
            if chg is not None:
                sign = "+" if chg >= 0 else ""
                emoji = "🟢" if chg >= 0 else "🔴"
                println(f"    【昨日净值】 {latest['nav']:.4f}  {emoji} {sign}{chg:.2f}%  ({latest['date']})")

            # 近一周涨跌幅
            if len(history) >= 5:
                week_ago = history[min(4, len(history) - 1)]
                if week_ago["nav"] and history[0]["nav"]:
                    weekly_chg = (history[0]["nav"] - week_ago["nav"]) / week_ago["nav"] * 100
                    ws = "+" if weekly_chg >= 0 else ""
                    println(f"    📅 近5日: {ws}{weekly_chg:.2f}%")

            # 近一月涨跌幅
            if len(history) >= 20:
                month_ago = history[min(19, len(history) - 1)]
                if month_ago["nav"] and history[0]["nav"]:
                    monthly_chg = (history[0]["nav"] - month_ago["nav"]) / month_ago["nav"] * 100
                    ms = "+" if monthly_chg >= 0 else ""
                    println(f"    📅 近20日: {ms}{monthly_chg:.2f}%")

    println("\n" + "=" * 60)
    println(f" 💡 数据来源: 天天基金网 (eastmoney.com)")
    println(f"   记录文件: {HISTORY_FILE}")
    println("=" * 60 + "\n")


def print_history_summary():
    """打印历史持仓汇总"""
    records = read_history()
    if not records:
        println("暂无历史记录。先运行 python fund_monitor.py 收集数据。")
        return

    println("\n" + "=" * 70)
    println(" 📈 基金历史监控汇总")
    println("=" * 70)

    # 按基金代码分组
    from collections import defaultdict
    groups = defaultdict(list)
    for r in records:
        groups[r["fund_code"]].append(r)

    for code, items in groups.items():
        name = items[0].get("fund_name", code)
        items.sort(key=lambda x: x["date"])

        println(f"\n 🏦 {name} ({code})")
        println(f"    {'日期':<12} {'净值':<10} {'涨跌幅':<10} {'累计净值':<10}")
        println(f"    {'-'*42}")
        for item in items[-30:]:  # 最近30条
            chg = item.get("daily_change", "")
            if chg:
                try:
                    fchg = float(chg)
                    chg_str = f"{fchg:+.2f}%"
                except ValueError:
                    chg_str = chg
            else:
                chg_str = "-"
            println(f"    {item['date']:<12} {float(item['nav']):<10.4f} {chg_str:<10} {float(item['acc_nav']):<10.4f}")

        # 统计
        if len(items) >= 2:
            first_nav = float(items[0]["nav"])
            last_nav = float(items[-1]["nav"])
            total_chg = (last_nav - first_nav) / first_nav * 100
            sign = "+" if total_chg >= 0 else ""
            println(f"    📊 监控期间累计: {sign}{total_chg:.2f}%")

    println("=" * 70 + "\n")


# ===================== 主流程 =====================

def main():
    ensure_data_dir()

    # 检查参数
    if "--history" in sys.argv:
        print_history_summary()
        return
    if "--report" in sys.argv:
        print_history_summary()
        return

    fund_data_map = {}

    println(f"\n🔍 正在获取 {len(FUND_CODES)} 只基金数据...\n")

    for code in FUND_CODES:
        println(f"  📥 正在查询基金 {code}...")

        # 获取基本信息
        info = fetch_fund_info(code)
        println(f"    名称: {info.get('name', '未知')}")

        # 获取历史净值
        history = fetch_history_nav(code, page_size=30)
        if history:
            println(f"    获取到 {len(history)} 条净值记录")
        else:
            println(f"    ⚠ 未获取到净值数据")

        # 获取实时估值
        realtime = fetch_realtime_nav(code)
        if realtime:
            chg = realtime["estimatedChange"]
            sign = "+" if chg >= 0 else ""
            println(f"    实时估值: {realtime['estimatedNav']:.4f} ({sign}{chg:.2f}%)")
        else:
            println(f"    实时估值: 非交易时段或无数据")

        fund_data_map[code] = {
            "name": info.get("name", code),
            "history": history,
            "realtime": realtime,
        }

        time.sleep(0.5)  # 礼貌间隔

    # 保存到历史记录
    new_records = []
    for code, info in fund_data_map.items():
        for h in info.get("history", []):
            # 只保存最近30天的
            new_records.append({
                "date": h["date"],
                "fund_code": code,
                "fund_name": info["name"],
                "nav": h["nav"],
                "daily_change": h["dailyChange"] if h["dailyChange"] is not None else "",
                "acc_nav": h["accNav"],
            })
    save_to_history(new_records)

    # 打印日报
    print_daily_report(fund_data_map)


if __name__ == "__main__":
    main()
