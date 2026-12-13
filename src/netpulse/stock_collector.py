from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from .config import (
    STOCK_ALERT_STEP_PCT,
    STOCK_INDEX_SYMBOL,
    STOCK_POLL_MARKET_SEC,
    STOCK_POLL_OFFHOURS_SEC,
    STOCK_WATCHLIST,
)

if TYPE_CHECKING:
    from .notifier import TelegramNotifier

_YAHOO_CHART_HOSTS = (
    "query1.finance.yahoo.com",
    "query2.finance.yahoo.com",
)
_YAHOO_CHART_URL = (
    "https://{host}/v8/finance/chart/{symbol}?interval=5m&range=1d"
)
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


@dataclass
class StockQuote:
    symbol: str
    name: str
    price: float
    prev_close: float
    change: float
    change_pct: float
    day_high: float
    day_low: float
    volume: int
    intraday_closes: list[float] = field(default_factory=list)
    market_state: str = "CLOSED"  # "REGULAR" / "CLOSED"
    updated_at: str = "--:--:--"


@dataclass
class StockSnapshot:
    index: StockQuote | None = None
    stocks: dict[str, StockQuote] = field(default_factory=dict)
    last_sync: str = "--:--:--"


def _copy_quote(quote: StockQuote | None) -> StockQuote | None:
    if quote is None:
        return None
    return StockQuote(
        symbol=quote.symbol,
        name=quote.name,
        price=quote.price,
        prev_close=quote.prev_close,
        change=quote.change,
        change_pct=quote.change_pct,
        day_high=quote.day_high,
        day_low=quote.day_low,
        volume=quote.volume,
        intraday_closes=list(quote.intraday_closes),
        market_state=quote.market_state,
        updated_at=quote.updated_at,
    )


