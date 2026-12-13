from __future__ import annotations

import argparse
import html
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable

from .config import (
    DISPLAY_MODE_DEFAULT,
    STOCK_INDEX_SYMBOL,
    STOCK_WATCHLIST,
    STOCK_ZH_NAMES,
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    TELEGRAM_COOLDOWN_SEC,
    TELEGRAM_ENABLED,
)

if TYPE_CHECKING:
    from .collector import NetworkSnapshot
    from .stock_collector import StockQuote, StockSnapshot

DIVIDER = "━━━━━━━━━━━━"

INLINE_MENU: dict[str, Any] = {
    "inline_keyboard": [
        [
            {"text": "📊 網路狀態", "callback_data": "cmd_status"},
            {"text": "📈 股市行情", "callback_data": "cmd_stock"},
        ],
        [
            {"text": "🔄 自動輪播", "callback_data": "mode_auto"},
            {"text": "🌐 鎖定網路", "callback_data": "mode_net"},
            {"text": "💹 鎖定股市", "callback_data": "mode_stock"},
        ],
        [
            {"text": "☀️ 開啟螢幕", "callback_data": "cmd_on"},
            {"text": "🌙 關閉螢幕", "callback_data": "cmd_off"},
        ],
    ]
}

_MODE_LABELS: dict[str, str] = {
    "AUTO": "🔄 自動輪播 (AUTO)",
    "NET": "🌐 鎖定網路 (NET)",
    "STOCK": "💹 鎖定股市 (STOCK)",
}


def _fmt_bps(bps: float) -> str:
    if bps >= 1024 * 1024:
        return f"{bps / (1024 * 1024):.2f} MB/s"
    if bps >= 1024:
        return f"{bps / 1024:.1f} KB/s"
    return f"{bps:.0f} B/s"


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _pad_zh(text: str, width: int = 4) -> str:
    """以全形空白補齊中文字串寬度，確保 Telegram 等寬區塊對齊"""
    pad = max(0, width - len(text))
    return text + ("\u3000" * pad)


def _fmt_kv_block(rows: list[tuple[str, str]], label_width: int = 8) -> str:
    lines = [
        f"{label:<{label_width}} : {html.escape(value)}"
        for label, value in rows
    ]
    return "<code>" + "\n".join(lines) + "</code>"


def _stock_dot(change: float) -> str:
    if change > 0:
        return "🔴"
    if change < 0:
        return "🟢"
    return "⚪"


def _zh_stock_name(symbol: str, fallback: str = "") -> str:
    return STOCK_ZH_NAMES.get(symbol, fallback or symbol)


