from PIL import Image, ImageDraw, ImageFont

from .collector import NetworkSnapshot
from .config import COLORS, FONT_BOLD, FONT_REG, PING_TARGET, SCREEN_HEIGHT, SCREEN_WIDTH


def _load_font(path: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def _format_speed(bps: float) -> tuple[str, str]:
    if bps >= 1024 * 1024:
        return f"{bps / (1024 * 1024):.2f}", "MB/s"
    if bps >= 1024:
        return f"{bps / 1024:.1f}", "KB/s"
    return f"{bps:.0f}", "B/s"


class DualScreenRenderer:
    def __init__(self) -> None:
        self.f_xs = _load_font(FONT_REG, 11)
        self.f_sm = _load_font(FONT_BOLD, 13)
        self.f_md = _load_font(FONT_BOLD, 18)
        self.f_lg = _load_font(FONT_BOLD, 28)

    def render_screen_1(self, snap: NetworkSnapshot) -> Image.Image:
        """螢幕 1：即時下載/上傳速率 + 歷史流量折線圖 + 10 分鐘最大頻寬"""
        img = Image.new("RGB", (SCREEN_WIDTH, SCREEN_HEIGHT), COLORS["bg"])
        draw = ImageDraw.Draw(img)

        is_error = snap.interface == "ERROR"

        # 1. 頂部狀態列
        draw.rectangle([0, 0, 240, 28], fill=COLORS["panel"])
        draw.line([0, 28, 240, 28], fill=COLORS["border"], width=1)
        dot_color = COLORS["crit"] if is_error else COLORS["ok"]
        iface_color = COLORS["crit"] if is_error else COLORS["text_main"]
        ip_color = COLORS["crit"] if is_error else COLORS["text_dim"]

        draw.ellipse([10, 10, 18, 18], fill=dot_color)
        draw.text((24, 7), snap.interface.upper(), font=self.f_sm, fill=iface_color)
        draw.text((230, 8), snap.ip_address, font=self.f_xs, fill=ip_color, anchor="ra")

        # 2. 下載 (DL) 與 上傳 (UL) 數據區
        dl_val, dl_unit = ("ERR", "OFFLINE") if is_error else _format_speed(snap.dl_bps)
        ul_val, ul_unit = ("ERR", "OFFLINE") if is_error else _format_speed(snap.ul_bps)
        val_color = COLORS["crit"] if is_error else COLORS["text_main"]

        draw.rounded_rectangle([8, 36, 232, 82], radius=6, fill=COLORS["panel"], outline=COLORS["border"])
        draw.rectangle([8, 36, 12, 82], fill=COLORS["crit"] if is_error else COLORS["dl"])
        draw.text((20, 42), "DOWN", font=self.f_xs, fill=COLORS["dl"])
        draw.text((20, 56), dl_unit, font=self.f_xs, fill=COLORS["text_dim"])
        draw.text((222, 44), dl_val, font=self.f_lg, fill=val_color, anchor="ra")

        draw.rounded_rectangle([8, 88, 232, 134], radius=6, fill=COLORS["panel"], outline=COLORS["border"])
        draw.rectangle([8, 88, 12, 134], fill=COLORS["crit"] if is_error else COLORS["ul"])
        draw.text((20, 94), "UP", font=self.f_xs, fill=COLORS["ul"])
        draw.text((20, 108), ul_unit, font=self.f_xs, fill=COLORS["text_dim"])
        draw.text((222, 96), ul_val, font=self.f_lg, fill=val_color, anchor="ra")

        # 3. 底部即時折線圖 + 10 分鐘最大頻寬標示
        gx1, gy1, gx2, gy2 = 8, 144, 232, 232
        draw.rounded_rectangle([gx1, gy1, gx2, gy2], radius=6, fill=COLORS["panel"], outline=COLORS["border"])

        for i in range(1, 4):
            y = gy1 + (gy2 - gy1) * i // 4
            draw.line([gx1 + 4, y, gx2 - 4, y], fill=COLORS["grid"], width=1)

        if snap.st_testing:
            draw.text((gx1 + 6, gy1 + 4), "TEST...", font=self.f_xs, fill=COLORS["warn"])
        elif snap.st_dl_mbps is not None and snap.st_ul_mbps is not None:
            st_txt = f"MAX {snap.st_dl_mbps:.0f}/{snap.st_ul_mbps:.0f}M"
            draw.text((gx1 + 6, gy1 + 4), st_txt, font=self.f_xs, fill=COLORS["ok"])
        else:
            draw.text((gx1 + 6, gy1 + 4), "MAX --/--", font=self.f_xs, fill=COLORS["text_dim"])

        max_val = max(max(snap.dl_history, default=1.0), max(snap.ul_history, default=1.0), 1024.0)
        peak_str, peak_unit = _format_speed(max_val)
        draw.text((gx2 - 6, gy1 + 4), f"PK {peak_str}{peak_unit}", font=self.f_xs, fill=COLORS["text_dim"], anchor="ra")

        def _plot_series(data: list[float], color: str) -> None:
            if len(data) < 2:
                return
            pts = []
            w = (gx2 - 8) - (gx1 + 8)
            h = (gy2 - 8) - (gy1 + 18)
            step = w / (len(data) - 1)
            for idx, val in enumerate(data):
                x = gx1 + 8 + idx * step
                y = (gy2 - 8) - (val / max_val) * h
                pts.append((x, y))
            draw.line(pts, fill=color, width=2)

        _plot_series(snap.ul_history, COLORS["ul"])
        _plot_series(snap.dl_history, COLORS["dl"])
        return img

    def render_screen_2(self, snap: NetworkSnapshot) -> Image.Image:
        """螢幕 2：延遲、抖動、掉包率分析 + 延遲長條圖與系統狀態"""
        img = Image.new("RGB", (SCREEN_WIDTH, SCREEN_HEIGHT), COLORS["bg"])
        draw = ImageDraw.Draw(img)

        if snap.interface == "ERROR" or snap.ping_ms is None or snap.loss_pct >= 20:
            badge_text, badge_col = "DOWN", COLORS["crit"]
        elif snap.ping_ms > 80 or snap.loss_pct > 0 or snap.jitter_ms > 20:
            badge_text, badge_col = "WARN", COLORS["warn"]
        else:
            badge_text, badge_col = "OPTIMAL", COLORS["ok"]

        draw.rectangle([0, 0, 240, 28], fill=COLORS["panel"])
        draw.line([0, 28, 240, 28], fill=COLORS["border"], width=1)
        draw.text((10, 7), f"HOST {PING_TARGET}", font=self.f_xs, fill=COLORS["text_dim"])
        draw.rounded_rectangle([164, 5, 232, 23], radius=4, fill=badge_col)
        draw.text((198, 14), badge_text, font=self.f_xs, fill="#0B0F19", anchor="mm")

        ping_str = f"{snap.ping_ms:.1f}" if snap.ping_ms is not None else "ERR"
        ping_col = (
            COLORS["crit"]
            if snap.ping_ms is None or snap.ping_ms > 80
            else (COLORS["ok"] if snap.ping_ms < 50 else COLORS["warn"])
        )
        cards = [
            ("PING ms", ping_str, ping_col),
            ("JITTER", f"{snap.jitter_ms:.1f}", COLORS["dl"]),
            ("LOSS %", f"{snap.loss_pct:.0f}%", COLORS["crit"] if snap.loss_pct > 0 else COLORS["text_main"]),
        ]
        card_w = 70
        for idx, (label, val, col) in enumerate(cards):
            x1 = 8 + idx * (card_w + 7)
            x2 = x1 + card_w
            draw.rounded_rectangle([x1, 36, x2, 92], radius=6, fill=COLORS["panel"], outline=COLORS["border"])
            draw.text((x1 + card_w // 2, 46), label, font=self.f_xs, fill=COLORS["text_dim"], anchor="mm")
            draw.text((x1 + card_w // 2, 70), val, font=self.f_md, fill=col, anchor="mm")

        bx1, by1, bx2, by2 = 8, 100, 232, 194
        draw.rounded_rectangle([bx1, by1, bx2, by2], radius=6, fill=COLORS["panel"], outline=COLORS["border"])
        draw.text((bx1 + 8, by1 + 5), "LATENCY HISTORY", font=self.f_xs, fill=COLORS["text_dim"])

        valid_pings = [p for p in snap.ping_history if p is not None]
        max_ping = max(max(valid_pings, default=50.0), 50.0)
        bar_count = len(snap.ping_history)
        if bar_count > 0:
            area_w = (bx2 - 8) - (bx1 + 8)
            area_h = (by2 - 8) - (by1 + 22)
            slot_w = area_w / bar_count
            for i, p in enumerate(snap.ping_history):
                x = bx1 + 8 + i * slot_w
                if p is None:
                    draw.rectangle([x + 1, by2 - 14, x + slot_w - 2, by2 - 6], fill=COLORS["crit"])
                else:
                    h = max(3, int((p / max_ping) * area_h))
                    col = COLORS["ok"] if p < 40 else (COLORS["warn"] if p < 100 else COLORS["crit"])
                    draw.rectangle([x + 1, by2 - 6 - h, x + slot_w - 2, by2 - 6], fill=col)

        draw.rounded_rectangle([8, 202, 232, 232], radius=6, fill=COLORS["panel"], outline=COLORS["border"])
        draw.text((18, 217), f"TCP: {snap.tcp_established}", font=self.f_sm, fill=COLORS["dl"], anchor="lm")
        temp_col = COLORS["crit"] if snap.cpu_temp > 70 else COLORS["ok"]
        draw.text((222, 217), f"TEMP: {snap.cpu_temp:.1f}°C", font=self.f_sm, fill=temp_col, anchor="rm")
        return img
