# ⚡ NetPulse Dual (`netpulse-dual`)

專為 **Raspberry Pi 4B** 與 **雙 1.54 吋 ST7789 (240×240)** 打造的 NOC（網路維運中心）級即時網路監控、頻寬測速與**台股行情雙螢幕智慧輪播**系統。

---

## ✨ 核心功能與視覺分工

系統採用深色高對比科技風格（深空藍黑底 `#0B0F19`、青色 `#00F0FF` 下載、洋紅 `#FF2A85` 上傳、台股紅漲 `#FF3366` / 綠跌 `#00FF9D`），並於螢幕底部配置 2px 青色輪播進度條：

| 顯示介面 | 網路模式 (15 秒) | 股市模式 (20 秒) |
| :--- | :--- | :--- |
| **螢幕 1 (SPI0.0)** | **即時流量儀表板**<br>• 活躍網卡 (`ETH0`/`WLAN0`/`ERROR`)、IPv4<br>• 即時下載/上傳速率（自動縮放單位）<br>• 60 秒雙色流量折線圖、即時峰值與 10 分鐘最大頻寬 | **台灣加權指數 (`TAIEX ^TWII`)**<br>• 頂部開收盤狀態徽章 (`OPEN`/`CLOSED`) 與更新時間<br>• 大字體即時指數、紅漲綠跌點數/百分比與當日 `H`/`L`<br>• 5 分鐘當日走勢折線圖 ＋ 昨收虛線參考基準線 |
| **螢幕 2 (SPI0.1)** | **網路品質與遙測**<br>• 探測目標 (`1.1.1.1`)、健康徽章 (`OPTIMAL`/`WARN`/`DOWN`)<br>• 即時 `PING`、`JITTER`、`LOSS` 卡片<br>• 延遲歷史長條圖 ＋ 活躍 TCP 連線與 Pi 溫度 | **重點權值股 5 秒輪播 (`[1/4]` ~ `[4/4]`)**<br>• 依序輪播 `2330 TSMC`、`2454 MTK`、`2308 DELTA`、`2317 HONHAI`<br>• 大字體即時股價、漲跌幅徽章（達 `±2%` 醒目外框強調）與 `H`/`L`/成交量<br>• 5 分鐘走勢折線圖 ＋ 昨收虛線參考基準線 |
| **終端機 (Rich UI)** | **全螢幕同步儀表板**：同步呈現雙螢幕網路數據、延遲波形、測速狀態，並於 Footer 即時顯示輪播模式 (`MODE: AUTO [NET/STOCK]`)、加權指數摘要與 PWM 背光百分比 |

