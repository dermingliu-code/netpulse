---
task: add-telegram-alerts
scope: multi-file
---

<goal>
為 netpulse-dual 整合非阻塞式 Telegram Bot 告警系統，當發生雙網卡切換 (Failover)、斷線恢復、持續高延遲/掉包，或 10 分鐘 Cloudflare 測速低於門檻時自動推播通知，並嚴格遵守根目錄 `ANTIGRAVITY.md` 的所有開發規範。
</goal>

<targets>
- `.gitignore`
- `.env.example` (新增)
- `pyproject.toml`
- `src/netpulse/config.py`
- `src/netpulse/notifier.py` (新增)
- `src/netpulse/collector.py`
- `README.md`
</targets>

<workflow>
1. 套件與資安設定：
   - 執行 `uv add python-dotenv` 以載入 `.env` 環境變數。
   - 確認 `.gitignore` 已加入 `.env`，**NEVER** 將真實 Token 或 Chat ID 寫死在程式碼中。
   - 新增 `.env.example`，範本包含：
     - `TELEGRAM_BOT_TOKEN=your_bot_token_here`
     - `TELEGRAM_CHAT_ID=your_chat_id_here`

2. 參數設定 (`src/netpulse/config.py`)：
   - 啟動時透過 `dotenv.load_dotenv()` 讀取專案根目錄 `.env`。
   - 新增以下設定常數：
     - `TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")`
     - `TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")`
     - `TELEGRAM_ENABLED = bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)`
     - `TELEGRAM_COOLDOWN_SEC = 300.0`（同類型品質異常 5 分鐘內不重複推播）
     - `ALERT_MIN_DL_MBPS = 50.0`（下載降速告警門檻）
     - `ALERT_MIN_UL_MBPS = 20.0`（上傳降速告警門檻）

3. 通知模組 (`src/netpulse/notifier.py`)：
   - 建立 `TelegramNotifier` 類別，使用 Python 內建 `urllib.request` 呼叫 Telegram Bot API (`https://api.telegram.org/bot{token}/sendMessage`，`parse_mode="HTML"`，`timeout=5`)，不額外安裝重量級套件。
   - 所有推播皆透過背景 `threading.Thread(..., daemon=True)` 非同步送出，**ALWAYS** 捕捉所有網路例外，確保 Telegram API 逾時或斷網時絕不阻塞雙 ST7789 畫面與採集迴圈。
   - 實作依 `event_key` 分類的冷卻時間檢查（`bypass_cooldown=True` 可用於 Failover / 恢復通知等關鍵事件）。
   - 提供 `if __name__ == "__main__":` 支援 `--test` 參數，方便直接測試推播是否成功。

4. 採集層整合 (`src/netpulse/collector.py`)：
   - 在 `NetworkCollector.__init__` 初始化 `self._notifier = TelegramNotifier()`。
   - **網卡切換與恢復 (`_traffic_loop`)**：
     - 當 `eth0 -> wlan0` 切換時，立即發送 `⚠️ [FAILOVER]` 告警（顯示新介面與 IP）。
     - 當從 `ERROR` 或 `wlan0` 恢復回 `eth0` 時，立即發送 `✅ [RECOVERED]` 通知（若先前雙斷線，恢復連線後會自動送出此復原訊息）。
   - **品質異常 (`_ping_loop`)**：
     - 當觸發 `HIGH_PING` 或 `PACKET_LOSS` 寫入 SQLite 時，同步呼叫 `self._notifier.send(...)`（受 `TELEGRAM_COOLDOWN_SEC` 冷卻保護）。
   - **降速告警 (`_speedtest_loop`)**：
     - 每次 Cloudflare 10 分鐘測速完成後，若 `dl_rounded < ALERT_MIN_DL_MBPS` 或 `ul_rounded < ALERT_MIN_UL_MBPS`，發送 `📉 [SPEED DROP]` 告警，列出實測速率與設定門檻。

5. 文件同步 (`README.md`)：
   - 補充 `.env` 設定步驟、`ALERT_MIN_DL_MBPS` / `ALERT_MIN_UL_MBPS` 門檻說明，以及 `uv run python -m netpulse.notifier --test` 測試指令。
   - 若使用 `systemd`，於範例中補充 `EnvironmentFile=/home/dmliu/netpulse-dual/.env`。
</workflow>

<verification>
1. 執行 `uv run python -m py_compile src/netpulse/*.py read_db.py plot_db.py` 必須零錯誤。
2. 執行 `uv run python -m netpulse.notifier --help` 確認測試入口正常運作。
3. 執行 `git status` 確認 `.env` 與 `netpulse.db*` 皆未被追蹤，並列出所有新增與修改摘要。
</verification>
