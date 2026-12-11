import argparse
import sqlite3
import sys
from pathlib import Path

from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

DEFAULT_DB = Path.home() / "netpulse-dual" / "netpulse.db"


def query_db(db_path: Path, limit: int) -> None:
    console = Console()

    if not db_path.exists():
        console.print(f"[bold red]找不到資料庫檔案：[/] {db_path}")
        sys.exit(1)

    conn = sqlite3.connect(db_path, timeout=5.0)
    conn.row_factory = sqlite3.Row

    try:
        cur = conn.cursor()

        # 1. 取得測速統計數據
        stats = cur.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'OK' THEN 1 ELSE 0 END) AS ok_cnt,
                AVG(CASE WHEN status = 'OK' THEN dl_mbps END) AS avg_dl,
                MAX(CASE WHEN status = 'OK' THEN dl_mbps END) AS max_dl,
                MIN(CASE WHEN status = 'OK' THEN dl_mbps END) AS min_dl,
                AVG(CASE WHEN status = 'OK' THEN ul_mbps END) AS avg_ul,
                MAX(CASE WHEN status = 'OK' THEN ul_mbps END) AS max_ul,
                MIN(CASE WHEN status = 'OK' THEN ul_mbps END) AS min_ul
            FROM speedtests
            """
        ).fetchone()

        speed_rows = cur.execute(
            "SELECT * FROM speedtests ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()

        # 2. 取得異常統計與明細
        anom_counts = cur.execute(
            """
            SELECT event_type, COUNT(*) AS cnt
            FROM anomalies
            GROUP BY event_type
            """
        ).fetchall()

        anom_rows = cur.execute(
            "SELECT * FROM anomalies ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    finally:
        conn.close()

    # --- 渲染頂部統計摘要 ---
    total = stats["total"] or 0
    ok_cnt = stats["ok_cnt"] or 0
    err_cnt = total - ok_cnt

    summary_table = Table(box=box.SIMPLE, expand=True, show_header=False)
    summary_table.add_column("Metric", style="dim white")
    summary_table.add_column("Value", justify="right", style="bold")
    summary_table.add_column("Metric2", style="dim white")
    summary_table.add_column("Value2", justify="right", style="bold")

    def _fmt_m(val: float | None) -> str:
        return f"{val:.1f} Mbps" if val is not None else "--"

    summary_table.add_row(
        "Total Tests (OK / ERR)",
        f"[white]{total}[/] ([bright_green]{ok_cnt}[/] / [red]{err_cnt}[/])",
        "Database",
        f"[cyan]{db_path.name}[/]",
    )
    summary_table.add_row(
        "Download Avg / Max / Min",
        f"[bright_cyan]{_fmt_m(stats['avg_dl'])}[/] / [green]{_fmt_m(stats['max_dl'])}[/] / [yellow]{_fmt_m(stats['min_dl'])}[/]",
        "Upload Avg / Max / Min",
        f"[bright_magenta]{_fmt_m(stats['avg_ul'])}[/] / [green]{_fmt_m(stats['max_ul'])}[/] / [yellow]{_fmt_m(stats['min_ul'])}[/]",
    )

    console.print(
        Panel(
            summary_table,
            title="[bold cyan]⚡ NETPULSE DUAL │ BANDWIDTH SUMMARY[/]",
            border_style="cyan",
            box=box.ROUNDED,
        )
    )

    # --- 渲染最近測速明細表 ---
    t_speed = Table(
        title=f"[bold bright_blue]Recent Speedtests (Latest {limit})[/]",
        box=box.ROUNDED,
        border_style="bright_blue",
        expand=True,
    )
    t_speed.add_column("ID", justify="right", style="dim", width=5)
    t_speed.add_column("Timestamp", style="white", width=19)
    t_speed.add_column("Download", justify="right", style="bold bright_cyan")
    t_speed.add_column("Upload", justify="right", style="bold bright_magenta")
    t_speed.add_column("Server", style="dim white")
    t_speed.add_column("Status", justify="center", width=8)

    if not speed_rows:
        t_speed.add_row("-", "尚無測速紀錄", "-", "-", "-", "-")
    else:
        for r in speed_rows:
            dl_str = f"{r['dl_mbps']:.1f} Mbps" if r["dl_mbps"] is not None else "--"
            ul_str = f"{r['ul_mbps']:.1f} Mbps" if r["ul_mbps"] is not None else "--"
            status_badge = (
                "[bold black on bright_green] OK [/]"
                if r["status"] == "OK"
                else "[bold white on red] ERR [/]"
            )
            t_speed.add_row(
                str(r["id"]),
                r["timestamp"],
                dl_str,
                ul_str,
                r["server"],
                status_badge,
            )
    console.print(t_speed)

    # --- 渲染異常事件統計與明細表 ---
    count_map = {r["event_type"]: r["cnt"] for r in anom_counts}
    anom_summary = Text.assemble(
        ("DOWN: ", "dim"),
        (f"{count_map.get('DOWN', 0)}  ", "bold red"),
        ("│  HIGH_PING: ", "dim"),
        (f"{count_map.get('HIGH_PING', 0)}  ", "bold yellow"),
        ("│  PACKET_LOSS: ", "dim"),
        (f"{count_map.get('PACKET_LOSS', 0)}  ", "bold magenta"),
        ("│  FAILOVER: ", "dim"),
        (f"{count_map.get('FAILOVER', 0)}", "bold cyan"),
    )

    t_anom = Table(
        title=f"[bold red]Network Anomalies (Latest {limit})[/]  —  {anom_summary}",
        box=box.ROUNDED,
        border_style="red",
        expand=True,
    )
    t_anom.add_column("ID", justify="right", style="dim", width=5)
    t_anom.add_column("Timestamp", style="white", width=19)
    t_anom.add_column("Event", justify="center", width=13)
    t_anom.add_column("Ping", justify="right")
    t_anom.add_column("Jitter", justify="right")
    t_anom.add_column("Loss", justify="right")
    t_anom.add_column("Detail", style="dim white")

    if not anom_rows:
        t_anom.add_row("-", "目前無任何異常紀錄", "[bright_green]CLEAN[/]", "-", "-", "-", "-")
    else:
        event_styles = {
            "DOWN": "bold white on red",
            "HIGH_PING": "bold black on yellow",
            "PACKET_LOSS": "bold white on magenta",
            "FAILOVER": "bold black on cyan",
        }
        for r in anom_rows:
            ev = r["event_type"]
            style = event_styles.get(ev, "bold white")
            ping_str = f"{r['ping_ms']:.1f} ms" if r["ping_ms"] is not None else "TIMEOUT"
            jitter_str = f"{r['jitter_ms']:.1f} ms" if r["jitter_ms"] is not None else "--"
            loss_str = f"{r['loss_pct']:.1f}%" if r["loss_pct"] is not None else "--"
            t_anom.add_row(
                str(r["id"]),
                r["timestamp"],
                f"[{style}] {ev} [/]",
                ping_str,
                jitter_str,
                loss_str,
                r["detail"] or "",
            )
    console.print(t_anom)


def main() -> None:
    parser = argparse.ArgumentParser(description="NetPulse Dual SQLite 資料庫查詢工具")
    parser.add_argument("-n", "--limit", type=int, default=20, help="顯示最近筆數 (預設: 20)")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite 資料庫路徑")
    args = parser.parse_args()
    query_db(args.db, args.limit)


if __name__ == "__main__":
    main()
