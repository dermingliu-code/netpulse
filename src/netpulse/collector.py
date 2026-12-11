import html
import re
import socket
import subprocess
import threading
import time
import urllib.request
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime

import psutil

from .config import (
    ALERT_MIN_DL_MBPS,
    ALERT_MIN_UL_MBPS,
    ANOMALY_COOLDOWN_SEC,
    ANOMALY_PING_THRESHOLD_MS,
    HISTORY_LEN,
    INTERFACE_PRIORITY,
    NETWORK_INTERFACE,
    PING_TARGET,
    SPEEDTEST_INTERVAL,
)
from .notifier import TelegramNotifier
from .storage import NetPulseDB


@dataclass
class NetworkSnapshot:
    interface: str = "ERROR"
    ip_address: str = "ALL DOWN"
    dl_bps: float = 0.0
    ul_bps: float = 0.0
    dl_history: list[float] = field(default_factory=list)
    ul_history: list[float] = field(default_factory=list)
    ping_ms: float | None = None
    jitter_ms: float = 0.0
    loss_pct: float = 0.0
    ping_history: list[float | None] = field(default_factory=list)
    tcp_established: int = 0
    cpu_temp: float = 0.0
    # 10 分鐘最大頻寬測試遙測
    st_dl_mbps: float | None = None
    st_ul_mbps: float | None = None
    st_server: str = "Standby"
    st_last_time: str = "--:--:--"
    st_testing: bool = False


