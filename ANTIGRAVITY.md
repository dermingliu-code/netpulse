---
project: netpulse-dual
platform: Raspberry Pi 4B / Debian 13 (Trixie) / Python 3.13
package_manager: uv
---

# NetPulse Dual 專案開發規範

## 1. 硬體與接線定義（不可任意更動）
- **雙螢幕**：兩片 1.54" ST7789 (240x240)，共用 SPI0 (`SCLK=GPIO11`, `MOSI=GPIO10`)。
- **螢幕 1 (SPI0.0)**：`CS=GPIO8(CE0)`, `DC=GPIO25`, `RST=GPIO27`, `BL=GPIO24`, `rotate=1`。
- **螢幕 2 (SPI0.1)**：`CS=GPIO7(CE1)`, `DC=GPIO23`, `RST=GPIO22`, `BL=GPIO17`, `rotate=1`。
- **SPI 頻率**：固定 `16_000_000` Hz（40MHz 在並聯杜邦線上會導致螢幕 1 雪花屏），兩片螢幕初始化之間保留 `0.1s` 緩衝。

## 2. 專案架構與核心行為
- `src/netpulse/config.py`：腳位、SPI 頻率、網卡優先順序 (`INTERFACE_PRIORITY = ("eth0", "wlan0")`)、PWM 亮度排程、資料庫路徑與門檻設定。
- `src/netpulse/storage.py`：SQLite (`netpulse.db`) WAL 模式讀寫封裝（`speedtests` 與 `anomalies` 資料表）。
- `src/netpulse/collector.py`：背景執行緒採集流量、Ping/Jitter/Loss、雙網卡自動容錯切換 (Failover) 與每 10 分鐘 Cloudflare 測速。
- `src/netpulse/display.py`：雙 ST7789 驅動、1000Hz PWM 排程調光與安全釋放管理。
- `src/netpulse/renderer.py`：Pillow 240x240 雙螢幕繪圖引擎（雙斷線時螢幕 1 顯示紅色 `ERROR` / `ALL DOWN` 與 `ERR`）。
- `src/netpulse/terminal_ui.py`：Rich 全螢幕終端機同步儀表板。
- `src/netpulse/main.py`：主迴圈、訊號處理與 `rich.live.Live` 整合。
- `read_db.py` / `plot_db.py`：獨立的 Rich 資料庫查詢工具與 `plotext 6.x` 頻寬趨勢繪圖工具。

## 3. 嚴格開發紅線 (NEVER / ALWAYS)
- **NEVER** 在 `luma.lcd.device.st7789()` 初始化時傳入 `bgr` 參數（會引發 `TypeError`）；色彩通道轉換必須在 Pillow 端透過 `Image.merge("RGB", (b, g, r))` 處理。
- **NEVER** 安裝或使用 `speedtest-cli`（會回傳 HTTP 403）；最大頻寬測試一律使用內建 `urllib.request` 呼叫 `speed.cloudflare.com/__down` (25MB) 與 `/__up` (10MB)。
- **NEVER** 使用 `plotext` 5.x 舊版頂層 API（如 `plt.plot()`、`plt.theme()`、`plt.clf()`）；本專案使用 `plotext 6.x`，**ALWAYS** 使用 `fig = plt.figure`、`fig.clear()`、`fig.signal(...).lines()`、`fig.draw()`、`fig.show()`。
- **ALWAYS** 在 `display.py` 的 `shutdown()` 執行 `GPIO.cleanup()` **之前**，依序執行 `pwm.ChangeDutyCycle(0)`、`pwm.stop()`、將實例屬性與迴圈區域變數 `pwm` 皆設為 `None`，並呼叫 `gc.collect()`，避免 `rpi-lgpio` 結束時觸發 `PWM.__del__` 的 `NoneType` 錯誤。
- **ALWAYS** 在雙網卡切換（`eth0` <-> `wlan0`）時排除 `169.254.x.x` 無效 IPv4、重置 `prev_io` 流量基準避免圖表暴衝，並寫入 `FAILOVER` 事件至 SQLite。
- **ALWAYS** 使用 `uv run`、`uv add`、`uv remove` 管理相依套件與執行腳本，**NEVER** 直接呼叫系統 `pip`。
- **ALWAYS** 在 `plotext` 圖表標籤與標題使用全英文，避免全形中文字元造成終端機框線錯位。
- **NEVER** 將 `netpulse.db`、`netpulse.db-shm`、`netpulse.db-wal` 加入 Git 追蹤，必須保留於 `.gitignore`。

## 4. 驗證指令
修改完成後必須執行以下指令確認無語法或匯入錯誤：
- `uv run python -m py_compile src/netpulse/*.py read_db.py plot_db.py`
