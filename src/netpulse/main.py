import signal
import sys
import threading
import time

from rich.live import Live

from .collector import NetworkCollector
from .config import (
    CAROUSEL_NET_SEC,
    CAROUSEL_STOCK_ITEM_SEC,
    DISPLAY_MODE_DEFAULT,
    REFRESH_INTERVAL,
    STOCK_WATCHLIST,
)
from .display import DualST7789Manager
from .notifier import TelegramNotifier, TelegramRemoteController
from .renderer import DualScreenRenderer
from .stock_collector import StockCollector
from .terminal_ui import build_terminal_dashboard

_VALID_MODES = ("AUTO", "NET", "STOCK")


def run() -> None:
    notifier = TelegramNotifier()
    collector = NetworkCollector(notifier=notifier)
    stock_collector = StockCollector(notifier=notifier)
    renderer = DualScreenRenderer()
    displays = DualST7789Manager()

    state_lock = threading.Lock()
    display_mode = DISPLAY_MODE_DEFAULT if DISPLAY_MODE_DEFAULT in _VALID_MODES else "AUTO"
    mode_anchor = time.monotonic()
    current_brightness = displays.update_brightness()

    def _get_display_mode() -> str:
        with state_lock:
            return display_mode

    def _set_display_mode(new_mode: str) -> None:
        nonlocal display_mode, mode_anchor
        normalized = new_mode.upper()
        if normalized not in _VALID_MODES:
            return
        with state_lock:
            display_mode = normalized
            mode_anchor = time.monotonic()

    def _get_brightness() -> int:
        with state_lock:
            return current_brightness

    remote = TelegramRemoteController(
        get_snapshot=collector.get_snapshot,
        set_screen_power=displays.set_screen_power,
        is_screen_enabled=lambda: displays.is_screen_enabled,
        get_stock_snapshot=stock_collector.get_snapshot,
        get_display_mode=_get_display_mode,
        set_display_mode=_set_display_mode,
        get_brightness=_get_brightness,
    )

    running = True

    def _handle_signal(signum: int, _frame: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    watchlist_len = max(1, len(STOCK_WATCHLIST))
    stock_cycle_sec = watchlist_len * CAROUSEL_STOCK_ITEM_SEC
    auto_cycle_sec = CAROUSEL_NET_SEC + stock_cycle_sec

    collector.start()
    stock_collector.start()
    remote.start()
    try:
        with Live(screen=True, refresh_per_second=2) as live:
            while running:
                t0 = time.monotonic()
                snap = collector.get_snapshot()
                stock_snap = stock_collector.get_snapshot()
                brightness = displays.update_brightness()
                screen_enabled = displays.is_screen_enabled
                if not screen_enabled:
                    brightness = 0
                with state_lock:
                    current_brightness = brightness
                    mode = display_mode
                    anchor = mode_anchor

                # 輪播排程決策：
                # 優先權 1：雙網卡皆斷線 (ERROR) -> 強制顯示網路告警畫面
                # 優先權 2：鎖定 NET 或 STOCK
                # 優先權 3：AUTO (15s 網路 -> 20s 股市，4 檔個股各 5s)
                active_view = "NET"
                net_progress: float | None = None
                stock_idx = 0
                index_progress = 0.0
                item_progress = 0.0

                if snap.interface == "ERROR":
                    active_view = "NET"
                    net_progress = None
                elif mode == "NET":
                    active_view = "NET"
                    net_progress = None
                elif mode == "STOCK":
                    active_view = "STOCK"
                    elapsed_stock = (t0 - anchor) % stock_cycle_sec
                    stock_idx = int(elapsed_stock // CAROUSEL_STOCK_ITEM_SEC) % watchlist_len
                    index_progress = elapsed_stock / stock_cycle_sec
                    item_progress = (elapsed_stock % CAROUSEL_STOCK_ITEM_SEC) / CAROUSEL_STOCK_ITEM_SEC
                else:
                    cycle_pos = (t0 - anchor) % auto_cycle_sec
                    if cycle_pos < CAROUSEL_NET_SEC:
                        active_view = "NET"
                        net_progress = cycle_pos / CAROUSEL_NET_SEC
                    else:
                        active_view = "STOCK"
                        stock_pos = cycle_pos - CAROUSEL_NET_SEC
                        stock_idx = int(stock_pos // CAROUSEL_STOCK_ITEM_SEC) % watchlist_len
                        index_progress = stock_pos / stock_cycle_sec
                        item_progress = (stock_pos % CAROUSEL_STOCK_ITEM_SEC) / CAROUSEL_STOCK_ITEM_SEC

                if screen_enabled:
                    if active_view == "NET":
                        img1 = renderer.render_screen_1(snap, progress=net_progress)
                        img2 = renderer.render_screen_2(snap, progress=net_progress)
                    else:
                        sym, _short = STOCK_WATCHLIST[stock_idx]
                        quote = stock_snap.stocks.get(sym)
                        img1 = renderer.render_stock_index(
                            stock_snap.index,
                            progress=index_progress,
                        )
                        img2 = renderer.render_stock_quote(
                            quote,
                            stock_idx,
                            watchlist_len,
                            progress=item_progress,
                        )
                    displays.update(img1, img2)
                else:
                    if displays.consume_clear_flag():
                        displays.clear()

                live.update(
                    build_terminal_dashboard(
                        snap,
                        brightness,
                        screen_enabled=screen_enabled,
                        display_mode=mode,
                        active_view=active_view,
                        stock_snap=stock_snap,
                    )
                )

                elapsed = time.monotonic() - t0
                sleep_time = max(0.05, REFRESH_INTERVAL - elapsed)
                time.sleep(sleep_time)
    finally:
        remote.stop()
        stock_collector.stop()
        collector.stop()
        displays.shutdown()
        sys.exit(0)


if __name__ == "__main__":
    run()