### 進階系統機制
* **雙螢幕網路／股市智慧輪播**：支援 `AUTO`（15 秒網路 → 20 秒股市，4 檔權值股各停留 5 秒）、`NET`（鎖定網路）、`STOCK`（鎖定股市）三種模式；**雙網卡全斷線 (`ERROR`) 具有最高優先權**，將立即強制切換回網路模式呈現紅色告警。
* **即時台股採集與 `±2%` 階梯告警**：純以 Python 內建 `urllib.request` 呼叫 Yahoo Finance v8 Chart API（不安裝 `yfinance`/`pandas`），追蹤加權指數 (`^TWII`)、台積電 (`2330.TW`)、聯發科 (`2454.TW`)、台達電 (`2308.TW`) 與鴻海 (`2317.TW`)；盤中（週一至週五 `08:55–13:35`）每 30 秒更新、非盤中每 5 分鐘更新，單檔失敗自動保留快取。當漲跌幅突破 `±2%`、`±4%`、`±6%` 新階梯時，依交易日去重推播 Telegram 異動警訊，避免洗版。
* **雙網卡自動容錯切換 (Failover)**：每秒偵測介面與有效 IPv4（排除 `169.254.x.x`），優先監控有線網路 (`eth0`)，斷線時 1 秒內自動切換至無線網路 (`wlan0`) 並重置流量計數器；僅當雙介面皆斷線時顯示紅色 `ERROR` / `ALL DOWN`。
* **每 10 分鐘自動最大頻寬測試**：獨立背景執行緒透過 Cloudflare 官方端點 (`speed.cloudflare.com/__down` 25MB、`/__up` 10MB) 實測最大下載/上傳速率，不阻塞即時畫面。
* **時間排程 PWM 自動調光與遠端開關**：透過 `GPIO 24`、`GPIO 17` 輸出 1000Hz PWM，依日間/晚間/深夜自動調整雙螢幕亮度，並支援透過 Telegram 遠端關閉與開啟雙螢幕（手動關閉優先權高於時間排程）。
* **SQLite (WAL 模式) 持久化紀錄**：自動記錄每次頻寬測試、介面切換 (`FAILOVER`) 與網路異常 (`DOWN` / `HIGH_PING` / `PACKET_LOSS`)，支援背景寫入與前台同步查詢不鎖死。
* **Telegram 戰情室卡片與 3 排互動選單**：全面採用統一 HTML 戰情室卡片排版（標題徽章 + `━━━━━━━━━━━━` 分隔線 + `<code>` 等寬對齊數據 + 時間戳記），透過背景執行緒推播網路告警與台股 `±2%` 異動警訊，並提供 3 排 Inline Keyboard 控制面板（`/menu`、`/status`、`/stock`、`/on`、`/off` 與輪播模式切換）。

---

## 🖥️ 系統環境與硬體接線

* **硬體平台**：Raspberry Pi 4B
* **作業系統**：Debian GNU/Linux 13 (Trixie)
* **Python 環境**：Python 3.11+（實測環境 Python 3.13）
* **套件管理**：`uv`
* **顯示模組**：1.54 吋 ST7789 SPI TFT LCD (240×240) × 2

### 硬體接線表（共用 SPI0 匯流排）
兩片螢幕的電源與 SPI 資料/時脈線（`SCL`、`SDA`）並聯至相同腳位，其餘控制腳位（`CS`、`DC`、`RST`、`BL`）獨立分開：

| 螢幕腳位 | 功能說明 | 螢幕 1 (SPI0.0) | 螢幕 2 (SPI0.1) | 是否共用 |
| :--- | :--- | :--- | :--- | :--- |
| **GND** | 接地 | GND (Pin 6) | GND (Pin 9 / 14) | 共用 |
| **VCC** | 電源 | 3.3V (Pin 1) | 3.3V (Pin 17) | 共用 |
| **SCL** | SPI 時脈 (SCLK) | GPIO 11 (Pin 23) | GPIO 11 (Pin 23) | 共用 |
| **SDA** | SPI 資料 (MOSI) | GPIO 10 (Pin 19) | GPIO 10 (Pin 19) | 共用 |
| **CS** | 晶片選擇 (CE) | GPIO 8 / CE0 (Pin 24) | GPIO 7 / CE1 (Pin 26) | 獨立 |
| **DC** | 資料/命令切換 | GPIO 25 (Pin 22) | GPIO 23 (Pin 16) | 獨立 |
| **RST** | 硬體重置 | GPIO 27 (Pin 13) | GPIO 22 (Pin 15) | 獨立 |
| **BL** | 背光 PWM 控制 | GPIO 24 (Pin 18) | GPIO 17 (Pin 11) | 獨立 |

---

## 📦 安裝與環境建置

### 1. 啟用 SPI 介面與安裝系統依賴
Debian 13 需使用 `liblgpio-dev` 支援新版 Linux GPIO 子系統，並安裝 Pillow 編譯庫與等寬字型：

