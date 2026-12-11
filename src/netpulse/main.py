import signal
import sys
import time

from rich.live import Live

from .collector import NetworkCollector
from .config import REFRESH_INTERVAL
from .display import DualST7789Manager
from .renderer import DualScreenRenderer
from .terminal_ui import build_terminal_dashboard


def run() -> None:
    collector = NetworkCollector()
    renderer = DualScreenRenderer()
    displays = DualST7789Manager()

    running = True

    def _handle_signal(signum: int, _frame: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    collector.start()
    try:
        with Live(screen=True, refresh_per_second=2) as live:
            while running:
                t0 = time.monotonic()
                snap = collector.get_snapshot()
                brightness = displays.update_brightness()

                img1 = renderer.render_screen_1(snap)
                img2 = renderer.render_screen_2(snap)
                displays.update(img1, img2)

                live.update(build_terminal_dashboard(snap, brightness))

                elapsed = time.monotonic() - t0
                sleep_time = max(0.05, REFRESH_INTERVAL - elapsed)
                time.sleep(sleep_time)
    finally:
        collector.stop()
        displays.shutdown()
        sys.exit(0)


if __name__ == "__main__":
    run()
