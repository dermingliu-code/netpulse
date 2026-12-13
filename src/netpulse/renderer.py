from __future__ import annotations

from typing import TYPE_CHECKING

from PIL import Image, ImageDraw, ImageFont

from .collector import NetworkSnapshot
from .config import (
    COLORS,
    FONT_BOLD,
    FONT_REG,
    PING_TARGET,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    STOCK_ALERT_STEP_PCT,
)

if TYPE_CHECKING:
    from .stock_collector import StockQuote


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


def _format_volume(vol: int) -> str:
    if vol >= 1_000_000_000:
        return f"{vol / 1_000_000_000:.1f}B"
    if vol >= 1_000_000:
        return f"{vol / 1_000_000:.1f}M"
    if vol >= 1_000:
        return f"{vol / 1_000:.1f}K"
    return str(vol)


def _stock_color(change: float) -> str:
    if change > 0:
        return COLORS["stock_up"]
    if change < 0:
        return COLORS["stock_down"]
    return COLORS["stock_flat"]


class DualScreenRenderer:
    def __init__(self) -> None:
        self.f_xs = _load_font(FONT_REG, 11)
        self.f_sm = _load_font(FONT_BOLD, 13)
        self.f_md = _load_font(FONT_BOLD, 18)
        self.f_lg = _load_font(FONT_BOLD, 28)

    def _draw_progress_bar(
        self,
        draw: ImageDraw.ImageDraw,
        progress: float | None,
        color: str | None = None,
    ) -> None:
        """在螢幕最底部繪製極細微 2px 輪播倒數進度條"""
        if progress is None:
            return
        clamped = max(0.0, min(1.0, progress))
        y1 = SCREEN_HEIGHT - 2
        y2 = SCREEN_HEIGHT - 1
        draw.rectangle([0, y1, SCREEN_WIDTH - 1, y2], fill=COLORS["grid"])
        fill_w = int(SCREEN_WIDTH * clamped)
        if fill_w > 0:
            draw.rectangle(
                [0, y1, min(SCREEN_WIDTH - 1, fill_w), y2],
                fill=color or COLORS["dl"],
            )

    def _draw_dashed_hline(
        self,
        draw: ImageDraw.ImageDraw,
        x1: int,
        x2: int,
        y: float,
        color: str,
        dash: int = 4,
        gap: int = 3,
    ) -> None:
        yi = int(round(y))
        x = x1
        while x < x2:
            seg_end = min(x + dash, x2)
            draw.line([x, yi, seg_end, yi], fill=color, width=1)
            x += dash + gap

    def _draw_intraday_chart(
        self,
        draw: ImageDraw.ImageDraw,
        box: tuple[int, int, int, int],
        title: str,
        closes: list[float],
        prev_close: float,
        line_color: str,
    ) -> None:
        gx1, gy1, gx2, gy2 = box
        draw.rounded_rectangle(
            [gx1, gy1, gx2, gy2],
            radius=6,
            fill=COLORS["panel"],
            outline=COLORS["border"],
        )

        # 背景水平格線
        for i in range(1, 4):
            y = gy1 + (gy2 - gy1) * i // 4
            draw.line([gx1 + 4, y, gx2 - 4, y], fill=COLORS["grid"], width=1)

        draw.text((gx1 + 7, gy1 + 4), title, font=self.f_xs, fill=COLORS["text_dim"])
        prev_txt = f"PREV {prev_close:,.1f}" if prev_close >= 1000 else f"PREV {prev_close:.2f}"
        draw.text(
            (gx2 - 7, gy1 + 4),
            prev_txt,
            font=self.f_xs,
            fill=COLORS["text_dim"],
            anchor="ra",
        )

        plot_x1 = gx1 + 8
        plot_x2 = gx2 - 8
        plot_y1 = gy1 + 20
        plot_y2 = gy2 - 8
        plot_h = max(1, plot_y2 - plot_y1)
        plot_w = max(1, plot_x2 - plot_x1)

        if len(closes) < 2:
            draw.text(
                ((gx1 + gx2) // 2, (plot_y1 + plot_y2) // 2),
                "AWAITING INTRADAY DATA",
                font=self.f_xs,
                fill=COLORS["text_dim"],
                anchor="mm",
            )
            return

        all_vals = closes + ([prev_close] if prev_close > 0 else [])
        v_min = min(all_vals)
        v_max = max(all_vals)
        span = v_max - v_min
        if span <= 1e-6:
            span = max(v_max * 0.01, 1.0)
            v_min -= span / 2
            v_max += span / 2
        else:
            pad = span * 0.1
            v_min -= pad
            v_max += pad
            span = v_max - v_min

        def _val_to_y(val: float) -> float:
            ratio = (val - v_min) / span
            return plot_y2 - ratio * plot_h

        # 昨收虛線參考基準線
        if prev_close > 0:
            ref_y = _val_to_y(prev_close)
            self._draw_dashed_hline(draw, plot_x1, plot_x2, ref_y, COLORS["text_dim"])

        # 當日走勢折線圖
        step = plot_w / (len(closes) - 1)
        pts = [
            (plot_x1 + i * step, _val_to_y(val))
            for i, val in enumerate(closes)
        ]
        draw.line(pts, fill=line_color, width=2)

    def render_screen_1(
        self,
        snap: NetworkSnapshot,
        progress: float | None = None,
    ) -> Image.Image:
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
        self._draw_progress_bar(draw, progress, COLORS["dl"])
        return img

    def render_screen_2(
        self,
        snap: NetworkSnapshot,
        progress: float | None = None,
    ) -> Image.Image:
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
        self._draw_progress_bar(draw, progress, COLORS["dl"])
        return img

    def render_stock_index(
        self,
        quote: StockQuote | None,
        progress: float = 0.0,
    ) -> Image.Image:
        """螢幕 1（股市模式）：台灣加權指數 TAIEX + 當日走勢圖"""
        img = Image.new("RGB", (SCREEN_WIDTH, SCREEN_HEIGHT), COLORS["bg"])
        draw = ImageDraw.Draw(img)

        # 1. 頂部狀態列
        draw.rectangle([0, 0, 240, 28], fill=COLORS["panel"])
        draw.line([0, 28, 240, 28], fill=COLORS["border"], width=1)
        draw.text((8, 7), "TAIEX ^TWII", font=self.f_sm, fill=COLORS["text_main"])

        is_open = quote is not None and quote.market_state == "REGULAR"
        badge_txt = "OPEN" if is_open else "CLOSED"
        badge_col = COLORS["ok"] if is_open else COLORS["stock_flat"]
        draw.rounded_rectangle([120, 5, 172, 23], radius=4, fill=badge_col)
        draw.text((146, 14), badge_txt, font=self.f_xs, fill="#0B0F19", anchor="mm")

        upd_txt = quote.updated_at if quote is not None else "--:--:--"
        draw.text((232, 8), upd_txt, font=self.f_xs, fill=COLORS["text_dim"], anchor="ra")

        if quote is None:
            draw.rounded_rectangle(
                [8, 36, 232, 232],
                radius=6,
                fill=COLORS["panel"],
                outline=COLORS["border"],
            )
            draw.text(
                (120, 120),
                "TAIEX SYNCING...",
                font=self.f_sm,
                fill=COLORS["dl"],
                anchor="mm",
            )
            draw.text(
                (120, 144),
                "FETCHING YAHOO FINANCE",
                font=self.f_xs,
                fill=COLORS["text_dim"],
                anchor="mm",
            )
            self._draw_progress_bar(draw, progress, COLORS["dl"])
            return img

        col = _stock_color(quote.change)
        is_alert = abs(quote.change_pct) >= STOCK_ALERT_STEP_PCT

        # 2. 中央核心區：大盤即時點數 + 漲跌點數與百分比 + H/L
        draw.rounded_rectangle(
            [8, 35, 232, 134],
            radius=6,
            fill=COLORS["panel"],
            outline=col if is_alert else COLORS["border"],
            width=2 if is_alert else 1,
        )
        draw.rectangle([8, 35, 12, 134], fill=col)

        price_txt = f"{quote.price:,.2f}"
        price_font = self.f_lg if len(price_txt) <= 10 else self.f_md
        draw.text((124, 57), price_txt, font=price_font, fill=COLORS["text_main"], anchor="mm")

        sign = "+" if quote.change > 0 else ""
        chg_txt = f"{sign}{quote.change:,.2f} ({sign}{quote.change_pct:.2f}%)"
        if is_alert:
            draw.rounded_rectangle([22, 76, 222, 98], radius=4, fill=col)
            draw.text((122, 87), chg_txt, font=self.f_sm, fill="#0B0F19", anchor="mm")
        else:
            draw.text((124, 87), chg_txt, font=self.f_sm, fill=col, anchor="mm")

        draw.line([16, 105, 224, 105], fill=COLORS["grid"], width=1)
        draw.text(
            (20, 119),
            f"H {quote.day_high:,.1f}",
            font=self.f_xs,
            fill=COLORS["stock_up"],
            anchor="lm",
        )
        draw.text(
            (224, 119),
            f"L {quote.day_low:,.1f}",
            font=self.f_xs,
            fill=COLORS["stock_down"],
            anchor="rm",
        )

        # 3. 底部圖表區：當日走勢折線圖 + 昨收虛線參考線
        self._draw_intraday_chart(
            draw,
            (8, 142, 232, 232),
            "INTRADAY",
            quote.intraday_closes,
            quote.prev_close,
            col,
        )
        self._draw_progress_bar(draw, progress, COLORS["dl"])
        return img

    def render_stock_quote(
        self,
        quote: StockQuote | None,
        idx: int,
        total: int,
        progress: float = 0.0,
    ) -> Image.Image:
        """螢幕 2（個股輪播模式）：權值股即時報價 + 漲跌幅徽章 + 當日走勢圖"""
        img = Image.new("RGB", (SCREEN_WIDTH, SCREEN_HEIGHT), COLORS["bg"])
        draw = ImageDraw.Draw(img)

        # 1. 頂部狀態列：代號簡稱 + 輪播頁碼點與 [1/4]
        draw.rectangle([0, 0, 240, 28], fill=COLORS["panel"])
        draw.line([0, 28, 240, 28], fill=COLORS["border"], width=1)

        if quote is not None:
            code = quote.symbol.replace(".TW", "")
            title_txt = f"{code} {quote.name}"
        else:
            title_txt = "WATCHLIST"
        draw.text((8, 7), title_txt, font=self.f_sm, fill=COLORS["text_main"])

        page_txt = f"[{idx + 1}/{max(1, total)}]"
        draw.text((232, 8), page_txt, font=self.f_xs, fill=COLORS["dl"], anchor="ra")

        # 頁碼指示點
        if total > 0:
            dot_spacing = 8
            start_x = 192 - (total - 1) * dot_spacing
            for i in range(total):
                cx = start_x + i * dot_spacing
                dot_col = COLORS["dl"] if i == idx else COLORS["grid"]
                draw.ellipse([cx - 2, 12, cx + 2, 16], fill=dot_col)

        if quote is None:
            draw.rounded_rectangle(
                [8, 36, 232, 232],
                radius=6,
                fill=COLORS["panel"],
                outline=COLORS["border"],
            )
            draw.text(
                (120, 120),
                "SYNCING QUOTE...",
                font=self.f_sm,
                fill=COLORS["dl"],
                anchor="mm",
            )
            draw.text(
                (120, 144),
                page_txt,
                font=self.f_xs,
                fill=COLORS["text_dim"],
                anchor="mm",
            )
            self._draw_progress_bar(draw, progress, COLORS["dl"])
            return img

        col = _stock_color(quote.change)
        is_alert = abs(quote.change_pct) >= STOCK_ALERT_STEP_PCT

        # 2. 中央核心區：股價 + 漲跌幅徽章（>= 2% 醒目外框強調）+ H/L/成交量
        draw.rounded_rectangle(
            [8, 35, 232, 134],
            radius=6,
            fill=COLORS["panel"],
            outline=col if is_alert else COLORS["border"],
            width=2 if is_alert else 1,
        )
        draw.rectangle([8, 35, 12, 134], fill=col)

        price_txt = f"{quote.price:,.2f}"
        price_font = self.f_lg if len(price_txt) <= 10 else self.f_md
        draw.text((124, 56), price_txt, font=price_font, fill=COLORS["text_main"], anchor="mm")

        sign = "+" if quote.change > 0 else ""
        chg_txt = f"{sign}{quote.change:.2f} ({sign}{quote.change_pct:.2f}%)"
        if is_alert:
            draw.rounded_rectangle(
                [22, 74, 222, 98],
                radius=5,
                fill=col,
                outline=COLORS["text_main"],
                width=1,
            )
            draw.text((122, 86), chg_txt, font=self.f_sm, fill="#0B0F19", anchor="mm")
        else:
            draw.rounded_rectangle(
                [28, 75, 216, 97],
                radius=5,
                fill=COLORS["bg"],
                outline=col,
                width=1,
            )
            draw.text((122, 86), chg_txt, font=self.f_sm, fill=col, anchor="mm")

        draw.line([16, 105, 224, 105], fill=COLORS["grid"], width=1)
        hl_txt = f"H:{quote.day_high:.1f} L:{quote.day_low:.1f}"
        draw.text((18, 119), hl_txt, font=self.f_xs, fill=COLORS["text_dim"], anchor="lm")
        draw.text(
            (224, 119),
            f"V:{_format_volume(quote.volume)}",
            font=self.f_xs,
            fill=COLORS["dl"],
            anchor="rm",
        )

        # 3. 底部圖表區：當日走勢折線圖 + 昨收虛線參考線
        self._draw_intraday_chart(
            draw,
            (8, 142, 232, 232),
            "5M CHART",
            quote.intraday_closes,
            quote.prev_close,
            col,
        )
        self._draw_progress_bar(draw, progress, COLORS["dl"])
        return img