```bash
# 1. 啟用 SPI0
sudo raspi-config nonint do_spi 0

# 2. 安裝系統相依套件
sudo apt update
sudo apt install -y \
    python3-dev build-essential swig liblgpio-dev \
    libjpeg-dev zlib1g-dev libfreetype6-dev liblcms2-dev libopenjp2-7 \
    fonts-jetbrains-mono iputils-ping

# 3. 賦予目前使用者 spi 與 gpio 權限（執行後請重新登入或重開機）
sudo usermod -aG spi,gpio $USER
```

### 2. 安裝 `uv` 並同步專案依賴
```bash
# 安裝 uv
curl -LsSf https://astral.sh/uv/install.sh | sh
source $HOME/.local/bin/env

# 同步虛擬環境與依賴套件
cd ~/netpulse-dual
uv sync
```

*(若曾遇過 `ModuleNotFoundError: No module named 'netpulse'`，請確認 `src/netpulse/__init__.py` 存在，並執行 `uv sync --reinstall-package netpulse-dual` 重新建立 editable install。)*

**主要 Python 依賴 (`pyproject.toml`)**：
* `luma-lcd` / `spidev` / `rpi-lgpio`：雙 ST7789 SPI 驅動與 Debian 13 PWM 背光控制
* `pillow`：雙 240×240 儀表板圖形繪製與 RGB/BGR 通道處理
* `psutil`：網卡狀態偵測、流量計算與 TCP 連線統計
* `rich`：終端機即時儀表板與資料庫查詢表格
* `plotext` (6.x)：終端機高解析度頻寬趨勢圖繪製
* `python-dotenv`：讀取專案根目錄 `.env` 內的 Telegram Bot 告警憑證

---

## 📂 專案目錄結構

```text
netpulse-dual/
├── README.md               # 本專案完整說明文件
├── ANTIGRAVITY.md          # Antigravity CLI (agy) 專案常駐開發規範
├── .env.example            # Telegram Bot 環境變數範本（實際憑證置於 .env，不納入 Git）
├── pyproject.toml          # uv 專案與套件依賴設定
├── netpulse.db             # SQLite 資料庫（首次執行後自動建立）
├── read_db.py              # SQLite 測速與異常紀錄 Rich 查詢工具
├── plot_db.py              # SQLite 頻寬趨勢 plotext 6.x 繪圖工具
├── tasks/                  # Antigravity CLI 單次多檔案修改任務規格書
├── systemd/
│   └── netpulse.service    # 開機自動啟動服務範本
└── src/
    └── netpulse/
        ├── __init__.py
        ├── config.py          # 硬體腳位、SPI 頻率、網卡優先權、輪播/台股參數、亮度排程與配色
        ├── storage.py         # SQLite WAL 模式讀寫封裝 (speedtests / anomalies)
        ├── notifier.py        # Telegram 戰情室卡片推播、3 排互動控制選單與 --test 測試入口
        ├── collector.py       # 背景執行緒：流量、Ping/Jitter、Failover、Cloudflare 測速與網路告警
        ├── stock_collector.py # 背景執行緒：Yahoo Finance v8 台股大盤/權值股採集與 ±2% 階梯告警
        ├── display.py         # 雙 ST7789 驅動、PWM 調光與安全釋放管理
        ├── renderer.py        # Pillow 240x240 雙螢幕網路/股市 UI 繪圖引擎
        ├── terminal_ui.py     # Rich 全螢幕終端機同步儀表板（含輪播狀態與大盤摘要）
        └── main.py            # 主迴圈、智慧輪播排程與訊號處理
```

---

## 🚀 主要程式使用方式與參數說明

所有指令皆建議於 `~/netpulse-dual` 目錄下透過 `uv run` 執行。

### 1. 主監控程式 (`netpulse`)
啟動雙 ST7789 螢幕、背景網路採集、10 分鐘 Cloudflare 頻寬測試、PWM 排程調光、SQLite 寫入與 Rich 全螢幕終端機儀表板。

