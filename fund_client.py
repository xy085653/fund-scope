"""
基金实时监控桌面客户端 (PySide6 v3 - 全能版)
功能: 多基金切换 / 总览面板 / 持仓盈亏 / 可调刷新 / 区间统计

用法: python fund_client.py
"""

import sys
import requests
import json
import re
import csv
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QTableWidget, QTableWidgetItem, QHeaderView,
    QFrame, QSystemTrayIcon, QMenu,
    QGroupBox, QGridLayout, QScrollArea, QLineEdit, QComboBox,
    QDialog, QFormLayout, QDialogButtonBox, QDoubleSpinBox,
    QSizePolicy,
)
from PySide6.QtCore import Qt, QTimer, Signal, QThread, QSize
from PySide6.QtGui import QFont, QIcon, QColor, QPixmap

# ===================== matplotlib =====================

try:
    import matplotlib
    matplotlib.use('QtAgg')
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
    from matplotlib.figure import Figure
    import matplotlib.font_manager as fm
    _CN_FONT = None
    for fname in ['Microsoft YaHei', 'SimHei', 'DengXian', 'Noto Sans SC']:
        try:
            fm.findfont(fname, fallback_to_default=False)
            _CN_FONT = fname; break
        except Exception:
            continue
    if _CN_FONT:
        matplotlib.rcParams['font.family'] = _CN_FONT
        matplotlib.rcParams['axes.unicode_minus'] = False
    MATPLOTLIB_OK = True
except ImportError:
    MATPLOTLIB_OK = False

# ===================== 配置 =====================

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://fund.eastmoney.com/",
}
DATA_DIR = Path(__file__).parent / "fund_data"
HISTORY_FILE = DATA_DIR / "fund_history.csv"
CONFIG_FILE = Path(__file__).parent / "fund_list.json"
POSITION_FILE = DATA_DIR / "positions.json"

RECOMMENDED_FUNDS = [
    "017560", "161725", "003095", "001790", "270042",
    "161017", "110011", "100032", "000286", "001938",
]

COLOR_RISE = QColor("#E74C3C")
COLOR_FALL = QColor("#27AE60")
COLOR_FLAT = QColor("#7F8C8D")
COLOR_ACCENT = QColor("#6C5CE7")
COLOR_BG = "#1E1E2E"
COLOR_CARD = "#2D2D44"

# ===================== 数据获取 =====================

class FundDataFetcher(QThread):
    data_fetched = Signal(dict)
    history_fetched = Signal(str, list)
    error_occurred = Signal(str)

    def __init__(self, fund_code: str):
        super().__init__()
        self.fund_code = fund_code

    def run(self):
        try:
            info = self.fetch_fund_info()
            realtime = self.fetch_realtime()
            history = self.fetch_history()
            self.data_fetched.emit({
                "code": self.fund_code,
                "name": info.get("name", f"基金{self.fund_code}"),
                "realtime": realtime,
            })
            if history:
                self.history_fetched.emit(self.fund_code, history)
        except Exception as e:
            self.error_occurred.emit(f"{self.fund_code}: {e}")

    def fetch_fund_info(self) -> dict:
        url = f"https://fund.eastmoney.com/pingzhongdata/{self.fund_code}.js"
        r = requests.get(url, headers=HEADERS, timeout=15)
        r.encoding = "utf-8"
        name = ""
        for line in r.text.split("\n"):
            if 'fS_name' in line:
                m = re.search(r'fS_name\s*=\s*"([^"]+)"', line)
                if m: name = m.group(1); break
        return {"code": self.fund_code, "name": name or f"基金{self.fund_code}"}

    def fetch_realtime(self) -> Optional[dict]:
        url = f"https://fundgz.1234567.com.cn/js/{self.fund_code}.js"
        r = requests.get(url, headers=HEADERS, timeout=10)
        text = r.text
        s, e = text.index("{"), text.rindex("}")
        data = json.loads(text[s:e+1])
        return {
            "estimatedNav": float(data.get("gsz", 0)),
            "estimatedChange": float(data.get("gszzl", 0)),
            "lastNav": float(data.get("dwjz", 0)),
            "updateTime": data.get("gztime", ""),
        }

    def fetch_history(self, page_size: int = 60) -> list:
        url = (f"https://api.fund.eastmoney.com/f10/lsjz"
               f"?callback=jq&fundCode={self.fund_code}&pageIndex=1&pageSize={page_size}")
        r = requests.get(url, headers=HEADERS, timeout=15)
        text = r.text
        s, e = text.index("("), text.rindex(")")
        data = json.loads(text[s+1:e])
        records = data.get("Data", {}).get("LSJZList", [])
        results = []
        for rec in records:
            nav_str = rec.get("DWJZ", "")
            change_str = rec.get("JZZZL", "")
            results.append({
                "date": rec.get("FSRQ", ""),
                "nav": float(nav_str) if nav_str else 0,
                "dailyChange": float(change_str) if change_str else None,
            })
        return results


