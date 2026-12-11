---
task: upgrade-netpulse-telemetry
scope: multi-file
---

<goal>
完整升級並同步 netpulse-dual 專案的所有功能、錯誤修復與文件，並嚴格遵守根目錄 `ANTIGRAVITY.md` 的所有規範。
</goal>

<targets>
- `pyproject.toml`
- `.gitignore`
- `README.md`
- `src/netpulse/config.py`
- `src/netpulse/storage.py`
- `src/netpulse/collector.py`
- `src/netpulse/display.py`
- `src/netpulse/renderer.py`
- `src/netpulse/terminal_ui.py`
- `src/netpulse/main.py`
- `read_db.py`
- `plot_db.py`
</targets>

<workflow>
1. 套件與 Git 清理：
   - 執行 `uv remove speedtest-cli`（若仍存在），確認已安裝 `rich` 與 `plotext`。
   - 確認 `.gitignore` 已排除 `netpulse.db`、`netpulse.db-shm`、`netpulse.db-wal`。
2. 資料庫層 (`storage.py`)：
   - 維持執行緒安全的 SQLite WAL 模式模組，包含 `speedtests` 與 `anomalies` 兩張表。
3. 採集與雙網卡容錯層 (`config.py`, `collector.py`)：
   - 設定 `INTERFACE_PRIORITY = ("eth0", "wlan0")`，每秒動態檢查活躍介面與有效 IPv4（排除 `169.254.x.x`）。
   - 有線斷線立即切換至 Wi-Fi 並重置流量計數器，寫入 `FAILOVER` 紀錄；雙斷線時回傳 `("ERROR", "ALL DOWN")`。
   - 透過 `speed.cloudflare.com/__down` (25MB) 與 `/__up` (10MB) 每 10 分鐘測速一次並寫入 `speedtests`。
   - Ping 逾時、高於 80ms 或掉包時（含 60 秒冷卻）寫入 `anomalies`。
4. 硬體與 PWM 層 (`display.py`)：
   - 使用 1000Hz PWM 依 `BRIGHTNESS_SCHEDULE` 調整雙螢幕背光亮度。
   - `shutdown()` 必須先歸零並 `stop()` PWM、清空實例屬性與迴圈區域變數 `pwm = None`，再執行 `gc.collect()` 與 `GPIO.cleanup()`。
5. 視覺與終端機 (`renderer.py`, `terminal_ui.py`, `main.py`)：
   - 螢幕 1 圖表區左上角顯示最新最大頻寬；當 `interface == "ERROR"` 時，狀態列與速率區改為紅色 `ERROR` / `ALL DOWN` 與 `ERR`。
   - 終端機使用 `rich.live.Live(screen=True)` 同步顯示所有遙測數據與 PWM 亮度。
6. 獨立分析工具與文件 (`read_db.py`, `plot_db.py`, `README.md`)：
   - `read_db.py` 以 Rich 表格顯示統計與最近 20 筆紀錄（支援 `-n`、`--db`）。
   - `plot_db.py` 使用 `plotext 6.x` API（`fig = plt.figure`）繪製最近 100 筆頻寬趨勢圖（支援 `-n`、`--watch`、`-i`、`--db`），圖表標籤維持全英文。
   - 確保 `README.md` 完整涵蓋環境、接線、安裝、指令參數、SQLite、Failover 測試、systemd 與排查紀錄。
</workflow>

<verification>
1. 執行 `uv run python -m py_compile src/netpulse/*.py read_db.py plot_db.py` 必須零錯誤。
2. 執行 `uv run python read_db.py --help` 與 `uv run python plot_db.py --help` 確認參數解析正常。
3. 執行 `git status` 確認沒有 `netpulse.db*` 檔案被誤追蹤，並列出所有更新摘要。
</verification>