```bash
cd ~/netpulse-dual
uv run netpulse
```
* **退出方式**：按下 `Ctrl+C` 會自動清屏、將 PWM 背光歸零並安全釋放 GPIO 與資料庫連線。
* **核心參數調整**（修改 `src/netpulse/config.py`）：
  * `INTERFACE_PRIORITY = ("eth0", "wlan0")`：網卡自動容錯切換優先順序（有線優先）。
  * `NETWORK_INTERFACE = None`：設為 `None` 啟用自動切換；若指定單一網卡名稱則鎖定該介面。
  * `SPI_BUS_SPEED_HZ = 16_000_000`：SPI 匯流排頻率（並聯雙螢幕建議維持 16MHz）。
  * `SPEEDTEST_INTERVAL = 600`：自動最大頻寬測試間隔（秒）。
  * `ANOMALY_PING_THRESHOLD_MS = 80.0` / `ANOMALY_COOLDOWN_SEC = 60.0`：高延遲門檻與異常寫入冷卻時間。
  * `TELEGRAM_COOLDOWN_SEC = 300.0`：同類型品質異常（`HIGH_PING` / `PACKET_LOSS`）Telegram 推播冷卻時間（秒）；`FAILOVER` / `RECOVERED` 不受冷卻限制即時送出。
  * `ALERT_MIN_DL_MBPS = 50.0` / `ALERT_MIN_UL_MBPS = 20.0`：10 分鐘 Cloudflare 測速下載／上傳降速告警門檻（Mbps）。
  * `DISPLAY_MODE_DEFAULT = "AUTO"` / `CAROUSEL_NET_SEC = 15.0` / `CAROUSEL_STOCK_ITEM_SEC = 5.0`：預設顯示模式（`AUTO`/`NET`/`STOCK`）、網路畫面停留秒數與個股輪播停留秒數。
  * `STOCK_INDEX_SYMBOL` / `STOCK_WATCHLIST`：追蹤大盤 (`^TWII` TAIEX) 與 4 檔權值股 (`2330.TW` TSMC、`2454.TW` MTK、`2308.TW` DELTA、`2317.TW` HONHAI)。
  * `STOCK_POLL_MARKET_SEC = 30.0` / `STOCK_POLL_OFFHOURS_SEC = 300.0` / `STOCK_ALERT_STEP_PCT = 2.0`：台股開盤／非開盤更新頻率與 `±2%` 階梯告警門檻。
  * `BRIGHTNESS_SCHEDULE`：各時段背光 PWM 亮度百分比（預設 `07-19` 100%、`19-23` 60%、`23-07` 20%）。
  * `DISPLAY_1` / `DISPLAY_2`：`rotate` 控制旋轉方向（`0`=0°、`1`=順時針 90°、`2`=180°、`3`=順時針 270°）；若紅藍顏色相反將 `bgr` 設為 `True`。

---

### 2. SQLite 資料庫統計查詢工具 (`read_db.py`)
以 Rich 表格呈現測速統計摘要（平均／最高／最低下載與上傳速率）、最近測速明細表，以及網路異常分類統計與明細。

```bash
# 預設顯示最近 20 筆測速與異常紀錄
uv run python read_db.py

# 自訂顯示最近 50 筆紀錄
uv run python read_db.py -n 50

# 指定其他資料庫路徑
uv run python read_db.py --db /path/to/netpulse.db
```

| 參數 | 簡寫 | 預設值 | 說明 |
| :--- | :--- | :--- | :--- |
| `--limit` | `-n` | `20` | 顯示最近測速與異常紀錄的筆數 |
| `--db` | 無 | `~/netpulse-dual/netpulse.db` | 指定要查詢的 SQLite 資料庫路徑 |
| `--help` | `-h` | — | 顯示指令說明 |

---

### 3. 終端機頻寬趨勢繪圖工具 (`plot_db.py`)
使用 `plotext 6.x` 物件導向 API，在終端機繪製最近成功測速的下載（青色）與上傳（洋紅）頻寬折線趨勢圖，支援 `--watch` 定時清屏自動重繪。

