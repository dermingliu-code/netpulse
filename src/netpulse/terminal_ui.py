from datetime import datetime

from rich import box
from rich.layout import Layout
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .collector import NetworkSnapshot
from .config import PING_TARGET, SPI_BUS_SPEED_HZ


def _fmt_bps(bps: float) -> str:
    if bps >= 1024 * 1024:
        return f"{bps / (1024 * 1024):.2f} MB/s"
    if bps >= 1024:
        return f"{bps / 1024:.1f} KB/s"
    return f"{bps:.0f} B/s"


def _sparkline(values: list[float | None]) -> Text:
    blocks = " ▂▃▄▅▆▇█"
    valid = [v for v in values if v is not None]
    max_v = max(max(valid, default=50.0), 50.0)
    txt = Text()
    for v in values:
        if v is None:
            txt.append("✕", style="bold red")
        else:
            idx = min(len(blocks) - 1, max(1, int((v / max_v) * (len(blocks) - 1))))
            color = "bright_green" if v < 40 else ("yellow" if v < 100 else "red")
            txt.append(blocks[idx], style=color)
    return txt


def build_terminal_dashboard(snap: NetworkSnapshot, brightness: int) -> Layout:
    layout = Layout()
    layout.split_column(
        Layout(name="header", size=3),
        Layout(name="body", ratio=1),
        Layout(name="footer", size=3),
    )
    layout["body"].split_row(
        Layout(name="left", ratio=1),
        Layout(name="right", ratio=1),
    )

    # 1. Header
    is_error = snap.interface == "ERROR"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    iface_style = "bold red" if is_error else "bright_cyan"
    header_txt = Text.assemble(
        (" ⚡ NETPULSE DUAL ", "bold black on cyan"),
        ("  NOC TELEMETRY ENGINE  ", "bold white"),
        (f"│  IFACE: {snap.interface.upper()} ({snap.ip_address})  ", iface_style),
        (f"│  {now_str}", "dim white"),
    )
    layout["header"].update(
        Panel(header_txt, box=box.ROUNDED, border_style="red" if is_error else "cyan")
    )

    # 2. Left Panel: 即時流量 + 10 分鐘最大頻寬測試
    t_left = Table(box=box.SIMPLE_HEAVY, expand=True, show_header=False)
    t_left.add_column("Metric", style="dim white", width=18)
    t_left.add_column("Value", justify="right", style="bold")

    peak_dl = max(snap.dl_history, default=0.0)
    peak_ul = max(snap.ul_history, default=0.0)

    if is_error:
        t_left.add_row("Live Download", "[bold red]ERR (OFFLINE)[/]")
        t_left.add_row("Live Upload", "[bold red]ERR (OFFLINE)[/]")
    else:
        t_left.add_row("Live Download", f"[bright_cyan]{_fmt_bps(snap.dl_bps)}[/]")
        t_left.add_row("Live Upload", f"[bright_magenta]{_fmt_bps(snap.ul_bps)}[/]")
    t_left.add_row("60s Peak DL / UL", f"[cyan]{_fmt_bps(peak_dl)}[/] / [magenta]{_fmt_bps(peak_ul)}[/]")
    t_left.add_section()

    if snap.st_testing:
        st_status = "[bold yellow]● RUNNING SPEEDTEST...[/]"
    else:
        st_status = f"[green]● IDLE (Last: {snap.st_last_time})[/]"

    dl_max = f"[bold bright_green]{snap.st_dl_mbps:.1f} Mbps[/]" if snap.st_dl_mbps is not None else "[dim]-- Mbps[/]"
    ul_max = f"[bold bright_green]{snap.st_ul_mbps:.1f} Mbps[/]" if snap.st_ul_mbps is not None else "[dim]-- Mbps[/]"

    t_left.add_row("10m Bandwidth Test", st_status)
    t_left.add_row("Max Download", dl_max)
    t_left.add_row("Max Upload", ul_max)
    t_left.add_row("Test Server", f"[dim]{snap.st_server}[/]")

    layout["left"].update(
        Panel(t_left, title="[bold cyan]SCREEN 1 │ THROUGHPUT & BANDWIDTH[/]", border_style="bright_blue", box=box.ROUNDED)
    )

    # 3. Right Panel: 網路品質與系統狀態
    if is_error or snap.ping_ms is None or snap.loss_pct >= 20:
        health = "[bold white on red] DOWN [/]"
    elif snap.ping_ms > 80 or snap.loss_pct > 0 or snap.jitter_ms > 20:
        health = "[bold black on yellow] WARN [/]"
    else:
        health = "[bold black on bright_green] OPTIMAL [/]"

    t_right = Table(box=box.SIMPLE_HEAVY, expand=True, show_header=False)
    t_right.add_column("Metric", style="dim white", width=18)
    t_right.add_column("Value", justify="right", style="bold")

    if snap.ping_ms is None:
        ping_val = "[bold red]TIMEOUT[/]"
    elif snap.ping_ms > 80:
        ping_val = f"[bold red]{snap.ping_ms:.1f} ms[/]"
    elif snap.ping_ms >= 50:
        ping_val = f"[yellow]{snap.ping_ms:.1f} ms[/]"
    else:
        ping_val = f"[bright_green]{snap.ping_ms:.1f} ms[/]"
    loss_col = "bold red" if snap.loss_pct > 0 else "bright_green"
    temp_col = "bold red" if snap.cpu_temp > 70 else "bright_green"

    t_right.add_row("Probe Target", f"[white]{PING_TARGET}[/]  {health}")
    t_right.add_row("Latency (Ping)", ping_val)
    t_right.add_row("Jitter", f"[bright_cyan]{snap.jitter_ms:.1f} ms[/]")
    t_right.add_row("Packet Loss", f"[{loss_col}]{snap.loss_pct:.1f}%[/]")
    t_right.add_row("Latency Wave", _sparkline(snap.ping_history))
    t_right.add_section()
    t_right.add_row("Active TCP Conns", f"[bright_cyan]{snap.tcp_established}[/]")
    t_right.add_row("Raspberry Pi Temp", f"[{temp_col}]{snap.cpu_temp:.1f} °C[/]")

    layout["right"].update(
        Panel(t_right, title="[bold bright_green]SCREEN 2 │ QUALITY & TELEMETRY[/]", border_style="green", box=box.ROUNDED)
    )

    # 4. Footer: 硬體與背光 PWM 狀態
    footer_txt = Text.assemble(
        (" HARDWARE ", "bold black on bright_blue"),
        (f"  Dual ST7789 (SPI0.0 / SPI0.1 @ {SPI_BUS_SPEED_HZ // 1_000_000}MHz)  ", "white"),
        ("│  ", "dim"),
        (f"PWM Backlight: {brightness}% (Auto Schedule)  ", "bold yellow"),
        ("│  Press Ctrl+C to Exit", "dim white"),
    )
    layout["footer"].update(Panel(footer_txt, box=box.ROUNDED, border_style="dim white"))
    return layout
