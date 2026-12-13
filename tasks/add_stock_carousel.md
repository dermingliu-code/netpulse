---
task: add-stock-carousel-and-telegram-v2
scope: multi-file
---

<goal>
在現有 `netpulse-dual` 專案基礎上，整合即時台股大盤與重點權值股監控，實作「網路監控 / 股市行情」雙螢幕智慧輪播機制，並全面改寫 Telegram 推播版面與遠端控制選單。所有實作必須嚴格遵守根目錄 `ANTIGRAVITY.md` 的硬體與開發紅線。
</goal>

<targets>
- `src/netpulse/config.py`
- `src/netpulse/stock_collector.py` (新增)
- `src/netpulse/renderer.py`
- `src/netpulse/notifier.py`
- `src/netpulse/terminal_ui.py`
- `src/netpulse/main.py`
- `README.md`
</targets>

<workflow>
1. 參數與配色設定 (`src/netpulse/config.py`)：
   - 新增輪播與顯示模式常數：
     - `DISPLAY_MODE_DEFAULT = "AUTO"`（支援 `"AUTO"` / `"NET"` / `"STOCK"`）
     - `CAROUSEL_NET_SEC = 15.0`（網路模式停留秒數）
     - `CAROUSEL_STOCK_ITEM_SEC = 5.0`（螢幕 2 每檔個股停留秒數，4 檔共 20 秒）
   - 新增股市追蹤設定：
     - `STOCK_INDEX_SYMBOL = ("^TWII", "TAIEX")`
     - `STOCK_WATCHLIST = [("2330.TW", "TSMC"), ("2454.TW", "MTK"), ("2308.TW", "DELTA"), ("2317.TW", "HONHAI")]`
     - `STOCK_POLL_MARKET_SEC = 30.0`（台股開盤時段 08:55-13:35 每 30 秒更新）
     - `STOCK_POLL_OFFHOURS_SEC = 300.0`（非開盤時段每 5 分鐘更新）
     - `STOCK_ALERT_STEP_PCT = 2.0`（漲跌幅達 ±2%、±4%、±6% 階梯觸發 Telegram 告警）
   - 於 `COLORS` 補充台股專用色（紅漲綠跌）：
     - `"stock_up": "#FF3366"`、`"stock_down": "#00FF9D"`、`"stock_flat": "#94A3B8"`

2. 即時股市採集模組 (`src/netpulse/stock_collector.py`，新增)：
   - **NEVER** 安裝 `yfinance` 或 `pandas`（避免 ARM64 編譯耗時與高記憶體佔用）；一律使用 Python 內建 `urllib.request` + `json` 呼叫 Yahoo Finance v8 Chart API：
     `https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?interval=5m&range=1d`（加上標準瀏覽器 `User-Agent` Header，timeout 設為 8 秒）。
   - 定義 `StockQuote` dataclass：`symbol`, `name`, `price`, `prev_close`, `change`, `change_pct`, `day_high`, `day_low`, `volume`, `intraday_closes` (`list[float]`), `market_state` (`"REGULAR"` / `"CLOSED"`), `updated_at` (`str`)。
   - 定義 `StockSnapshot` dataclass：`index: StockQuote | None`, `stocks: dict[str, StockQuote]`, `last_sync: str`。
   - 建立 `StockCollector` 類別（接收 `notifier` 實例），於獨立背景 `daemon=True` 執行緒定期抓取大盤與 4 檔個股：
     - 單檔抓取失敗時保留前一次有效快取，不可清空畫面或中斷迴圈。
     - **±2% 階梯式告警邏輯**：針對大盤與 4 檔個股，計算 `tier = int(change_pct / STOCK_ALERT_STEP_PCT)`（正數無條件捨去、負數向零取整，例如 `+2.3% -> +1`、`-4.1% -> -2`）。每個交易日（依日期字串重置）記錄各股已告警的最高正階梯與最低負階梯，僅在突破新階梯（`|tier| >= 1` 且未曾發送該階梯）時呼叫 `notifier.send_stock_alert(quote)`，徹底避免洗版。
   - 提供 `start()`、`stop()`、`get_snapshot() -> StockSnapshot`。