```bash
# 單次繪製最近 100 筆成功測速的頻寬趨勢圖
uv run python plot_db.py

# 開啟自動重繪模式（預設每 30 秒刷新一次，按 Ctrl+C 離開）
uv run python plot_db.py --watch

# 繪製最近 50 筆，且每 60 秒自動重繪
uv run python plot_db.py -n 50 --watch -i 60
```

| 參數 | 簡寫 | 預設值 | 說明 |
| :--- | :--- | :--- | :--- |
| `--limit` | `-n` | `100` | 繪製最近成功測速 (`status='OK'`) 的筆數 |
| `--watch` | 無 | `False` | 開啟定時自動重繪模式 |
| `--interval` | `-i` | `30` | `--watch` 模式下的自動重繪間隔（秒） |
| `--db` | 無 | `~/netpulse-dual/netpulse.db` | 指定要讀取的 SQLite 資料庫路徑 |
| `--help` | `-h` | — | 顯示指令說明 |

### 4. Telegram Bot 戰情室告警與遠端控制 (`notifier.py`)
系統支援於雙網卡切換 (`FAILOVER`)、斷線恢復 (`RECOVERED`)、高延遲／掉包 (`HIGH_PING` / `PACKET_LOSS`)、10 分鐘測速低於門檻 (`SPEED DROP`) 及**台股漲跌幅突破 `±2%`/`±4%`/`±6%` 階梯**時，透過 Telegram Bot 非阻塞推播統一戰情室卡片（標題徽章 + `━━━━━━━━━━━━` 分隔線 + `<code>` 等寬對齊數據 + 時間戳記），並於主程式啟動時透過背景 Long Polling 執行緒提供 3 排 Inline Keyboard 遠端控制面板。

1. **建立 `.env` 設定檔**（`.env` 已列於 `.gitignore`，切勿提交至 Git）：
   ```bash
   cp .env.example .env
   nano .env
   ```
   填入你的 Bot Token 與 Chat ID：
   ```dotenv
   TELEGRAM_BOT_TOKEN=your_bot_token_here
   TELEGRAM_CHAT_ID=your_chat_id_here
   ```
2. **調整告警門檻**（`src/netpulse/config.py`）：
   * `ALERT_MIN_DL_MBPS = 50.0` / `ALERT_MIN_UL_MBPS = 20.0`：下載／上傳測速低於門檻觸發 `📉 [SPEED DROP]`。
   * `TELEGRAM_COOLDOWN_SEC = 300.0`：同類型網路品質異常 5 分鐘內不重複推播。
   * `STOCK_ALERT_STEP_PCT = 2.0`：針對加權指數與 4 檔權值股，每個交易日分別記錄最高正階梯與最低負階梯，僅在突破新階梯（例如 `+2%`、`+4%`、`-2%`、`-4%`）時發送 `🚀 [台股強漲警訊]` 或 `🔻 [台股重挫警訊]`，徹底避免盤中震盪洗版。
3. **測試新版戰情室卡片推播是否成功**：
   ```bash
   uv run python -m netpulse.notifier --test
   ```
