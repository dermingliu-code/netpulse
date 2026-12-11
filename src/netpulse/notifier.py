import argparse
import json
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

from .config import (
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    TELEGRAM_COOLDOWN_SEC,
)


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

    def _post_message(self, text: str) -> tuple[bool, str]:
        if not self._enabled:
            return False, "Telegram 尚未啟用（缺少 TELEGRAM_BOT_TOKEN 或 TELEGRAM_CHAT_ID）"

        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        payload = json.dumps(
            {
                "chat_id": self._chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "NetPulse-Dual/1.0",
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

    def send_sync(self, text: str) -> tuple[bool, str]:
        """同步發送測試訊息，供 CLI --test 指令驗證設定是否正確"""
        return self._post_message(text)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="NetPulse Dual Telegram 告警測試工具"
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="發送一則測試告警訊息至設定的 Telegram Chat ID",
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

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    test_msg = (
        "⚡ <b>[NETPULSE DUAL] Telegram 告警測試</b>\n"
        f"時間：<code>{now_str}</code>\n"
        "狀態：Telegram Bot API 連線正常。"
    )
    ok, detail = notifier.send_sync(test_msg)
    if ok:
        print("Telegram 測試訊息發送成功！")
    else:
        print(f"Telegram 測試訊息發送失敗：{detail}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
