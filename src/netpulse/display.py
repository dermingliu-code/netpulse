import gc
import threading
import time
from datetime import datetime

import RPi.GPIO as GPIO
from luma.core.interface.serial import spi
from luma.lcd.device import st7789
from PIL import Image

from .config import (
    BRIGHTNESS_SCHEDULE,
    DISPLAY_1,
    DISPLAY_2,
    DisplayPinConfig,
    PWM_FREQUENCY,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SPI_BUS_SPEED_HZ,
)


class DualST7789Manager:
    def __init__(self) -> None:
        GPIO.setmode(GPIO.BCM)
        GPIO.setwarnings(False)

        self._lock = threading.Lock()
        self._screen_enabled = True
        self._need_clear = False
        self._current_brightness = self._get_target_brightness()
        self.pwm1: GPIO.PWM | None
        self.pwm2: GPIO.PWM | None
        self.pwm1, self.disp1 = self._init_display(DISPLAY_1, self._current_brightness)
        time.sleep(0.1)
        self.pwm2, self.disp2 = self._init_display(DISPLAY_2, self._current_brightness)
        time.sleep(0.1)

    def _get_target_brightness(self) -> int:
        hour = datetime.now().hour
        for start_h, end_h, level in BRIGHTNESS_SCHEDULE:
            if start_h <= hour < end_h:
                return level
        return 80

    def _init_display(self, cfg: DisplayPinConfig, initial_duty: int) -> tuple[GPIO.PWM, st7789]:
        GPIO.setup(cfg.bl, GPIO.OUT)
        pwm = GPIO.PWM(cfg.bl, PWM_FREQUENCY)
        pwm.start(initial_duty)

        serial = spi(
            port=cfg.port,
            device=cfg.device,
            gpio_DC=cfg.dc,
            gpio_RST=cfg.rst,
            bus_speed_hz=SPI_BUS_SPEED_HZ,
        )
        device = st7789(
            serial,
            width=SCREEN_WIDTH,
            height=SCREEN_HEIGHT,
            rotate=cfg.rotate,
        )
        return pwm, device

    @property
    def is_screen_enabled(self) -> bool:
        with self._lock:
            return self._screen_enabled

    def consume_clear_flag(self) -> bool:
        with self._lock:
            if self._need_clear:
                self._need_clear = False
                return True
            return False

    def set_screen_power(self, enabled: bool) -> None:
        with self._lock:
            if not enabled:
                self._screen_enabled = False
                self._need_clear = True
                if self.pwm1 is not None:
                    self.pwm1.ChangeDutyCycle(0)
                if self.pwm2 is not None:
                    self.pwm2.ChangeDutyCycle(0)
                self._current_brightness = 0
            else:
                self._screen_enabled = True
                self._need_clear = False
                target = self._get_target_brightness()
                if self.pwm1 is not None:
                    self.pwm1.ChangeDutyCycle(target)
                if self.pwm2 is not None:
                    self.pwm2.ChangeDutyCycle(target)
                self._current_brightness = target

    def update_brightness(self) -> int:
        with self._lock:
            if not self._screen_enabled:
                return 0
            target = self._get_target_brightness()
            if target != self._current_brightness:
                if self.pwm1 is not None:
                    self.pwm1.ChangeDutyCycle(target)
                if self.pwm2 is not None:
                    self.pwm2.ChangeDutyCycle(target)
                self._current_brightness = target
            return self._current_brightness

    def _prepare_image(self, img: Image.Image, bgr: bool) -> Image.Image:
        if not bgr:
            return img
        r, g, b = img.split()
        return Image.merge("RGB", (b, g, r))

    def update(self, img1: Image.Image, img2: Image.Image) -> None:
        self.disp1.display(self._prepare_image(img1, DISPLAY_1.bgr))
        self.disp2.display(self._prepare_image(img2, DISPLAY_2.bgr))

    def clear(self) -> None:
        black = Image.new("RGB", (SCREEN_WIDTH, SCREEN_HEIGHT), "black")
        self.update(black, black)

    def shutdown(self) -> None:
        self.clear()
        with self._lock:
            for attr in ("pwm1", "pwm2"):
                pwm = getattr(self, attr, None)
                if pwm is not None:
                    pwm.ChangeDutyCycle(0)
                    pwm.stop()
                    setattr(self, attr, None)
                pwm = None
        gc.collect()
        GPIO.cleanup()