# ===================== 持仓对话框 =====================

class PositionDialog(QDialog):
    def __init__(self, parent=None, fund_code="", fund_name="", current_nav=0):
        super().__init__(parent)
        self.setWindowTitle(f"设置持仓 — {fund_name or fund_code}")
        self.setFixedSize(320, 200)
        self.setStyleSheet("""
            QDialog { background-color: #2D2D44; }
            QLabel { color: #FFFFFF; }
            QDoubleSpinBox, QSpinBox {
                background-color: #1E1E2E; color: #FFFFFF; border: 1px solid #3D3D55;
                border-radius: 4px; padding: 4px;
            }
        """)

        layout = QFormLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(20, 20, 20, 20)

        self.nav_input = QDoubleSpinBox()
        self.nav_input.setRange(0, 9999)
        self.nav_input.setDecimals(4)
        self.nav_input.setValue(current_nav if current_nav else 1.0)
        self.nav_input.setPrefix("¥ ")
        layout.addRow("买入净值:", self.nav_input)

        self.shares_input = QDoubleSpinBox()
        self.shares_input.setRange(0, 9999999)
        self.shares_input.setDecimals(2)
        self.shares_input.setValue(0)
        self.shares_input.setPrefix("¥ ")
        layout.addRow("持有金额:", self.shares_input)

        self.date_input = QLineEdit(datetime.now().strftime("%Y-%m-%d"))
        layout.addRow("买入日期:", self.date_input)

        btn_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn_box.accepted.connect(self.accept)
        btn_box.rejected.connect(self.reject)
        btn_box.setStyleSheet("QPushButton { color: white; background-color: #6C5CE7; }")
        layout.addRow(btn_box)

    def get_data(self):
        return {
            "buy_nav": self.nav_input.value(),
            "shares": self.shares_input.value(),
            "buy_date": self.date_input.text(),
        }


# ===================== 图表 =====================