4. **雙向遠端控制指令與 3 排 Inline Keyboard 選單**：
   啟動 `uv run netpulse` 後，可直接傳送以下指令給 Bot，或點選訊息下方的 3 排互動按鈕：
   * **Row 1**：`[📊 網路狀態]` (`cmd_status`)、`[📈 股市行情]` (`cmd_stock`)
   * **Row 2**：`[🔄 自動輪播]` (`mode_auto`)、`[🌐 鎖定網路]` (`mode_net`)、`[💹 鎖定股市]` (`mode_stock`)
   * **Row 3**：`[☀️ 開啟螢幕]` (`cmd_on`)、`[🌙 關閉螢幕]` (`cmd_off`)

   | 指令 | 對應按鈕 | 功能說明 |
   | :--- | :--- | :--- |
   | `/menu`（或 `/start`） | — | 顯示戰情室遠端控制中心與 3 排 Inline Keyboard 按鈕 |
   | `/status` | `📊 網路狀態` | 回傳活躍網卡與 IP、即時下載／上傳、Ping／Jitter／Loss、最新 10 分鐘測速、TCP 連線、Pi 溫度、目前顯示模式與背光亮度 |
   | `/stock` | `📈 股市行情` | 一次以等寬對齊列出加權指數、台積電、聯發科、台達電、鴻海現價與漲跌幅（附 `🔴`/`🟢` 漲跌圓點） |
   | — | `🔄 自動輪播` / `🌐 鎖定網路` / `💹 鎖定股市` | 即時切換雙螢幕顯示模式（`AUTO` / `NET` / `STOCK`）；雙網卡全斷線時仍會自動切回網路告警 |
   | `/on` | `☀️ 開啟螢幕` | 重新開啟雙螢幕並恢復目前時段的自動調光排程 |
   | `/off` | `🌙 關閉螢幕` | 立即將雙螢幕 PWM 背光設為 `0%`，由主迴圈清為全黑並暫停渲染以節省 CPU |

   * **安全性限制**：控制器會嚴格比對來源 `chat_id` 是否與 `.env` 中的 `TELEGRAM_CHAT_ID` 一致，不符者一律忽略。
   * **手動關閉優先於自動調光排程**：透過 `/off` 或 `[🌙 關閉螢幕]` 關閉螢幕後，即使時間跨入下一個 `BRIGHTNESS_SCHEDULE` 時段也不會自動喚醒螢幕，必須手動執行 `/on` 或點選 `[☀️ 開啟螢幕]` 才會恢復顯示與排程調光；此時終端機儀表板底部會同步顯示 `PWM: OFF (TG)`。

---

## 🗄️ SQLite 資料庫結構與虛擬環境查詢

資料庫採用 `WAL`（Write-Ahead Logging）模式，包含兩張資料表：
* **`speedtests`**：`id`, `timestamp`, `dl_mbps`, `ul_mbps`, `server`, `status` (`OK` / `ERROR`)
* **`anomalies`**：`id`, `timestamp`, `event_type` (`DOWN` / `HIGH_PING` / `PACKET_LOSS` / `FAILOVER`), `ping_ms`, `jitter_ms`, `loss_pct`, `detail`

若系統未安裝 `sqlite3` 指令，可直接在虛擬環境內透過 Python 查詢：

```bash
# 快速列出最近 5 筆測速紀錄
uv run python -c "import sqlite3; con = sqlite3.connect('netpulse.db'); print('\n'.join(map(str, con.execute('SELECT * FROM speedtests ORDER BY id DESC LIMIT 5'))))"

# 快速列出最近 5 筆異常紀錄
uv run python -c "import sqlite3; con = sqlite3.connect('netpulse.db'); print('\n'.join(map(str, con.execute('SELECT * FROM anomalies ORDER BY id DESC LIMIT 5'))))"

# 進入 Python 3.13 內建互動式 SQLite CLI
uv run python -m sqlite3 ~/netpulse-dual/netpulse.db
```

---

## 🔄 雙網卡容錯切換 (Failover) 驗證方式

1. **確認雙路由存在**：執行 `ip route`，應能看到 `eth0`（metric 較低）與 `wlan0`（metric 較高）兩條預設路由。
2. **測試有線斷線切換**：執行 `uv run netpulse` 後拔除網路線，1~2 秒內螢幕 1 左上角應從 `ETH0` 切換為 `WLAN0` 並顯示 Wi-Fi IP 與即時流量；插回網路線後自動切回 `ETH0`。
3. **測試雙斷線告警**：拔除網路線並執行 `sudo nmcli radio wifi off`，螢幕 1 應立即顯示紅色 `ERROR` / `ALL DOWN` 與 `ERR`；測試完畢執行 `sudo nmcli radio wifi on` 恢復。