class NetworkCollector:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._db = NetPulseDB()
        self._notifier = TelegramNotifier()
        self._dl_hist: deque[float] = deque([0.0] * HISTORY_LEN, maxlen=HISTORY_LEN)
        self._ul_hist: deque[float] = deque([0.0] * HISTORY_LEN, maxlen=HISTORY_LEN)
        self._ping_hist: deque[float | None] = deque([None] * 24, maxlen=24)
        self._ping_window: deque[bool] = deque(maxlen=20)
        self._snapshot = NetworkSnapshot()
        self._iface, initial_ip = self._select_active_interface()
        self._snapshot.interface = self._iface
        self._snapshot.ip_address = initial_ip

    def _select_active_interface(self) -> tuple[str, str]:
        """依優先順序檢查介面是否連線且具備有效 IPv4，皆斷線則回傳 ERROR"""
        stats = psutil.net_if_stats()
        addrs = psutil.net_if_addrs()
        candidates = [NETWORK_INTERFACE] if NETWORK_INTERFACE else list(INTERFACE_PRIORITY)

        for name in candidates:
            st = stats.get(name)
            if not st or not st.isup:
                continue
            for addr in addrs.get(name, []):
                if addr.family == socket.AF_INET and not addr.address.startswith("169.254."):
                    return name, addr.address
        return "ERROR", "ALL DOWN"

    def _get_cpu_temp(self) -> float:
        try:
            with open("/sys/class/thermal/thermal_zone0/temp", "r") as f:
                return int(f.read().strip()) / 1000.0
        except OSError:
            return 0.0

    def _ping_once(self) -> float | None:
        try:
            res = subprocess.run(
                ["ping", "-c", "1", "-W", "1", PING_TARGET],
                capture_output=True,
                text=True,
                timeout=1.5,
            )
            if res.returncode == 0:
                match = re.search(r"time=([\d.]+)\s*ms", res.stdout)
                if match:
                    return float(match.group(1))
        except (subprocess.SubprocessError, ValueError):
            pass
        return None

    def _run_cloudflare_speedtest(self) -> tuple[float, float]:
        headers = {"User-Agent": "NetPulse-Dual/1.0"}

        # 下載測試 (25 MB)
        dl_bytes = 25_000_000
        dl_req = urllib.request.Request(
            f"https://speed.cloudflare.com/__down?bytes={dl_bytes}",
            headers=headers,
        )
        t0 = time.monotonic()
        total_read = 0
        with urllib.request.urlopen(dl_req, timeout=20) as resp:
            while chunk := resp.read(65536):
                total_read += len(chunk)
        dl_elapsed = max(time.monotonic() - t0, 0.01)
        dl_mbps = (total_read * 8) / dl_elapsed / 1_000_000.0

        # 上傳測試 (10 MB)
        ul_payload = b"0" * 10_000_000
        ul_req = urllib.request.Request(
            "https://speed.cloudflare.com/__up",
            data=ul_payload,
            headers={**headers, "Content-Type": "application/octet-stream"},
            method="POST",
        )
        t1 = time.monotonic()
        with urllib.request.urlopen(ul_req, timeout=20) as resp:
            resp.read()
        ul_elapsed = max(time.monotonic() - t1, 0.01)
        ul_mbps = (len(ul_payload) * 8) / ul_elapsed / 1_000_000.0

        return dl_mbps, ul_mbps

    def _traffic_loop(self) -> None:
        prev_io = (
            psutil.net_io_counters(pernic=True).get(self._iface)
            if self._iface != "ERROR"
            else None
        )
        prev_time = time.monotonic()

        while not self._stop_event.wait(1.0):
            now = time.monotonic()
            dt = max(now - prev_time, 0.1)

            # 每秒重新檢查活躍介面，支援有線斷線立即切 Wi-Fi
            active_iface, active_ip = self._select_active_interface()
            all_io = psutil.net_io_counters(pernic=True)

            if active_iface != self._iface:
                old_iface = self._iface
                self._iface = active_iface
                prev_io = all_io.get(active_iface) if active_iface != "ERROR" else None
                prev_time = now
                dl_bps, ul_bps = 0.0, 0.0

                # 記錄介面切換或全斷線事件
                ev_type = "DOWN" if active_iface == "ERROR" else "FAILOVER"
                with self._lock:
                    ping_ms = self._snapshot.ping_ms
                    jitter_ms = self._snapshot.jitter_ms
                    loss_pct = self._snapshot.loss_pct
                self._db.log_anomaly(
                    ev_type,
                    ping_ms,
                    jitter_ms,
                    loss_pct,
                    f"Switch {old_iface} -> {active_iface}",
                )

                # Telegram 非阻塞網卡切換 / 恢復告警
                if active_iface != "ERROR":
                    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    safe_old = html.escape(old_iface.upper())
                    safe_new = html.escape(active_iface.upper())
                    safe_ip = html.escape(active_ip)
                    primary_iface = INTERFACE_PRIORITY[0] if INTERFACE_PRIORITY else "eth0"

                    if old_iface == "ERROR" or active_iface == primary_iface:
                        self._notifier.send(
                            "RECOVERED",
                            (
                                "✅ <b>[RECOVERED] 網路連線已恢復</b>\n"
                                f"切換：<code>{safe_old} → {safe_new}</code>\n"
                                f"目前 IP：<code>{safe_ip}</code>\n"
                                f"時間：<code>{now_str}</code>"
                            ),
                            bypass_cooldown=True,
                        )
                    else:
                        self._notifier.send(
                            "FAILOVER",
                            (
                                "⚠️ <b>[FAILOVER] 網卡容錯切換</b>\n"
                                f"切換：<code>{safe_old} → {safe_new}</code>\n"
                                f"新介面 IP：<code>{safe_ip}</code>\n"
                                f"時間：<code>{now_str}</code>"
                            ),
                            bypass_cooldown=True,
                        )
            elif active_iface == "ERROR":
                dl_bps, ul_bps = 0.0, 0.0
                prev_io = None
                prev_time = now
            else:
                curr_io = all_io.get(active_iface)
                dl_bps, ul_bps = 0.0, 0.0
                if prev_io and curr_io:
                    dl_bps = max(0.0, (curr_io.bytes_recv - prev_io.bytes_recv) / dt)
                    ul_bps = max(0.0, (curr_io.bytes_sent - prev_io.bytes_sent) / dt)
                prev_io, prev_time = curr_io, now

            try:
                tcp_count = sum(
                    1 for c in psutil.net_connections(kind="tcp") if c.status == "ESTABLISHED"
                )
            except psutil.Error:
                tcp_count = 0

            with self._lock:
                self._dl_hist.append(dl_bps)
                self._ul_hist.append(ul_bps)
                self._snapshot.interface = active_iface
                self._snapshot.ip_address = active_ip
                self._snapshot.dl_bps = dl_bps
                self._snapshot.ul_bps = ul_bps
                self._snapshot.dl_history = list(self._dl_hist)
                self._snapshot.ul_history = list(self._ul_hist)
                self._snapshot.tcp_established = tcp_count
                self._snapshot.cpu_temp = self._get_cpu_temp()

    def _ping_loop(self) -> None:
        last_valid_ping: float | None = None
        last_anomaly_log = -ANOMALY_COOLDOWN_SEC

        while not self._stop_event.is_set():
            rtt = self._ping_once()
            with self._lock:
                self._ping_hist.append(rtt)
                self._ping_window.append(rtt is not None)
                self._snapshot.ping_ms = rtt
                self._snapshot.ping_history = list(self._ping_hist)

                if rtt is not None and last_valid_ping is not None:
                    diff = abs(rtt - last_valid_ping)
                    self._snapshot.jitter_ms = round(self._snapshot.jitter_ms * 0.7 + diff * 0.3, 1)
                if rtt is not None:
                    last_valid_ping = rtt

                total = len(self._ping_window)
                lost = self._ping_window.count(False)
                self._snapshot.loss_pct = (lost / total * 100.0) if total else 0.0

                jitter = self._snapshot.jitter_ms
                loss_pct = self._snapshot.loss_pct

            now_mono = time.monotonic()
            if now_mono - last_anomaly_log >= ANOMALY_COOLDOWN_SEC:
                if rtt is None:
                    self._db.log_anomaly("DOWN", None, jitter, loss_pct, "Ping timeout")
                    last_anomaly_log = now_mono
                elif rtt > ANOMALY_PING_THRESHOLD_MS:
                    self._db.log_anomaly("HIGH_PING", rtt, jitter, loss_pct, f"Ping {rtt:.1f}ms")
                    self._notifier.send(
                        "HIGH_PING",
                        (
                            "⚠️ <b>[HIGH PING] 網路延遲異常</b>\n"
                            f"目標：<code>{html.escape(PING_TARGET)}</code>\n"
                            f"延遲：<code>{rtt:.1f} ms</code>（門檻 &gt; {ANOMALY_PING_THRESHOLD_MS:.0f} ms）\n"
                            f"抖動：<code>{jitter:.1f} ms</code> │ 掉包：<code>{loss_pct:.1f}%</code>"
                        ),
                    )
                    last_anomaly_log = now_mono
                elif loss_pct > 0:
                    self._db.log_anomaly("PACKET_LOSS", rtt, jitter, loss_pct, f"Loss {loss_pct:.1f}%")
                    self._notifier.send(
                        "PACKET_LOSS",
                        (
                            "⚠️ <b>[PACKET LOSS] 網路封包遺失</b>\n"
                            f"目標：<code>{html.escape(PING_TARGET)}</code>\n"
                            f"掉包率：<code>{loss_pct:.1f}%</code>\n"
                            f"延遲：<code>{rtt:.1f} ms</code> │ 抖動：<code>{jitter:.1f} ms</code>"
                        ),
                    )
                    last_anomaly_log = now_mono

            if self._stop_event.wait(1.0):
                break

    def _speedtest_loop(self) -> None:
        if self._stop_event.wait(5.0):
            return

        while not self._stop_event.is_set():
            with self._lock:
                self._snapshot.st_testing = True

            try:
                dl_mbps, ul_mbps = self._run_cloudflare_speedtest()
                dl_rounded = round(dl_mbps, 1)
                ul_rounded = round(ul_mbps, 1)
                server_name = "Cloudflare Edge (Anycast)"
                now_str = datetime.now().strftime("%H:%M:%S")

                with self._lock:
                    self._snapshot.st_dl_mbps = dl_rounded
                    self._snapshot.st_ul_mbps = ul_rounded
                    self._snapshot.st_server = server_name
                    self._snapshot.st_last_time = now_str

                self._db.log_speedtest(dl_rounded, ul_rounded, server_name, "OK")
                if dl_rounded < ALERT_MIN_DL_MBPS or ul_rounded < ALERT_MIN_UL_MBPS:
                    self._notifier.send(
                        "SPEED_DROP",
                        (
                            "📉 <b>[SPEED DROP] 頻寬測速低於門檻</b>\n"
                            f"下載：<code>{dl_rounded:.1f} Mbps</code>（門檻 {ALERT_MIN_DL_MBPS:.1f} Mbps）\n"
                            f"上傳：<code>{ul_rounded:.1f} Mbps</code>（門檻 {ALERT_MIN_UL_MBPS:.1f} Mbps）\n"
                            f"節點：<code>{html.escape(server_name)}</code> │ 時間：<code>{now_str}</code>"
                        ),
                    )
            except Exception as exc:
                err_msg = f"Error: {type(exc).__name__}"
                with self._lock:
                    self._snapshot.st_server = err_msg
                self._db.log_speedtest(None, None, err_msg, "ERROR")
            finally:
                with self._lock:
                    self._snapshot.st_testing = False

            if self._stop_event.wait(SPEEDTEST_INTERVAL):
                break

    def start(self) -> None:
        threading.Thread(target=self._traffic_loop, daemon=True, name="TrafficThread").start()
        threading.Thread(target=self._ping_loop, daemon=True, name="PingThread").start()
        threading.Thread(target=self._speedtest_loop, daemon=True, name="SpeedtestThread").start()

    def stop(self) -> None:
        self._stop_event.set()
        self._db.close()

    def get_snapshot(self) -> NetworkSnapshot:
        with self._lock:
            return NetworkSnapshot(
                interface=self._snapshot.interface,
                ip_address=self._snapshot.ip_address,
                dl_bps=self._snapshot.dl_bps,
                ul_bps=self._snapshot.ul_bps,
                dl_history=list(self._snapshot.dl_history),
                ul_history=list(self._snapshot.ul_history),
                ping_ms=self._snapshot.ping_ms,
                jitter_ms=self._snapshot.jitter_ms,
                loss_pct=self._snapshot.loss_pct,
                ping_history=list(self._snapshot.ping_history),
                tcp_established=self._snapshot.tcp_established,
                cpu_temp=self._snapshot.cpu_temp,
                st_dl_mbps=self._snapshot.st_dl_mbps,
                st_ul_mbps=self._snapshot.st_ul_mbps,
                st_server=self._snapshot.st_server,
                st_last_time=self._snapshot.st_last_time,
                st_testing=self._snapshot.st_testing,
            )