class StockCollector:
    """台股大盤與權值股背景採集器（純內建 urllib.request + Yahoo Finance v8 API）"""

    def __init__(self, notifier: TelegramNotifier | None = None) -> None:
        self._notifier = notifier
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._snapshot = StockSnapshot()
        self._alert_date: str = datetime.now().strftime("%Y-%m-%d")
        # symbol -> (highest_positive_tier_sent, lowest_negative_tier_sent)
        self._alert_tiers: dict[str, tuple[int, int]] = {}

    @staticmethod
    def _is_market_hours(now: datetime | None = None) -> bool:
        """台股開盤監控時段：週一至週五 08:55 - 13:35"""
        dt = now or datetime.now()
        if dt.weekday() >= 5:
            return False
        hm = (dt.hour, dt.minute)
        return (8, 55) <= hm <= (13, 35)

    def _get_poll_interval(self) -> float:
        return (
            STOCK_POLL_MARKET_SEC
            if self._is_market_hours()
            else STOCK_POLL_OFFHOURS_SEC
        )

    def _fetch_quote(self, symbol: str, name: str) -> StockQuote | None:
        encoded = urllib.parse.quote(symbol, safe="")
        payload: dict | None = None
        last_exc: Exception | None = None

        for idx, host in enumerate(_YAHOO_CHART_HOSTS):
            url = _YAHOO_CHART_URL.format(host=host, symbol=encoded)
            req = urllib.request.Request(
                url,
                headers={"User-Agent": _USER_AGENT},
                method="GET",
            )
            try:
                with urllib.request.urlopen(req, timeout=8) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
                    payload = json.loads(raw)
                    break
            except urllib.error.HTTPError as exc:
                last_exc = exc
                if exc.code == 429 and idx + 1 < len(_YAHOO_CHART_HOSTS):
                    time.sleep(0.5)
                    continue
                raise

        if payload is None:
            if last_exc is not None:
                raise last_exc
            return None

        results = (payload.get("chart") or {}).get("result") or []
        if not results:
            return None

        item = results[0] or {}
        meta = item.get("meta") or {}
        indicators = (item.get("indicators") or {}).get("quote") or []
        quote_series = indicators[0] if indicators and isinstance(indicators[0], dict) else {}

        raw_closes = quote_series.get("close") or []
        intraday_closes = [float(c) for c in raw_closes if c is not None]

        raw_highs = quote_series.get("high") or []
        valid_highs = [float(h) for h in raw_highs if h is not None]

        raw_lows = quote_series.get("low") or []
        valid_lows = [float(lo) for lo in raw_lows if lo is not None]

        raw_vols = quote_series.get("volume") or []
        valid_vols = [int(v) for v in raw_vols if v is not None]

        prev_close_raw = meta.get("previousClose")
        if prev_close_raw is None or prev_close_raw <= 0:
            prev_close_raw = meta.get("chartPreviousClose")

        price_raw = meta.get("regularMarketPrice")
        if price_raw is None:
            price_raw = intraday_closes[-1] if intraday_closes else prev_close_raw
        if price_raw is None:
            return None

        price = float(price_raw)
        if prev_close_raw is not None and float(prev_close_raw) > 0:
            prev_close = float(prev_close_raw)
        elif intraday_closes:
            prev_close = intraday_closes[0]
        else:
            prev_close = price

        change = price - prev_close
        change_pct = (change / prev_close * 100.0) if prev_close > 0 else 0.0

        day_high_raw = meta.get("regularMarketDayHigh")
        if day_high_raw is not None and float(day_high_raw) > 0:
            day_high = float(day_high_raw)
        elif valid_highs:
            day_high = max(valid_highs)
        elif intraday_closes:
            day_high = max(intraday_closes)
        else:
            day_high = price

        day_low_raw = meta.get("regularMarketDayLow")
        if day_low_raw is not None and float(day_low_raw) > 0:
            day_low = float(day_low_raw)
        elif valid_lows:
            day_low = min(valid_lows)
        elif intraday_closes:
            day_low = min(intraday_closes)
        else:
            day_low = price

        vol_raw = meta.get("regularMarketVolume")
        if vol_raw is not None and int(vol_raw) > 0:
            volume = int(vol_raw)
        else:
            volume = sum(valid_vols)

        raw_state = meta.get("marketState")
        if raw_state is not None:
            market_state = "REGULAR" if str(raw_state).upper() == "REGULAR" else "CLOSED"
        else:
            now = datetime.now()
            is_open = now.weekday() < 5 and (9, 0) <= (now.hour, now.minute) <= (13, 30)
            market_state = "REGULAR" if is_open else "CLOSED"

        updated_at = datetime.now().strftime("%H:%M:%S")
        return StockQuote(
            symbol=symbol,
            name=name,
            price=price,
            prev_close=prev_close,
            change=change,
            change_pct=change_pct,
            day_high=day_high,
            day_low=day_low,
            volume=volume,
            intraday_closes=intraday_closes,
            market_state=market_state,
            updated_at=updated_at,
        )

    def _check_step_alert(self, quote: StockQuote) -> None:
        if self._notifier is None or STOCK_ALERT_STEP_PCT <= 0:
            return

        today = datetime.now().strftime("%Y-%m-%d")
        if today != self._alert_date:
            self._alert_date = today
            self._alert_tiers.clear()

        # Python int() 向零取整：+2.3% -> +1、-4.1% -> -2
        tier = int(quote.change_pct / STOCK_ALERT_STEP_PCT)
        if tier == 0:
            return

        max_pos, min_neg = self._alert_tiers.get(quote.symbol, (0, 0))
        triggered = False
        if tier >= 1 and tier > max_pos:
            self._alert_tiers[quote.symbol] = (tier, min_neg)
            triggered = True
        elif tier <= -1 and tier < min_neg:
            self._alert_tiers[quote.symbol] = (max_pos, tier)
            triggered = True

        if triggered:
            try:
                self._notifier.send_stock_alert(quote)
            except Exception:
                pass

    def _poll_once(self) -> None:
        any_updated = False

        # 1. 加權指數
        idx_sym, idx_name = STOCK_INDEX_SYMBOL
        try:
            idx_quote = self._fetch_quote(idx_sym, idx_name)
        except Exception:
            idx_quote = None

        if idx_quote is not None:
            any_updated = True
            with self._lock:
                self._snapshot.index = idx_quote
            self._check_step_alert(idx_quote)

        # 2. 觀察清單個股（單檔失敗時保留前次快取，間隔 0.4s 避免觸發限流）
        for sym, name in STOCK_WATCHLIST:
            if self._stop_event.wait(0.4):
                break
            try:
                quote = self._fetch_quote(sym, name)
            except Exception:
                quote = None

            if quote is not None:
                any_updated = True
                with self._lock:
                    self._snapshot.stocks[sym] = quote
                self._check_step_alert(quote)

        if any_updated:
            sync_time = datetime.now().strftime("%H:%M:%S")
            with self._lock:
                self._snapshot.last_sync = sync_time

    def _poll_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self._poll_once()
            except Exception:
                pass
            interval = self._get_poll_interval()
            if self._stop_event.wait(interval):
                break

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._poll_loop,
            daemon=True,
            name="StockCollectorThread",
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def get_snapshot(self) -> StockSnapshot:
        with self._lock:
            return StockSnapshot(
                index=_copy_quote(self._snapshot.index),
                stocks={
                    sym: q_copy
                    for sym, q in self._snapshot.stocks.items()
                    if (q_copy := _copy_quote(q)) is not None
                },
                last_sync=self._snapshot.last_sync,
            )
