import argparse
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path

import plotext as plt

DEFAULT_DB = Path.home() / "netpulse-dual" / "netpulse.db"


def _fetch_speedtests(db_path: Path, limit: int) -> list[tuple[str, float, float]]:
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    conn = sqlite3.connect(db_path, timeout=5.0)
    try:
        rows = conn.execute(
            """
            SELECT timestamp, dl_mbps, ul_mbps
            FROM speedtests
            WHERE status = 'OK' AND dl_mbps IS NOT NULL AND ul_mbps IS NOT NULL
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()

    # 反轉為時間由舊到新（左 -> 右）
    return list(reversed(rows))


def draw_chart(db_path: Path, limit: int, watch: bool = False, interval: int = 30) -> None:
    rows = _fetch_speedtests(db_path, limit)

    # 在 --watch 模式下清除終端機畫面保持單頁重繪
    if watch:
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()

    if not rows:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] No valid speedtest records in {db_path.name} yet.")
        return

    timestamps = [r[0] for r in rows]
    dl_vals = [float(r[1]) for r in rows]
    ul_vals = [float(r[2]) for r in rows]
    x_idx = list(range(1, len(rows) + 1))

    avg_dl = sum(dl_vals) / len(dl_vals)
    max_dl = max(dl_vals)
    avg_ul = sum(ul_vals) / len(ul_vals)
    max_ul = max(ul_vals)

    # plotext 6.x 物件導向繪圖 API
    fig = plt.figure
    fig.clear()

    dl_label = f"DL (Avg {avg_dl:.1f} / Max {max_dl:.1f} Mbps)"
    ul_label = f"UL (Avg {avg_ul:.1f} / Max {max_ul:.1f} Mbps)"

    dl_sig = fig.signal(x_idx, dl_vals, marker=plt.marker("hd", pixel="cyan")).lines().label(dl_label)
    ul_sig = fig.signal(x_idx, ul_vals, marker=plt.marker("hd", pixel="magenta")).lines().label(ul_label)
    fig.draw(dl_sig)
    fig.draw(ul_sig)

    fig.ruler("x").grid(style="dotted")
    fig.ruler("y").grid(style="dotted")

    n = len(timestamps)
    t_start = timestamps[0][11:16]
    t_end = timestamps[-1][11:16]
    now_str = datetime.now().strftime("%H:%M:%S")
    watch_tag = f" | WATCH {interval}s" if watch else ""

    fig.title(
        f"NETPULSE DUAL - BANDWIDTH TREND ({t_start} -> {t_end} | {n} Tests | Updated {now_str}{watch_tag})"
    )
    fig.show()


def main() -> None:
    parser = argparse.ArgumentParser(description="NetPulse Dual 終端機頻寬趨勢繪圖工具 (plotext 6.x)")
    parser.add_argument("-n", "--limit", type=int, default=100, help="繪製最近筆數 (預設: 100)")
    parser.add_argument("--watch", action="store_true", help="開啟定時自動重繪模式")
    parser.add_argument("-i", "--interval", type=int, default=30, help="自動重繪間隔秒數 (預設: 30)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite 資料庫路徑")
    args = parser.parse_args()

    try:
        if not args.watch:
            draw_chart(args.db, args.limit, watch=False)
            return

        while True:
            draw_chart(args.db, args.limit, watch=True, interval=args.interval)
            time.sleep(max(1, args.interval))
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(0)


if __name__ == "__main__":
    main()
