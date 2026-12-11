# ⚡ NetPulse Dual (`netpulse-dual`)

專為 **Raspberry Pi 4B** 與 **雙 1.54 吋 ST7789 (240×240)** 打造的 NOC（網路維運中心）級即時網路監控、品質分析與頻寬測速系統。

---

## ✨ 核心功能與視覺分工

系統採用深色高對比科技風格（深空藍黑底 `#0B0F19`、青色 `#00F0FF` 下載、洋紅 `#FF2A85` 上傳、翡翠綠 `#00FF9D` 優良、警示紅 `#FF3366` 異常）：

| 顯示介面 | 負責模組 | 顯示內容 |
| :--- | :--- | :--- |
| **螢幕 1 (SPI0.0)** | **即時流量儀表板**<br>(Live Throughput) | • 頂部狀態列：活躍網卡 (`ETH0`/`WLAN0`/`ERROR`)、IPv4 位址、連線指示燈<br>• 中央核心區：即時下載 (`DOWN`) 與上傳 (`UP`) 速率（自動縮放 B/s、KB/s、MB/s）<br>• 底部圖表區：60 秒雙色即時流量折線圖、即時峰值 (`PK`) 與 10 分鐘最大頻寬 (`MAX`) |
| **螢幕 2 (SPI0.1)** | **網路品質與遙測**<br>(Quality & Telemetry) | • 頂部狀態列：探測目標 (`1.1.1.1`)、網路健康度徽章 (`OPTIMAL` / `WARN` / `DOWN`)<br>• 中央指標卡：即時延遲 (`PING`)、抖動 (`JITTER`)、封包遺失率 (`LOSS`)<br>• 底部圖表區：延遲歷史長條圖（依延遲高低變色）＋ 活躍 TCP 連線數與 Pi 溫度 |
| **終端機 (Rich UI)** | **全螢幕同步儀表板** | • 同步呈現雙螢幕所有數據、Unicode 延遲波形、Cloudflare 測速狀態與 PWM 背光百分比 |

### 進階系統機制
* **雙網卡自動容錯切換 (Failover)**：每秒偵測介面與有效 IPv4（排除 `169.254.x.x`），優先監控有線網路 (`eth0`)，斷線時 1 秒內自動切換至無線網路 (`wlan0`) 並重置流量計數器；僅當雙介面皆斷線時顯示紅色 `ERROR` / `ALL DOWN`。
* **每 10 分鐘自動最大頻寬測試**：獨立背景執行緒透過 Cloudflare 官方端點 (`speed.cloudflare.com/__down` 25MB、`/__up` 10MB) 實測最大下載/上傳速率，不阻塞即時畫面。
* **時間排程 PWM 自動調光**：透過 `GPIO 24`、`GPIO 17` 輸出 1000Hz PWM，依日間/晚間/深夜自動調整雙螢幕亮度。
* **SQLite (WAL 模式) 持久化紀錄**：自動記錄每次頻寬測試、介面切換 (`FAILOVER`) 與網路異常 (`DOWN` / `HIGH_PING` / `PACKET_LOSS`)，支援背景寫入與前台同步查詢不鎖死。
* **非阻塞式 Telegram Bot 告警**：透過背景執行緒與內建 `urllib.request` 推播網卡切換 (`FAILOVER`)、斷線復原 (`RECOVERED`)、持續高延遲/掉包與頻寬降速 (`SPEED DROP`) 通知，絕不阻塞雙螢幕與採集迴圈。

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
        ├── config.py       # 硬體腳位、SPI 頻率、網卡優先權、亮度排程、告警門檻與配色
        ├── storage.py      # SQLite WAL 模式讀寫封裝 (speedtests / anomalies)
        ├── notifier.py     # 非阻塞式 Telegram Bot 告警推播模組與 --test 測試入口
        ├── collector.py    # 背景執行緒：流量、Ping/Jitter、Failover、Cloudflare 測速與告警觸發
        ├── display.py      # 雙 ST7789 驅動、PWM 調光與安全釋放管理
        ├── renderer.py     # Pillow 240x240 雙螢幕 UI 繪圖引擎
        ├── terminal_ui.py  # Rich 全螢幕終端機同步儀表板
        └── main.py         # 主迴圈與訊號處理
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

### 4. Telegram Bot 告警設定與測試 (`notifier.py`)
系統支援於雙網卡切換 (`FAILOVER`)、斷線恢復 (`RECOVERED`)、高延遲／掉包 (`HIGH_PING` / `PACKET_LOSS`) 與 10 分鐘測速低於門檻 (`SPEED DROP`) 時透過 Telegram Bot 非阻塞推播通知。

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
   * `ALERT_MIN_DL_MBPS = 50.0`：下載測速低於此值觸發 `📉 [SPEED DROP]`。
   * `ALERT_MIN_UL_MBPS = 20.0`：上傳測速低於此值觸發 `📉 [SPEED DROP]`。
   * `TELEGRAM_COOLDOWN_SEC = 300.0`：同類型品質異常 5 分鐘內不重複推播。
3. **測試推播是否成功**：
   ```bash
   uv run python -m netpulse.notifier --test
   ```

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