3. 雙螢幕股市渲染與輪播進度 (`src/netpulse/renderer.py`)：
   - 保留既有 `render_screen_1(snap)` 與 `render_screen_2(snap)`（網路模式），並在頂部或底部加入極細微的 2px 模式進度條（青色），視覺化目前輪播倒數進度。
   - **文字相容性**：ST7789 使用 `JetBrainsMono` 英數等寬字型，所有螢幕標籤使用英文簡稱與代號（`TAIEX`, `2330 TSMC`, `2454 MTK`, `2308 DELTA`, `2317 HONHAI`），避免中文缺字方塊。
   - 新增 `render_stock_index(quote: StockQuote | None, progress: float) -> Image.Image`（**螢幕 1 股市模式**）：
     - 頂部狀態列：`TAIEX ^TWII` + 盤中/收盤徽章 (`OPEN` 綠 / `CLOSED` 灰) + 更新時間。
     - 中央核心區：超大字體顯示目前指數，右側或下方以台股紅漲綠跌配色顯示漲跌點數與百分比（如 `+185.4 (+0.82%)`），並標示今日最高 `H` / 最低 `L`。
     - 底部圖表區：繪製當日 `intraday_closes` 走勢折線圖，加上昨收虛線參考基準線（`prev_close`），折線依漲跌著色。
   - 新增 `render_stock_quote(quote: StockQuote | None, idx: int, total: int, progress: float) -> Image.Image`（**螢幕 2 個股輪播模式**）：
     - 頂部狀態列：股票代號與簡稱（如 `2330 TSMC`）+ 右側輪播頁碼點或 `[1/4]` 標示。
     - 中央核心區：大字體即時股價 + 紅漲綠跌漲跌幅徽章（若 `|change_pct| >= 2.0` 加上醒目外框強調）+ `H` / `L` 與成交量簡寫（如 `24.5K`）。
     - 底部圖表區：當日走勢折線圖與昨收參考線。

4. Telegram 版面全面改寫與選單擴充 (`src/netpulse/notifier.py`)：
   - 全面重構 HTML 訊息版面，統一採用「標題徽章 + 分隔線 `━━━━━━━━━━━━` + `<code>` 等寬對齊數據 + 時間戳記」的專業戰情室卡片風格：
     - **網路告警卡片**（Failover / Recovered / High Ping / Speed Drop）：清楚呈現狀態標籤、事件摘要、關鍵數值與發生時間。
     - **股市 ±2% 異動警訊卡片 (`send_stock_alert`)**：標題依漲跌顯示 `🚀 [台股強漲警訊]` 或 `🔻 [台股重挫警訊]`，內文列出股票中文名與代號（Telegram 原生支援中文，例如 `台積電 (2330.TW)`）、現價、漲跌點數與幅度、當日高低點、昨收價與時間。
     - **即時網路狀態卡片 (`/status`)**：整合活躍網卡、IP、即時下載/上傳、Ping/Jitter/Loss、最新 10 分鐘測速、TCP 連線、Pi 溫度、目前顯示模式與背光亮度。
     - **即時股市總覽卡片 (`/stock`)**：一次以等寬對齊呈現 `加權指數`、`台積電`、`聯發科`、`台達電`、`鴻海` 的現價與漲跌幅（附紅綠圓點 `🔴`/`🟢`）。
   - 擴充 `INLINE_MENU` 為 3 排專業控制面板：
     - Row 1：`[📊 網路狀態]` (`cmd_status`)、`[📈 股市行情]` (`cmd_stock`)
     - Row 2：`[🔄 自動輪播]` (`mode_auto`)、`[🌐 鎖定網路]` (`mode_net`)、`[💹 鎖定股市]` (`mode_stock`)
     - Row 3：`[☀️ 開啟螢幕]` (`cmd_on`)、`[🌙 關閉螢幕]` (`cmd_off`)
   - 同步支援文字指令：`/menu`、`/status`、`/stock`、`/on`、`/off`。

5. 主迴圈輪播排程與終端機同步 (`src/netpulse/main.py`, `src/netpulse/terminal_ui.py`)：
   - 在 `main.py` 整合 `StockCollector` 與執行緒安全的 `display_mode`（`AUTO` / `NET` / `STOCK`）。
   - **輪播排程邏輯**：
     - 優先權 1：若 `net_snap.interface == "ERROR"`（雙網卡皆斷線），強制顯示網路模式以立即呈現紅色 `ERROR` 告警。
     - 優先權 2：若 `display_mode == "NET"`，固定顯示網路模式；若 `display_mode == "STOCK"`，固定顯示股市模式（螢幕 1 大盤、螢幕 2 每 5 秒輪播 4 檔個股）。
     - 優先權 3：若 `display_mode == "AUTO"`，以 `15 秒網路 -> 20 秒股市（4 檔個股各 5 秒）` 循環輪播。
   - 更新 `terminal_ui.py`：在 Footer 顯示目前輪播模式（`MODE: AUTO [NET]` / `MODE: AUTO [STOCK]`）與大盤即時點數摘要，維持 Rich 全螢幕整齊排版。

6. 文件更新 (`README.md`)：
   - 補充股市輪播機制、追蹤標的、±2% 告警規則與新版 Telegram 控制選單說明。
</workflow>

<verification>
1. 執行 `uv run python -m py_compile src/netpulse/*.py read_db.py plot_db.py` 必須零錯誤。
2. 執行單行測試驗證 `StockCollector` 可成功抓取 `^TWII` 與 `2330.TW` 報價並印出結果：
   `uv run python -c "from netpulse.stock_collector import StockCollector; c = StockCollector(None); q = c._fetch_quote('^TWII', 'TAIEX'); print(q.name, q.price, q.change_pct)"`
3. 執行 `uv run python -m netpulse.notifier --test` 確認新版 Telegram 卡片格式發送正常。
4. 執行 `git status` 確認 `.env` 與 `netpulse.db*` 皆未被追蹤，並列出修改摘要。
</verification>