class TelegramNotifier:
    """非阻塞式 Telegram Bot 告警推播器（使用內建 urllib.request）"""

    def __init__(
        self,
        token: str = TELEGRAM_BOT_TOKEN,
        chat_id: str = TELEGRAM_CHAT_ID,
        cooldown_sec: float = TELEGRAM_COOLDOWN_SEC,
    ) -> None:
        self._token = token.strip()
        self._chat_id = chat_id.strip()
        self._enabled = bool(self._token and self._chat_id)
        self._cooldown_sec = cooldown_sec
        self._lock = threading.Lock()
        self._last_sent: dict[str, float] = {}

    @property
    def enabled(self) -> bool:
        return self._enabled

    def _post_message(
        self,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        if not self._enabled:
            return False, "Telegram 尚未啟用（缺少 TELEGRAM_BOT_TOKEN 或 TELEGRAM_CHAT_ID）"

        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        body_obj: dict[str, Any] = {
            "chat_id": self._chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            body_obj["reply_markup"] = reply_markup
        payload = json.dumps(body_obj).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "NetPulse-Dual/2.0",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                data = json.loads(body)
                if resp.status == 200 and data.get("ok"):
                    return True, "OK"
                return False, data.get("description", f"HTTP {resp.status}")
        except urllib.error.HTTPError as exc:
            try:
                err_body = exc.read().decode("utf-8", errors="replace")
                err_data = json.loads(err_body)
                detail = err_data.get("description", err_body)
            except Exception:
                detail = str(exc)
            return False, f"HTTP {exc.code}: {detail}"
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"

    def _send_worker(self, text: str) -> None:
        try:
            self._post_message(text)
        except Exception:
            # 絕不讓推播執行緒拋出未捕捉例外影響主程式
            pass

    def send(self, event_key: str, text: str, bypass_cooldown: bool = False) -> bool:
        """以背景執行緒非同步發送 Telegram 告警；回傳是否已排入發送"""
        if not self._enabled:
            return False

        now = time.monotonic()
        with self._lock:
            if not bypass_cooldown:
                last_time = self._last_sent.get(event_key)
                if last_time is not None and (now - last_time) < self._cooldown_sec:
                    return False
            self._last_sent[event_key] = now

        threading.Thread(
            target=self._send_worker,
            args=(text,),
            daemon=True,
            name=f"TelegramAlert-{event_key}",
        ).start()
        return True

    def send_sync(
        self,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> tuple[bool, str]:
        """同步發送測試訊息，供 CLI --test 指令驗證設定是否正確"""
        return self._post_message(text, reply_markup=reply_markup)

    # ── 戰情室風格卡片產生與推播方法 ─────────────────────────────────

    @staticmethod
    def build_network_alert_card(
        icon: str,
        badge: str,
        title: str,
        summary: str,
        metrics: list[tuple[str, str]],
        timestamp: str | None = None,
    ) -> str:
        ts = timestamp or _now_str()
        safe_badge = html.escape(badge)
        safe_title = html.escape(title)
        safe_summary = html.escape(summary)
        return (
            f"{icon} <b>[{safe_badge}] {safe_title}</b>\n"
            f"{DIVIDER}\n"
            f"{safe_summary}\n"
            f"{_fmt_kv_block(metrics, label_width=9)}\n"
            f"{DIVIDER}\n"
            f"🕒 <code>{ts}</code>"
        )

    def send_failover_alert(self, old_iface: str, new_iface: str, ip_addr: str) -> bool:
        msg = self.build_network_alert_card(
            icon="⚠️",
            badge="FAILOVER",
            title="網卡容錯切換",
            summary="主連線中斷，系統已自動切換至備援介面。",
            metrics=[
                ("SWITCH", f"{old_iface.upper()} -> {new_iface.upper()}"),
                ("NEW IP", ip_addr),
                ("STATUS", "BACKUP ACTIVE"),
            ],
        )
        return self.send("FAILOVER", msg, bypass_cooldown=True)

    def send_recovered_alert(self, old_iface: str, new_iface: str, ip_addr: str) -> bool:
        msg = self.build_network_alert_card(
            icon="✅",
            badge="RECOVERED",
            title="網路連線已恢復",
            summary="主網卡或對外連線已恢復正常服務。",
            metrics=[
                ("SWITCH", f"{old_iface.upper()} -> {new_iface.upper()}"),
                ("CURR IP", ip_addr),
                ("STATUS", "ONLINE"),
            ],
        )
        return self.send("RECOVERED", msg, bypass_cooldown=True)

    def send_high_ping_alert(
        self,
        target: str,
        ping_ms: float,
        threshold_ms: float,
        jitter_ms: float,
        loss_pct: float,
    ) -> bool:
        msg = self.build_network_alert_card(
            icon="🚨",
            badge="HIGH PING",
            title="網路延遲異常",
            summary=f"探測目標延遲超過門檻 ({threshold_ms:.0f} ms)。",
            metrics=[
                ("TARGET", target),
                ("PING", f"{ping_ms:.1f} ms"),
                ("JITTER", f"{jitter_ms:.1f} ms"),
                ("LOSS", f"{loss_pct:.1f} %"),
            ],
        )
        return self.send("HIGH_PING", msg)

    def send_packet_loss_alert(
        self,
        target: str,
        loss_pct: float,
        ping_ms: float,
        jitter_ms: float,
    ) -> bool:
        msg = self.build_network_alert_card(
            icon="⚠️",
            badge="PACKET LOSS",
            title="網路封包遺失",
            summary="近期探測視窗偵測到封包遺失現象。",
            metrics=[
                ("TARGET", target),
                ("LOSS", f"{loss_pct:.1f} %"),
                ("PING", f"{ping_ms:.1f} ms"),
                ("JITTER", f"{jitter_ms:.1f} ms"),
            ],
        )
        return self.send("PACKET_LOSS", msg)

    def send_speed_drop_alert(
        self,
        dl_mbps: float,
        ul_mbps: float,
        min_dl: float,
        min_ul: float,
        server_name: str,
    ) -> bool:
        msg = self.build_network_alert_card(
            icon="📉",
            badge="SPEED DROP",
            title="頻寬測速低於門檻",
            summary="10 分鐘例行 Cloudflare 測速結果低於警戒值。",
            metrics=[
                ("DOWNLOAD", f"{dl_mbps:.1f} Mbps (min {min_dl:.0f})"),
                ("UPLOAD", f"{ul_mbps:.1f} Mbps (min {min_ul:.0f})"),
                ("SERVER", server_name),
            ],
        )
        return self.send("SPEED_DROP", msg)

    @staticmethod
    def build_stock_alert_card(quote: StockQuote) -> str:
        is_up = quote.change >= 0
        icon = "🚀" if is_up else "🔻"
        badge = "台股強漲警訊" if is_up else "台股重挫警訊"
        zh_name = _zh_stock_name(quote.symbol, quote.name)
        sign = "+" if quote.change > 0 else ""

        metrics = [
            ("PRICE", f"{quote.price:,.2f}"),
            ("CHANGE", f"{sign}{quote.change:,.2f} ({sign}{quote.change_pct:.2f}%)"),
            ("HIGH/LOW", f"{quote.day_high:,.2f} / {quote.day_low:,.2f}"),
            ("PREV CLS", f"{quote.prev_close:,.2f}"),
        ]
        return (
            f"{icon} <b>[{badge}]</b>\n"
            f"{DIVIDER}\n"
            f"📌 <b>{html.escape(zh_name)}</b> (<code>{html.escape(quote.symbol)}</code>)\n"
            f"{_fmt_kv_block(metrics, label_width=8)}\n"
            f"{DIVIDER}\n"
            f"🕒 <code>{_now_str()}</code>"
        )

    def send_stock_alert(self, quote: StockQuote) -> bool:
        msg = self.build_stock_alert_card(quote)
        # 階梯去重已由 StockCollector 依交易日控管，此處直接送出
        return self.send(f"STOCK_{quote.symbol}", msg, bypass_cooldown=True)


class TelegramRemoteController:
    """輕量級 Telegram 雙向輪詢與 Inline Keyboard 遠端控制器"""

    def __init__(
        self,
        get_snapshot: Callable[[], NetworkSnapshot],
        set_screen_power: Callable[[bool], None],
        is_screen_enabled: Callable[[], bool],
        get_stock_snapshot: Callable[[], StockSnapshot] | None = None,
        get_display_mode: Callable[[], str] | None = None,
        set_display_mode: Callable[[str], None] | None = None,
        get_brightness: Callable[[], int] | None = None,
        token: str = TELEGRAM_BOT_TOKEN,
        chat_id: str = TELEGRAM_CHAT_ID,
    ) -> None:
        self._get_snapshot = get_snapshot
        self._set_screen_power = set_screen_power
        self._is_screen_enabled = is_screen_enabled
        self._get_stock_snapshot = get_stock_snapshot
        self._get_display_mode = get_display_mode
        self._set_display_mode = set_display_mode
        self._get_brightness = get_brightness
        self._token = token.strip()
        self._chat_id = chat_id.strip()
        self._enabled = bool(self._token and self._chat_id)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not TELEGRAM_ENABLED or not self._enabled:
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._poll_loop,
            daemon=True,
            name="TelegramRemoteThread",
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def _api_call(
        self,
        method: str,
        payload: dict[str, Any],
        timeout: float = 10.0,
    ) -> dict[str, Any]:
        url = f"https://api.telegram.org/bot{self._token}/{method}"
        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "NetPulse-Dual/2.0",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            data = json.loads(raw)
            if not isinstance(data, dict) or not data.get("ok"):
                raise RuntimeError(str(data))
            return data

    def _send_message(
        self,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "chat_id": self._chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        try:
            self._api_call("sendMessage", payload, timeout=10.0)
        except Exception:
            pass

    def _answer_callback_query(self, callback_query_id: str, text: str = "") -> None:
        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        try:
            self._api_call("answerCallbackQuery", payload, timeout=10.0)
        except Exception:
            pass

    def _current_mode(self) -> str:
        if self._get_display_mode is None:
            return DISPLAY_MODE_DEFAULT
        return self._get_display_mode()

    def _current_brightness(self) -> int:
        if not self._is_screen_enabled():
            return 0
        if self._get_brightness is not None:
            return self._get_brightness()
        return 100

    def _build_menu_message(self) -> str:
        mode = self._current_mode()
        screen_on = self._is_screen_enabled()
        brightness = self._current_brightness()
        screen_txt = f"ON ({brightness}%)" if screen_on else "OFF (0%)"
        return (
            "🎛️ <b>[NETPULSE DUAL] 戰情室遠端控制中心</b>\n"
            f"{DIVIDER}\n"
            f"{_fmt_kv_block([('MODE', mode), ('SCREEN', screen_txt)], label_width=8)}\n"
            f"{DIVIDER}\n"
            "請點選下方按鈕查詢網路／台股行情，或切換顯示模式與背光電源：\n"
            f"🕒 <code>{_now_str()}</code>"
        )

    def _build_status_report(self) -> str:
        snap = self._get_snapshot()
        screen_on = self._is_screen_enabled()
        mode = self._current_mode()
        brightness = self._current_brightness()

        if snap.interface == "ERROR":
            status_badge = "🔴 OFFLINE"
            dl_str = "ERR (OFFLINE)"
            ul_str = "ERR (OFFLINE)"
        elif snap.ping_ms is None or snap.loss_pct >= 20:
            status_badge = "🔴 DOWN"
            dl_str = _fmt_bps(snap.dl_bps)
            ul_str = _fmt_bps(snap.ul_bps)
        elif snap.ping_ms > 80 or snap.loss_pct > 0 or snap.jitter_ms > 20:
            status_badge = "🟡 WARN"
            dl_str = _fmt_bps(snap.dl_bps)
            ul_str = _fmt_bps(snap.ul_bps)
        else:
            status_badge = "🟢 OPTIMAL"
            dl_str = _fmt_bps(snap.dl_bps)
            ul_str = _fmt_bps(snap.ul_bps)

        ping_str = f"{snap.ping_ms:.1f} ms" if snap.ping_ms is not None else "TIMEOUT"
        st_dl = f"{snap.st_dl_mbps:.1f}M" if snap.st_dl_mbps is not None else "--"
        st_ul = f"{snap.st_ul_mbps:.1f}M" if snap.st_ul_mbps is not None else "--"
        st_tag = "TESTING" if snap.st_testing else snap.st_last_time
        screen_str = f"ON {brightness}%" if screen_on else "OFF 0%"

        rows = [
            ("IFACE", f"{snap.interface.upper()} ({snap.ip_address})"),
            ("LIVE", f"D {dl_str} | U {ul_str}"),
            ("QUALITY", f"P {ping_str} | J {snap.jitter_ms:.1f}ms | L {snap.loss_pct:.0f}%"),
            ("10M MAX", f"D {st_dl} | U {st_ul} ({st_tag})"),
            ("SYSTEM", f"TCP {snap.tcp_established} | TEMP {snap.cpu_temp:.1f}C"),
            ("DISPLAY", f"MODE {mode} | PWM {screen_str}"),
        ]
        return (
            f"📊 <b>[NETPULSE DUAL] 即時網路狀態</b>  {status_badge}\n"
            f"{DIVIDER}\n"
            f"{_fmt_kv_block(rows, label_width=7)}\n"
            f"{DIVIDER}\n"
            f"🕒 <code>{_now_str()}</code>"
        )

    def _build_stock_report(self) -> str:
        if self._get_stock_snapshot is None:
            return (
                "📈 <b>[TWSE 行情總覽] 尚未啟用股市模組</b>\n"
                f"{DIVIDER}\n"
                f"🕒 <code>{_now_str()}</code>"
            )

        stock_snap = self._get_stock_snapshot()
        lines: list[str] = []

        # 1. 大盤加權指數
        idx_sym, idx_short = STOCK_INDEX_SYMBOL
        idx_quote = stock_snap.index
        idx_zh = _pad_zh(_zh_stock_name(idx_sym, idx_short), 4)
        if idx_quote is not None:
            dot = _stock_dot(idx_quote.change)
            sign = "+" if idx_quote.change_pct > 0 else ""
            pct_str = f"{sign}{idx_quote.change_pct:.2f}%"
            lines.append(
                f"{dot} <code>{idx_zh} {idx_quote.price:>10,.2f} {pct_str:>8}</code>"
            )
            market_badge = "🟢 盤中" if idx_quote.market_state == "REGULAR" else "⚪ 收盤"
        else:
            lines.append(f"⚪ <code>{idx_zh} {'SYNCING...':>10} {'--':>8}</code>")
            market_badge = "⚪ 同步中"

        # 2. 4 檔權值股
        for sym, short_name in STOCK_WATCHLIST:
            zh_label = _pad_zh(_zh_stock_name(sym, short_name), 4)
            q = stock_snap.stocks.get(sym)
            if q is not None:
                dot = _stock_dot(q.change)
                sign = "+" if q.change_pct > 0 else ""
                pct_str = f"{sign}{q.change_pct:.2f}%"
                lines.append(
                    f"{dot} <code>{zh_label} {q.price:>10,.2f} {pct_str:>8}</code>"
                )
            else:
                lines.append(f"⚪ <code>{zh_label} {'--':>10} {'--':>8}</code>")

        body = "\n".join(lines)
        sync_str = html.escape(stock_snap.last_sync)
        return (
            f"📈 <b>[TWSE 戰情室] 台股即時行情總覽</b>  {market_badge}\n"
            f"{DIVIDER}\n"
            f"{body}\n"
            f"{DIVIDER}\n"
            f"🔄 最後同步：<code>{sync_str}</code>\n"
            f"🕒 <code>{_now_str()}</code>"
        )

    def _build_mode_card(self, mode: str) -> str:
        label = _MODE_LABELS.get(mode, mode)
        return (
            "🖥️ <b>[DISPLAY MODE] 顯示模式已切換</b>\n"
            f"{DIVIDER}\n"
            f"目前模式：<b>{html.escape(label)}</b>\n"
            f"{DIVIDER}\n"
            f"🕒 <code>{_now_str()}</code>"
        )

    def _build_power_card(self, enabled: bool) -> str:
        if enabled:
            return (
                "☀️ <b>[BACKLIGHT] 雙螢幕已開啟</b>\n"
                f"{DIVIDER}\n"
                "已恢復雙 ST7789 渲染與自動調光排程。\n"
                f"{DIVIDER}\n"
                f"🕒 <code>{_now_str()}</code>"
            )
        return (
            "🌙 <b>[BACKLIGHT] 雙螢幕已關閉</b>\n"
            f"{DIVIDER}\n"
            "已將 PWM 背光歸零 (0%) 並暫停畫面更新。\n"
            f"{DIVIDER}\n"
            f"🕒 <code>{_now_str()}</code>"
        )

    def _is_authorized_chat(self, chat_id: Any) -> bool:
        return chat_id is not None and str(chat_id) == str(self._chat_id)

    def _handle_command(self, cmd: str) -> None:
        if cmd in ("/menu", "/start"):
            self._send_message(self._build_menu_message(), reply_markup=INLINE_MENU)
        elif cmd in ("/status", "cmd_status"):
            self._send_message(self._build_status_report(), reply_markup=INLINE_MENU)
        elif cmd in ("/stock", "cmd_stock"):
            self._send_message(self._build_stock_report(), reply_markup=INLINE_MENU)
        elif cmd == "mode_auto":
            if self._set_display_mode is not None:
                self._set_display_mode("AUTO")
            self._send_message(self._build_mode_card("AUTO"), reply_markup=INLINE_MENU)
        elif cmd == "mode_net":
            if self._set_display_mode is not None:
                self._set_display_mode("NET")
            self._send_message(self._build_mode_card("NET"), reply_markup=INLINE_MENU)
        elif cmd == "mode_stock":
            if self._set_display_mode is not None:
                self._set_display_mode("STOCK")
            self._send_message(self._build_mode_card("STOCK"), reply_markup=INLINE_MENU)
        elif cmd in ("/off", "cmd_off"):
            self._set_screen_power(False)
            self._send_message(self._build_power_card(False), reply_markup=INLINE_MENU)
        elif cmd in ("/on", "cmd_on"):
            self._set_screen_power(True)
            self._send_message(self._build_power_card(True), reply_markup=INLINE_MENU)

    def _handle_update(self, update: dict[str, Any]) -> None:
        if "callback_query" in update:
            cb = update["callback_query"]
            if not isinstance(cb, dict):
                return
            chat_id = (cb.get("message") or {}).get("chat", {}).get("id")
            if not self._is_authorized_chat(chat_id):
                return
            cb_id = cb.get("id")
            data = (cb.get("data") or "").strip()
            if isinstance(cb_id, str) and cb_id:
                self._answer_callback_query(cb_id)
            if data in (
                "cmd_status",
                "cmd_stock",
                "mode_auto",
                "mode_net",
                "mode_stock",
                "cmd_off",
                "cmd_on",
            ):
                self._handle_command(data)
            return

        if "message" in update:
            msg = update["message"]
            if not isinstance(msg, dict):
                return
            chat_id = (msg.get("chat") or {}).get("id")
            if not self._is_authorized_chat(chat_id):
                return
            text = (msg.get("text") or "").strip()
            if not text.startswith("/"):
                return
            cmd = text.split()[0].split("@")[0].lower()
            if cmd in ("/menu", "/start", "/status", "/stock", "/off", "/on"):
                self._handle_command(cmd)

    def _poll_loop(self) -> None:
        offset: int | None = None
        while not self._stop_event.is_set():
            try:
                payload: dict[str, Any] = {
                    "timeout": 25,
                    "allowed_updates": ["message", "callback_query"],
                }
                if offset is not None:
                    payload["offset"] = offset
                data = self._api_call("getUpdates", payload, timeout=30.0)
                updates = data.get("result", [])
                if isinstance(updates, list):
                    for update in updates:
                        if not isinstance(update, dict):
                            continue
                        update_id = update.get("update_id")
                        if isinstance(update_id, int):
                            offset = update_id + 1
                        if self._stop_event.is_set():
                            break
                        try:
                            self._handle_update(update)
                        except Exception:
                            pass
            except Exception:
                if self._stop_event.wait(5.0):
                    break


def main() -> None:
    parser = argparse.ArgumentParser(
        description="NetPulse Dual Telegram 告警測試工具"
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="發送一則新版戰情室卡片格式測試訊息至設定的 Telegram Chat ID",
    )
    args = parser.parse_args()

    if not args.test:
        parser.print_help()
        return

    notifier = TelegramNotifier()
    if not notifier.enabled:
        print(
            "錯誤：尚未設定 TELEGRAM_BOT_TOKEN 或 TELEGRAM_CHAT_ID，請檢查專案根目錄的 .env 檔案。",
            file=sys.stderr,
        )
        sys.exit(1)

    test_msg = notifier.build_network_alert_card(
        icon="⚡",
        badge="NETPULSE v2",
        title="戰情室推播測試",
        summary="Telegram Bot API 連線正常，新版卡片版面與控制選單已就緒。",
        metrics=[
            ("STATUS", "API CONNECTED"),
            ("MODULES", "NETWORK + TWSE STOCK"),
            ("MENU", "3-ROW INLINE PANEL"),
        ],
    )
    ok, detail = notifier.send_sync(test_msg, reply_markup=INLINE_MENU)
    if ok:
        print("Telegram 測試訊息發送成功！")
    else:
        print(f"Telegram 測試訊息發送失敗：{detail}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
