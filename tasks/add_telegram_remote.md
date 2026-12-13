---
task: add-telegram-remote-control
scope: multi-file
---

<goal>
在現有 `netpulse-dual` 與 `notifier.py` 的基礎上，新增輕量級 Telegram 雙向遠端控制功能，支援 Inline Keyboard 選單與 `/menu`、`/status`、`/on`、`/off` 指令，可遠端查詢即時網路狀態及開關雙 ST7789 螢幕，並嚴格遵守根目錄 `ANTIGRAVITY.md` 的所有開發規範。
</goal>

<targets>
- `src/netpulse/display.py`
- `src/netpulse/notifier.py`
- `src/netpulse/terminal_ui.py`
- `src/netpulse/main.py`
- `README.md`
</targets>

<workflow>
1. 螢幕電源狀態管理 (`src/netpulse/display.py`)：
   - 新增執行緒安全的狀態旗標 `self._screen_enabled = True` 與 `self._need_clear = False`（以 `threading.Lock` 保護）。
   - 新增方法 `set_screen_power(enabled: bool) -> None`：
     - 當 `enabled=False`：設定 `_screen_enabled = False`、`_need_clear = True`，並立即將 `pwm1`、`pwm2` 佔空比設為 `0`。
     - 當 `enabled=True`：設定 `_screen_enabled = True`、`_need_clear = False`，並立即將 `pwm1`、`pwm2` 恢復為目前時段的排程亮度。
   - 新增屬性 `is_screen_enabled -> bool` 與方法 `consume_clear_flag() -> bool`。
   - 修改 `update_brightness() -> int`：若 `not self._screen_enabled`，直接回傳 `0`（手動關閉優先權高於時間排程，排程不可自動喚醒螢幕）。
   - **NEVER** 在背景執行緒直接呼叫 `disp1.display()` 或 `disp2.display()`；黑屏清除動作必須透過 `consume_clear_flag()` 交由 `main.py` 主迴圈執行，確保 SPI0 零衝突。

2. Telegram 雙向輪詢與選單控制 (`src/netpulse/notifier.py`)：
   - 不新增任何第三方套件，沿用內建 `urllib.request`、`json`、`threading`。
   - 新增 `TelegramRemoteController` 類別（接收 `get_snapshot` 與 `set_screen_power` 回呼函式，以及 `is_screen_enabled` 查詢函式）：
     - 若 `not TELEGRAM_ENABLED`，`start()` 直接略過不啟動執行緒。
     - 啟動背景 `daemon=True` 執行緒執行 `getUpdates` Long Polling（`timeout=25`、HTTP timeout `30` 秒、捕捉所有例外並於失敗時等待 5 秒重試，絕不中斷主程式）。
     - **安全性**：嚴格驗證 `str(chat_id) == str(TELEGRAM_CHAT_ID)`，不符者直接忽略。
     - **選單設計**：定義共用 `INLINE_MENU`（Inline Keyboard），包含三顆按鈕：
       - `[📊 即時狀態]` (`callback_data="cmd_status"`)
       - `[🌙 關閉螢幕]` (`callback_data="cmd_off"`)
       - `[☀️ 開啟螢幕]` (`callback_data="cmd_on"`)
     - **指令與回呼處理**：
       - `/menu` 或 `/start`：回傳控制面板訊息並附上 `INLINE_MENU`。
       - `/status` 或 `cmd_status`：組裝 HTML 格式狀態報告（活躍網卡與 IP、即時下載/上傳、Ping/Jitter/Loss、最新 10 分鐘最大頻寬、TCP 連線數、Pi 溫度、螢幕開關狀態），並附上 `INLINE_MENU`。
       - `/off` 或 `cmd_off`：呼叫 `set_screen_power(False)`，回傳「🌙 雙螢幕已關閉（背光 0%）」，並附上 `INLINE_MENU`。
       - `/on` 或 `cmd_on`：呼叫 `set_screen_power(True)`，回傳「☀️ 雙螢幕已開啟（恢復自動調光）」，並附上 `INLINE_MENU`。
     - 處理 `callback_query` 時必須呼叫 `answerCallbackQuery` 消除按鈕轉圈狀態。
   - 提供 `stop()` 方法設定 `_stop_event`，讓程式退出時能優雅結束。

3. 主程式與終端機同步 (`src/netpulse/main.py`, `src/netpulse/terminal_ui.py`)：
   - 在 `main.py` 初始化並啟動 `TelegramRemoteController`，於 `finally` 區塊呼叫 `stop()`。
   - 主迴圈每秒檢查螢幕狀態：
     - 若 `displays.is_screen_enabled` 為 `True`：正常渲染並呼叫 `displays.update(img1, img2)`。
     - 若 `displays.is_screen_enabled` 為 `False`：若 `displays.consume_clear_flag()` 為 `True`，推送一次全黑畫面至雙螢幕後，之後迴圈略過 `renderer` 與 `displays.update()` 以節省 CPU。
   - 在 `terminal_ui.py` 的 Footer 顯示 PWM 亮度時，若亮度為 `0` 且為手動關閉，顯示 `PWM Backlight: OFF (Telegram)`。

4. 文件更新 (`README.md`)：
   - 補充 Telegram 遠端控制指令（`/menu`、`/status`、`/on`、`/off`）與手動關閉優先於自動調光排程的行為說明。
</workflow>

<verification>
1. 執行 `uv run python -m py_compile src/netpulse/*.py read_db.py plot_db.py` 必須零錯誤。
2. 執行 `uv run python -m netpulse.notifier --test` 確認既有推播功能未受影響。
3. 執行 `git status` 確認沒有 `.env` 或 `netpulse.db*` 被誤追蹤，並列出所有修改檔案摘要。
</verification>