class FundChart(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet(f"background-color: {COLOR_CARD}; border-radius: 8px;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        if MATPLOTLIB_OK:
            self.figure = Figure(figsize=(6, 3), dpi=100)
            self.figure.patch.set_facecolor(COLOR_CARD)
            self.canvas = FigureCanvas(self.figure)
            self.canvas.setStyleSheet("background-color: transparent;")
            layout.addWidget(self.canvas)
            self.ax = self.figure.add_subplot(111)
            self.ax.set_facecolor(COLOR_CARD)
        else:
            QLabel("未安装 matplotlib", self, alignment=Qt.AlignCenter,
                   styleSheet="color: #95A5A6; padding: 20px;")
        self._history = []

    def update_chart(self, history: list):
        self._history = history
        if not MATPLOTLIB_OK or not history:
            return
        self.ax.clear()
        self.ax.set_facecolor(COLOR_CARD)
        dates = [h["date"] for h in history if h["nav"] > 0]
        vals = [h["nav"] for h in history if h["nav"] > 0]
        if not dates: return
        dates.reverse(); vals.reverse()
        x = range(len(dates))
        self.ax.plot(x, vals, color="#6C5CE7", lw=2, marker="o", markersize=3)
        self.ax.fill_between(x, vals, min(vals), alpha=0.15, color="#6C5CE7")
        step = max(1, len(x)//8)
        self.ax.set_xticks(x[::step])
        self.ax.set_xticklabels([dates[i] for i in range(0, len(x), step)],
                                rotation=30, ha="right", fontsize=8, color="#95A5A6")
        self.ax.tick_params(colors="#95A5A6", labelsize=8)
        self.ax.set_ylabel("净值", color="#95A5A6", fontsize=9)
        self.ax.grid(True, alpha=0.15, linestyle="--")
        for s in ["top","right"]: self.ax.spines[s].set_visible(False)
        for s in ["left","bottom"]: self.ax.spines[s].set_color("#444")
        self.figure.tight_layout()
        self.canvas.draw()


# ===================== 主窗口 =====================

class FundMonitorWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("基金实时监控")
        self.setMinimumSize(1100, 800)
        self.resize(1200, 850)

        # 数据
        self.fund_codes: list[str] = self._load_fund_list()
        self.fund_data: dict[str, dict] = {}
        self.fund_history: dict[str, list] = {}
        self.fund_names: dict[str, str] = {}
        self.positions: dict[str, dict] = self._load_positions()
        self.current_fund: str = self.fund_codes[0] if self.fund_codes else ""
        self.fetchers: list[FundDataFetcher] = []
        self._fetching = False
        self._pending_fetches = 0
        self._overview_visible = True

        self._setup_ui()
        self._setup_timer()
        self._setup_tray()

        if self.fund_codes:
            self.refresh_data()

    # ==================== 持久化 ====================

    def _load_fund_list(self):
        if CONFIG_FILE.exists():
            try:
                d = json.loads(CONFIG_FILE.read_text("utf-8"))
                if isinstance(d, list) and d: return d
            except Exception: pass
        return RECOMMENDED_FUNDS[:]

    def _save_fund_list(self):
        CONFIG_FILE.write_text(json.dumps(self.fund_codes, ensure_ascii=False, indent=2), "utf-8")

    def _load_positions(self):
        if POSITION_FILE.exists():
            try: return json.loads(POSITION_FILE.read_text("utf-8"))
            except Exception: pass
        return {}

    def _save_positions(self):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        POSITION_FILE.write_text(json.dumps(self.positions, ensure_ascii=False, indent=2), "utf-8")

    # ==================== UI ====================

    def _setup_ui(self):
        self.setStyleSheet(f"""
            QMainWindow, QWidget {{ background-color: {COLOR_BG}; }}
            QLabel {{ color: #FFFFFF; background: transparent; }}
            QPushButton {{
                background-color: #6C5CE7; color: white; border: none;
                border-radius: 6px; padding: 7px 16px; font-size: 12px; font-weight: bold;
            }}
            QPushButton:hover {{ background-color: #7C6CF7; }}
            QPushButton:disabled {{ background-color: #444; color: #888; }}
            QLineEdit {{
                background-color: #2D2D44; color: #FFF; border: 1px solid #3D3D55;
                border-radius: 6px; padding: 6px 10px; font-size: 13px;
            }}
            QLineEdit:focus {{ border: 1px solid #6C5CE7; }}
            QComboBox {{
                background-color: #2D2D44; color: #FFF; border: 1px solid #3D3D55;
                border-radius: 6px; padding: 4px 8px; font-size: 12px;
            }}
            QComboBox::drop-down {{ border: none; }}
            QComboBox QAbstractItemView {{
                background-color: #2D2D44; color: #FFF; selection-background-color: #6C5CE7;
            }}
            QTableWidget {{
                background-color: #2D2D44; color: #FFF; border: none;
                border-radius: 6px; gridline-color: #3D3D55; font-size: 12px;
            }}
            QTableWidget::item {{ padding: 4px 6px; }}
            QHeaderView::section {{
                background-color: #3D3D55; color: #BDC3C7;
                border: none; padding: 5px; font-weight: bold;
            }}
            QGroupBox {{ color: #FFF; border: 1px solid #3D3D55; border-radius: 8px;
                        margin-top: 12px; font-size: 13px; font-weight: bold; }}
            QGroupBox::title {{ subcontrol-origin: margin; padding: 0 8px; }}
            QScrollBar:horizontal {{ background: #1E1E2E; height: 8px; border-radius: 4px; }}
            QScrollBar::handle:horizontal {{ background: #3D3D55; border-radius: 4px; min-width: 40px; }}
            QCheckBox {{ color: #FFF; spacing: 6px; }}
        """)
        c = QWidget(); self.setCentralWidget(c)
        m = QVBoxLayout(c); m.setContentsMargins(14,10,14,10); m.setSpacing(6)

        self._create_top_bar(m)
        self._create_fund_tabs(m)
        self._create_overview(m)
        mid = QHBoxLayout(); mid.setSpacing(10)
        self._create_realtime_card(mid)
        self.chart = FundChart(); mid.addWidget(self.chart, stretch=2)
        m.addLayout(mid)
        self._create_history_table(m)
        self._create_statusbar(m)

    def _create_top_bar(self, parent):
        row = QHBoxLayout(); row.setSpacing(8)

        self.title_label = QLabel("实时监控")
        self.title_label.setStyleSheet("font-size: 20px; font-weight: bold;")
        row.addWidget(self.title_label)
        row.addSpacing(8)

        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("输入基金代码")
        self.code_input.setFixedWidth(130)
        self.code_input.returnPressed.connect(self._add_fund)
        row.addWidget(self.code_input)

        self.add_btn = QPushButton("+ 添加"); self.add_btn.setFixedWidth(70)
        self.add_btn.clicked.connect(self._add_fund)
        row.addWidget(self.add_btn)

        self.reset_btn = QPushButton("推荐10只")
        self.reset_btn.setStyleSheet("background-color: #E67E22;")
        self.reset_btn.setFixedWidth(90)
        self.reset_btn.clicked.connect(self._load_recommended)
        row.addWidget(self.reset_btn)

        self.overview_toggle = QPushButton("总览")
        self.overview_toggle.setFixedWidth(70)
        self.overview_toggle.setCheckable(True)
        self.overview_toggle.setChecked(True)
        self.overview_toggle.clicked.connect(self._toggle_overview)
        row.addWidget(self.overview_toggle)

        row.addStretch()

        row.addWidget(QLabel("刷新:"))
        self.interval_combo = QComboBox()
        self.interval_combo.addItems(["关闭", "30 秒", "1 分钟", "5 分钟", "仅手动"])
        self.interval_combo.setCurrentIndex(1)
        self.interval_combo.currentIndexChanged.connect(self._on_interval_changed)
        self.interval_combo.setFixedWidth(100)
        row.addWidget(self.interval_combo)

        self.refresh_btn = QPushButton("⟳ 刷新")
        self.refresh_btn.setFixedWidth(80)
        self.refresh_btn.clicked.connect(self.refresh_data)
        row.addWidget(self.refresh_btn)
        parent.addLayout(row)

    def _create_fund_tabs(self, parent):
        container = QFrame(); container.setFixedHeight(36)
        lyt = QVBoxLayout(container); lyt.setContentsMargins(0,0,0,0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("background: transparent; border: none;")
        self.tab_bar = QWidget(); self.tab_bar.setStyleSheet("background: transparent;")
        self.tab_layout = QHBoxLayout(self.tab_bar)
        self.tab_layout.setContentsMargins(0,0,0,0); self.tab_layout.setSpacing(5)
        self.tab_layout.addStretch()
        scroll.setWidget(self.tab_bar); lyt.addWidget(scroll); parent.addWidget(container)
        self._rebuild_tabs()

    def _rebuild_tabs(self):
        while self.tab_layout.count() > 1:
            it = self.tab_layout.takeAt(0)
            if it and it.widget(): it.widget().deleteLater()
        for code in self.fund_codes:
            nm = self.fund_names.get(code, code)
            short = nm if len(nm) <= 10 else nm[:10]+".."
            btn = QPushButton(f" {short} ")
            btn.setFixedHeight(28); btn.setProperty("fund_code", code)
            if code == self.current_fund:
                btn.setStyleSheet("QPushButton { background-color: #6C5CE7; color: white; "
                                  "border: none; border-radius: 14px; padding: 3px 12px; font-size: 11px; font-weight: bold; }")
            else:
                btn.setStyleSheet("QPushButton { background-color: #3D3D55; color: #BDC3C7; "
                                  "border: none; border-radius: 14px; padding: 3px 12px; font-size: 11px; }"
                                  "QPushButton:hover { background-color: #4D4D65; color: white; }")
            btn.clicked.connect(lambda _, c=code: self._switch_fund(c))
            self.tab_layout.insertWidget(self.tab_layout.count()-1, btn)
        self.title_label.setText(f"实时监控 — {self.fund_names.get(self.current_fund, self.current_fund)}")

    # ---------- 总览面板 ----------

    def _create_overview(self, parent):
        self.overview_frame = QFrame()
        self.overview_frame.setStyleSheet(f"background-color: {COLOR_CARD}; border-radius: 8px;")
        olyt = QVBoxLayout(self.overview_frame); olyt.setContentsMargins(12,8,12,8); olyt.setSpacing(4)

        bar = QHBoxLayout()
        bar.addWidget(QLabel("今日总览", styleSheet="font-size: 12px; font-weight: bold; color: #BDC3C7;"))
        bar.addStretch()
        self.overview_best = QLabel("", styleSheet="font-size: 11px; color: #E74C3C;")
        self.overview_worst = QLabel("", styleSheet="font-size: 11px; color: #27AE60;")
        bar.addWidget(self.overview_best); bar.addWidget(QLabel("  |  ")); bar.addWidget(self.overview_worst)
        olyt.addLayout(bar)

        self.overview_grid = QGridLayout()
        self.overview_grid.setSpacing(4)
        olyt.addLayout(self.overview_grid)
        parent.addWidget(self.overview_frame)

    def _toggle_overview(self):
        self._overview_visible = self.overview_toggle.isChecked()
        self.overview_frame.setVisible(self._overview_visible)

    def _update_overview(self):
        """刷新总览面板：清空并重绘"""
        # 清空 grid
        while self.overview_grid.count():
            it = self.overview_grid.takeAt(0)
            if it and it.widget(): it.widget().deleteLater()

        items = []
        for code in self.fund_codes:
            d = self.fund_data.get(code, {})
            rt = d.get("realtime") or {}
            chg = rt.get("estimatedChange")
            items.append((code, self.fund_names.get(code, code), chg))

        # 按涨跌幅排序
        items.sort(key=lambda x: x[2] if x[2] is not None else -9999, reverse=True)

        best = items[0] if items else None
        worst = items[-1] if items and items[-1][2] is not None else None

        # 2 行 x 5 列
        cols = 5
        for idx, (code, name, chg) in enumerate(items):
            row, col = idx // cols, idx % cols
            card = QFrame()
            card.setFixedHeight(36)
            card.setCursor(Qt.PointingHandCursor)
            if chg is not None and chg > 0:
                bg = "#3D1E1E"; fg = "#E74C3C"
            elif chg is not None and chg < 0:
                bg = "#1E3D1E"; fg = "#27AE60"
            else:
                bg = "#3D3D55"; fg = "#7F8C8D"
            card.setStyleSheet(f"background-color: {bg}; border-radius: 6px;")
            cl = QHBoxLayout(card); cl.setContentsMargins(10,0,10,0)

            nm = name if len(name) <= 6 else name[:6]
            w = 5 if len(name) > 6 else 6

            lbl_n = QLabel(nm)
            lbl_n.setFixedWidth(w * 12)
            lbl_n.setStyleSheet(f"color: {fg}; font-size: 11px;")
            cl.addWidget(lbl_n)
            if chg is not None:
                sign = "▲" if chg > 0 else ("▼" if chg < 0 else "━")
                lbl_c = QLabel(f"{sign}{chg:+.2f}%")
                lbl_c.setStyleSheet(f"color: {fg}; font-size: 12px; font-weight: bold;")
                lbl_c.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                cl.addStretch(); cl.addWidget(lbl_c)

            # 点击跳转到该基金
            card.mousePressEvent = lambda _evt, c=code: self._switch_fund(c)
            self.overview_grid.addWidget(card, row, col)

        # 最强/最弱
        if best:
            n = self.fund_names.get(best[0], best[0])[:8]
            self.overview_best.setText(f"最强: {n} {best[2]:+.2f}%" if best[2] is not None else "")
        if worst:
            n = self.fund_names.get(worst[0], worst[0])[:8]
            self.overview_worst.setText(f"最弱: {n} {worst[2]:+.2f}%" if worst[2] is not None else "")

    # ---------- 实时数据卡片 ----------

    def _create_realtime_card(self, parent):
        card = QFrame()
        card.setFixedWidth(300)
        card.setStyleSheet(f"QFrame {{ background-color: {COLOR_CARD}; border-radius: 12px; }}")
        lyt = QVBoxLayout(card); lyt.setContentsMargins(18,14,18,14); lyt.setSpacing(6)

        lyt.addWidget(QLabel("实时估值", styleSheet="font-size: 12px; color: #BDC3C7;"))

        self.nav_label = QLabel("--")
        self.nav_label.setStyleSheet("font-size: 34px; font-weight: bold;")
        self.nav_label.setAlignment(Qt.AlignCenter)
        lyt.addWidget(self.nav_label)

        self.change_label = QLabel("--")
        self.change_label.setAlignment(Qt.AlignCenter)
        lyt.addWidget(self.change_label)

        # 持仓信息
        pos_row = QHBoxLayout(); pos_row.setSpacing(4)
        self.pos_label = QLabel("")
        self.pos_label.setStyleSheet("font-size: 12px; color: #95A5A6;")
        pos_row.addWidget(self.pos_label)
        pos_row.addStretch()
        self.pos_btn = QPushButton("设置持仓")
        self.pos_btn.setFixedSize(80, 26)
        self.pos_btn.setStyleSheet("font-size: 11px; padding: 3px 8px; background-color: #3D3D55;")
        self.pos_btn.clicked.connect(self._show_position_dialog)
        pos_row.addWidget(self.pos_btn)
        lyt.addLayout(pos_row)

        lyt.addSpacing(4)
        grid = QGridLayout(); grid.setSpacing(4)
        for i, (t, k) in enumerate([("代码:", "code"), ("昨收:", "last"), ("更新于:", "update")]):
            grid.addWidget(QLabel(t, styleSheet="color: #7F8C8D; font-size: 11px;"), i, 0)
            setattr(self, f"{k}_label", QLabel("--", styleSheet="color: #BDC3C7; font-size: 11px;"))
            grid.addWidget(getattr(self, f"{k}_label"), i, 1)
        lyt.addLayout(grid); lyt.addStretch()
        parent.addWidget(card)

    def _show_position_dialog(self):
        rt = self.fund_data.get(self.current_fund, {}).get("realtime") or {}
        dlg = PositionDialog(
            self, self.current_fund,
            self.fund_names.get(self.current_fund, ""),
            rt.get("estimatedNav", 0),
        )
        # 预填已有持仓
        pos = self.positions.get(self.current_fund, {})
        if pos:
            dlg.nav_input.setValue(pos.get("buy_nav", 1))
            dlg.shares_input.setValue(pos.get("shares", 0))
            dlg.date_input.setText(pos.get("buy_date", ""))
        if dlg.exec():
            self.positions[self.current_fund] = dlg.get_data()
            self._save_positions()
            self._update_position_ui()

    def _update_position_ui(self):
        pos = self.positions.get(self.current_fund)
        rt = self.fund_data.get(self.current_fund, {}).get("realtime") or {}
        nav = rt.get("estimatedNav", 0)
        if pos and pos.get("shares", 0) > 0 and pos.get("buy_nav", 0) > 0:
            buy_nav = pos["buy_nav"]
            shares = pos["shares"]
            if nav > 0:
                pnl = (nav - buy_nav) / buy_nav * 100
                sign = "+" if pnl >= 0 else ""
                color = "#E74C3C" if pnl >= 0 else "#27AE60"
                self.pos_label.setText(
                    f"持仓: {sign}{pnl:.2f}%  (买入 {buy_nav:.4f}, 市值 ¥{nav * shares/1000:.0f})"
                )
                self.pos_label.setStyleSheet(f"font-size: 12px; color: {color};")
                return
        self.pos_label.setText("")
        self.pos_label.setStyleSheet("font-size: 12px; color: #95A5A6;")

    # ---------- 历史表格 ----------

    def _create_history_table(self, parent):
        g = QGroupBox("近期净值走势")
        tl = QVBoxLayout(g); tl.setContentsMargins(8,6,8,6)
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(["日期", "净值", "涨跌幅", "近5日", "近20日"])
        h = self.table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.Stretch)
        for i in range(1, 5): h.setSectionResizeMode(i, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setStyleSheet("QTableWidget { alternate-background-color: #333351; }")
        self.table.verticalHeader().setVisible(False)
        tl.addWidget(self.table)
        parent.addWidget(g)

    # ---------- 状态栏 ----------

    def _create_statusbar(self, parent):
        b = QHBoxLayout()
        self.status_label = QLabel("就绪", styleSheet="color: #7F8C8D; font-size: 11px;")
        b.addWidget(self.status_label); b.addStretch(); parent.addLayout(b)

    # ---------- 定时器 ----------

    def _setup_timer(self):
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_data)
        self.timer.start(30_000)

    def _on_interval_changed(self, idx):
        intervals = [0, 30_000, 60_000, 300_000, 0]
        ms = intervals[idx] if idx < len(intervals) else 30_000
        self.timer.stop()
        if ms > 0:
            self.timer.start(ms)
            self.status_label.setText(f"自动刷新: {self.interval_combo.currentText()}")
        else:
            self.status_label.setText("自动刷新: 关闭")

    # ---------- 托盘 ----------

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(self)
        pix = QPixmap(16,16); pix.fill(QColor("#6C5CE7"))
        self.tray.setIcon(QIcon(pix))
        self.tray.setToolTip("基金实时监控")
        m = QMenu()
        m.addAction("显示窗口", self.show)
        m.addAction("退出", QApplication.quit)
        self.tray.setContextMenu(m); self.tray.show()

    def closeEvent(self, event):
        self.timer.stop()
        for f in self.fetchers:
            if f.isRunning(): f.quit(); f.wait(2000)
        event.accept()

    # ==================== 基金管理 ====================

    def _add_fund(self):
        code = self.code_input.text().strip()
        if not code: return
        if not re.match(r"^\d{6}$", code):
            self.status_label.setText("格式错误: 基金代码应为 6 位数字"); return
        if code in self.fund_codes:
            self.status_label.setText(f"基金 {code} 已在列表中"); self.code_input.clear(); return
        self.fund_codes.append(code); self._save_fund_list(); self._rebuild_tabs()
        self.code_input.clear()
        self._fetch_single(code)
        self.status_label.setText(f"已添加 {code}，正在获取数据...")

    def _load_recommended(self):
        self.fund_codes = RECOMMENDED_FUNDS[:]
        self.fund_data.clear(); self.fund_history.clear(); self.fund_names.clear()
        self.current_fund = self.fund_codes[0]
        self._save_fund_list(); self._rebuild_tabs(); self.refresh_data()
        self.status_label.setText("已加载 10 只精选基金")

    def _switch_fund(self, code: str):
        if code == self.current_fund or code not in self.fund_codes: return
        self.current_fund = code
        self._rebuild_tabs()
        if code in self.fund_data:
            self._update_realtime_ui(self.fund_data[code])
        if code in self.fund_history:
            self._update_table(self.fund_history[code])
            self.chart.update_chart(self.fund_history[code])

    def _fetch_single(self, code: str):
        self._pending_fetches += 1
        f = FundDataFetcher(code)
        f.data_fetched.connect(self.on_data_fetched)
        f.history_fetched.connect(self.on_history_fetched)
        f.error_occurred.connect(self.on_error)
        f.finished.connect(self._on_fetcher_done)
        self.fetchers.append(f); f.start()

    # ==================== 数据加载 ====================

    def refresh_data(self):
        if self._fetching: return
        if not self.fund_codes: return
        self._fetching = True; self._pending_fetches = 0
        self.refresh_btn.setEnabled(False)
        self.status_label.setText(f"获取 {len(self.fund_codes)} 只基金数据...")
        for code in self.fund_codes:
            self._pending_fetches += 1
            f = FundDataFetcher(code)
            f.data_fetched.connect(self.on_data_fetched)
            f.history_fetched.connect(self.on_history_fetched)
            f.error_occurred.connect(self.on_error)
            f.finished.connect(self._on_fetcher_done)
            self.fetchers.append(f); f.start()

    def _on_fetcher_done(self):
        self._pending_fetches -= 1
        self.fetchers = [f for f in self.fetchers if f.isRunning()]
        if self._pending_fetches <= 0:
            self._pending_fetches = 0; self._fetching = False
            self.refresh_btn.setEnabled(True)
            self.status_label.setText(f"已更新 {len(self.fund_codes)} 只基金 | {datetime.now():%H:%M:%S}")

    def on_data_fetched(self, data: dict):
        code = data["code"]
        self.fund_data[code] = data
        self.fund_names[code] = data.get("name", code)
        if code == self.current_fund:
            self._update_realtime_ui(data)
            self._rebuild_tabs()
        self._update_overview()  # 总览实时刷新

    def on_history_fetched(self, fund_code: str, history: list):
        self.fund_history[fund_code] = history
        self._save_history(fund_code, history)
        if fund_code == self.current_fund:
            self._update_table(history)
            self.chart.update_chart(history)

    def on_error(self, err: str):
        self.status_label.setText(f"错误: {err[:60]}")

    # ==================== UI 更新 ====================

    def _update_realtime_ui(self, data: dict):
        rt = data.get("realtime")
        if not rt: return
        nav = rt["estimatedNav"]; chg = rt["estimatedChange"]; sign = "+" if chg >= 0 else ""
        self.code_label.setText(data.get("code", "--"))
        self.nav_label.setText(f"{nav:.4f}")
        self.update_label.setText(rt.get("updateTime", "--"))
        self.last_label.setText(f"{rt['lastNav']:.4f}")
        if chg > 0:
            c = "#E74C3C"; t = f"▲ {sign}{chg:.2f}%"
        elif chg < 0:
            c = "#27AE60"; t = f"▼ {sign}{chg:.2f}%"
        else:
            c = "#7F8C8D"; t = "━ 0.00%"
        self.change_label.setText(t)
        self.change_label.setStyleSheet(f"font-size: 22px; font-weight: bold; color: {c};")
        if abs(chg) >= 3:
            self.tray.showMessage(data.get("name",""), f"当前 {sign}{chg:.2f}%",
                                  QSystemTrayIcon.Information, 5000)
        self._update_position_ui()

    def _calc_interval_change(self, history: list, days: int) -> Optional[float]:
        """计算区间涨跌幅, days=5 或 20"""
        if len(history) < days:
            return None
        # history 是 新->旧 排列的
        recent = history[0]
        early = history[min(days-1, len(history)-1)]
        if recent["nav"] > 0 and early["nav"] > 0:
            return (recent["nav"] - early["nav"]) / early["nav"] * 100
        return None

    def _update_table(self, history: list):
        self.table.setRowCount(len(history))
        for i, h in enumerate(history):
            self.table.setItem(i, 0, self._ci(h["date"]))
            self.table.setItem(i, 1, self._ci(f"{h['nav']:.4f}" if h["nav"] > 0 else "--"))

            chg = h.get("dailyChange")
            if chg is not None:
                c = COLOR_RISE if chg > 0 else (COLOR_FALL if chg < 0 else COLOR_FLAT)
                it = self._ci(f"{chg:+.2f}%"); it.setForeground(c)
            else:
                it = self._ci("--")
            self.table.setItem(i, 2, it)

            # 近5日
            d5 = self._calc_interval_change(history[i:], 5)
            it5 = self._ci(f"{d5:+.2f}%" if d5 is not None else "--")
            if d5 is not None: it5.setForeground(COLOR_RISE if d5 >= 0 else COLOR_FALL)
            self.table.setItem(i, 3, it5)

            # 近20日
            d20 = self._calc_interval_change(history[i:], 20)
            it20 = self._ci(f"{d20:+.2f}%" if d20 is not None else "--")
            if d20 is not None: it20.setForeground(COLOR_RISE if d20 >= 0 else COLOR_FALL)
            self.table.setItem(i, 4, it20)

    def _ci(self, t: str):
        it = QTableWidgetItem(t); it.setTextAlignment(Qt.AlignCenter); return it

    def _save_history(self, fund_code: str, history: list):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        fn = ["date","fund_code","fund_name","nav","daily_change"]
        existing = set()
        if HISTORY_FILE.exists():
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                for r in csv.DictReader(f): existing.add((r["date"], r["fund_code"]))
        nm = self.fund_names.get(fund_code, fund_code)
        nr = [{"date":h["date"],"fund_code":fund_code,"fund_name":nm,
               "nav":h["nav"],"daily_change":h["dailyChange"] if h["dailyChange"] is not None else ""}
              for h in history if (h["date"], fund_code) not in existing]
        if nr:
            with open(HISTORY_FILE, "a", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fn)
                if HISTORY_FILE.stat().st_size == 0: w.writeheader()
                w.writerows(nr)


# ===================== 启动 =====================

def main():
    app = QApplication(sys.argv)
    app.setApplicationName("基金实时监控")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    w = FundMonitorWindow(); w.show(); sys.exit(app.exec())

if __name__ == "__main__":
    main()