---

## ⚙️ 開機自動啟動 (`systemd`)

建立服務檔 `/etc/systemd/system/netpulse.service`（以使用者 `dmliu` 為例）：

```ini
[Unit]
Description=NetPulse Dual ST7789 Network Monitor
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=dmliu
WorkingDirectory=/home/dmliu/netpulse-dual
EnvironmentFile=/home/dmliu/netpulse-dual/.env
ExecStart=/home/dmliu/.local/bin/uv run netpulse
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

啟用並啟動服務：
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now netpulse.service
sudo systemctl status netpulse.service
```

---

## 🛠️ 開發紅線與常見問題排查（踩坑紀錄）

1. **螢幕 1 雪花屏**：
   * 並聯雙螢幕若將 SPI 設為 40MHz 容易因訊號衰減導致漏接初始化指令，本專案已固定為 **`16_000_000` Hz** 並在兩片螢幕初始化間加入 `0.1s` 緩衝。若仍雪花，請重點檢查螢幕 1 的 `CS (GPIO 8)`、`DC (GPIO 25)`、`RST (GPIO 27)` 杜邦線。
2. **`luma.lcd` `st7789` 不支援 `bgr` 參數**：
   * 初始化 `st7789()` 時不可傳入 `bgr=cfg.bgr`（會引發 `TypeError`）。本專案改由 `display.py` 透過 Pillow `Image.merge("RGB", (b, g, r))` 處理。
3. **`speedtest-cli` 回傳 HTTP 403 Forbidden**：
   * 舊版 `speedtest-cli` 已被 Ookla 封鎖，本專案已移除該套件，全面改用內建 `urllib.request` 呼叫 `speed.cloudflare.com`。
4. **結束程式時 `PWM.__del__` 出現 `NoneType` 錯誤**：
   * `rpi-lgpio` 在 `GPIO.cleanup()` 時會先清空底層 `_chip`，若 PWM 物件尚未被回收就會在 `__del__()` 報錯。`display.py` 的 `shutdown()` 必須先 `pwm.stop()`、將屬性與迴圈區域變數設為 `None` 並呼叫 `gc.collect()`，最後才執行 `GPIO.cleanup()`。
5. **`plotext 6.x` API 變更與中文框線錯位**：
   * `plotext 6.x` 已移除 `plt.plot()`、`plt.theme()`、`plt.clf()`，必須使用 `fig = plt.figure`、`fig.clear()`、`fig.signal(...).lines()`、`fig.draw()`、`fig.show()`；且圖表標題與座標軸標籤需維持全英文以避免終端機框線錯位。

---

## 🤖 Antigravity CLI (`agy`) 多檔案開發工作流

本專案支援使用 Antigravity CLI 進行跨檔案重構與維護：
* **`ANTIGRAVITY.md`（專案根目錄）**：常駐規範檔，記錄上述硬體腳位、套件版本與 `NEVER / ALWAYS` 紅線。
* **`tasks/*.md`**：單次多檔案修改任務規格書（包含 `<goal>`、`<targets>`、`<workflow>`、`<verification>`）。

**常用指令**：
```bash
cd ~/netpulse-dual

# 互動模式（逐項審查 Diff）
agy
# 進入後輸入：請先閱讀 @ANTIGRAVITY.md，並依照 @tasks/upgrade_netpulse.md 完成修改與驗證。

# 無頭批次模式
agy -p "請閱讀 ANTIGRAVITY.md 與 tasks/upgrade_netpulse.md，依序完成所有多檔案修改並執行語法驗證。" --auto-approve

# 語法驗證指令
uv run python -m py_compile src/netpulse/*.py read_db.py plot_db.py
```
