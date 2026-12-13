import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class DisplayPinConfig:
    port: int
    device: int
    dc: int
    rst: int
    bl: int
    rotate: int = 0       # 0, 1(順轉90°), 2(180°), 3(順轉270°)
    bgr: bool = False     # 若顏色紅藍相反請改為 True


# 螢幕 1 (SPI0.0): CS=GPIO8(CE0), DC=GPIO25, RST=GPIO27, BL=GPIO24
DISPLAY_1 = DisplayPinConfig(port=0, device=0, dc=25, rst=27, bl=24, rotate=1)

# 螢幕 2 (SPI0.1): CS=GPIO7(CE1), DC=GPIO23, RST=GPIO22, BL=GPIO17
DISPLAY_2 = DisplayPinConfig(port=0, device=1, dc=23, rst=22, bl=17, rotate=1)

# SPI 與螢幕參數
SPI_BUS_SPEED_HZ = 16_000_000
SCREEN_WIDTH = 240
SCREEN_HEIGHT = 240

# 監控與雙網卡自動切換設定
NETWORK_INTERFACE = None                 # 若指定單一網卡名稱則停用自動切換
INTERFACE_PRIORITY = ("eth0", "wlan0")   # 優先順序：有線優先，斷線自動切 Wi-Fi
PING_TARGET = "1.1.1.1"                  # 延遲分析目標
HISTORY_LEN = 45                         # 圖表保留的歷史取樣點數
REFRESH_INTERVAL = 1.0                   # 畫面更新間隔 (秒)
SPEEDTEST_INTERVAL = 600                 # 每 10 分鐘測試一次最大頻寬 (秒)

# 雙螢幕輪播與顯示模式設定
DISPLAY_MODE_DEFAULT = "AUTO"            # 支援 "AUTO" / "NET" / "STOCK"
CAROUSEL_NET_SEC = 15.0                  # 網路模式停留秒數
CAROUSEL_STOCK_ITEM_SEC = 5.0            # 螢幕 2 每檔個股停留秒數（4 檔共 20 秒）

# 即時台股追蹤與階梯告警設定
STOCK_INDEX_SYMBOL = ("^TWII", "TAIEX")
STOCK_WATCHLIST = [
    ("2330.TW", "TSMC"),
    ("2454.TW", "MTK"),
    ("2308.TW", "DELTA"),
    ("2317.TW", "HONHAI"),
]
STOCK_ZH_NAMES = {
    "^TWII": "加權指數",
    "2330.TW": "台積電",
    "2454.TW": "聯發科",
    "2308.TW": "台達電",
    "2317.TW": "鴻海",
}
STOCK_POLL_MARKET_SEC = 30.0             # 台股開盤時段 (08:55-13:35) 每 30 秒更新
STOCK_POLL_OFFHOURS_SEC = 300.0          # 非開盤時段每 5 分鐘更新
STOCK_ALERT_STEP_PCT = 2.0               # 漲跌幅達 ±2%、±4%、±6% 階梯觸發 Telegram 告警

# SQLite 資料庫與異常紀錄門檻
DB_PATH = Path.home() / "netpulse-dual" / "netpulse.db"
ANOMALY_PING_THRESHOLD_MS = 80.0
ANOMALY_COOLDOWN_SEC = 60.0

# Telegram Bot 告警設定（由專案根目錄 .env 載入，切勿寫死憑證）
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
TELEGRAM_ENABLED = bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)
TELEGRAM_COOLDOWN_SEC = 300.0   # 同類型品質異常 5 分鐘內不重複推播
ALERT_MIN_DL_MBPS = 50.0        # 下載降速告警門檻 (Mbps)
ALERT_MIN_UL_MBPS = 20.0        # 上傳降速告警門檻 (Mbps)

# 背光 PWM 隨時間調光設定
PWM_FREQUENCY = 1000       # Hz
BRIGHTNESS_SCHEDULE = [
    (7, 19, 100),   # 07:00 ~ 18:59 日間 100%
    (19, 23, 60),   # 19:00 ~ 22:59 晚間 60%
    (23, 24, 20),   # 23:00 ~ 23:59 深夜 20%
    (0, 7, 20),     # 00:00 ~ 06:59 凌晨 20%
]

# 系統字型路徑
FONT_BOLD = "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf"

# 科技感配色表 (NOC Dark Theme)
COLORS = {
    "bg": "#0B0F19",
    "panel": "#131A2A",
    "grid": "#1E293B",
    "border": "#26334D",
    "text_main": "#F8FAFC",
    "text_dim": "#94A3B8",
    "dl": "#00F0FF",       # 青色：下載
    "ul": "#FF2A85",       # 洋紅：上傳
    "ok": "#00FF9D",       # 翡翠綠：優良
    "warn": "#FFB800",     # 琥珀黃：警告
    "crit": "#FF3366",     # 警示紅：異常
    "stock_up": "#FF3366",   # 台股紅漲
    "stock_down": "#00FF9D", # 台股綠跌
    "stock_flat": "#94A3B8", # 台股平盤
}
