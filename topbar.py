from datetime import datetime, timedelta
import os
import weakref

from kivy.uix.boxlayout import BoxLayout
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.button import Button
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.widget import Widget
from kivy.clock import Clock
from kivy.graphics import Color, Rectangle, Line
from kivy.metrics import dp
from config import theme
from utils.instrument import StatusLamp
from utils import fx
import database as db
from llm_config import LLMConfig
import sounds


class HamburgerButton(Button):
    def __init__(self, **kwargs):
        super().__init__(size_hint=(None, None), size=(dp(44), dp(44)),
                         background_normal="", background_color=(0, 0, 0, 0), **kwargs)
        self._line_color = theme.TEXT_SECONDARY
        self.bind(pos=self._draw, size=self._draw)
        self.bind(on_press=self._on_down, on_release=self._on_up)

    def _on_down(self, *_):
        sounds.play_click()
        self._line_color = sounds.lighten(theme.TEXT_SECONDARY)
        self._draw()

    def _on_up(self, *_):
        self._line_color = theme.TEXT_SECONDARY
        self._draw()

    def _draw(self, *args):
        self.canvas.after.clear()
        x = self.x + self.width * 0.18
        w = self.width * 0.64
        h = dp(2)
        gap = dp(5)
        cy = self.y + self.height / 2
        with self.canvas.after:
            Color(*self._line_color)
            for i in range(3):
                Rectangle(pos=(x, cy + (i - 1) * (h + gap)), size=(w, h))


class RestTimerController:
    """Single wall-clock timer shared by every page's persistent topbar."""

    def __init__(self):
        self._meters = weakref.WeakSet()
        self._event = Clock.schedule_interval(self._tick, 0.25)

    def register(self, meter):
        self._meters.add(meter)
        self._tick()

    def start_current(self):
        current = next((item for item in db.get_today_plan() if not item["completed"]), None)
        if current is None or current["item_type"] != "strength":
            return False
        duration = int(current.get("target_rest_seconds") or 120)
        if not db.start_rest_timer(current["id"], duration):
            return False
        sounds.play_click()
        self._tick()
        return True

    def _tick(self, *_):
        session = db.get_today_training_session()
        progress = 0.0
        remaining = None
        complete = False
        if session and session.get("rest_ends_at") and session.get("rest_duration_seconds"):
            try:
                ends_at = datetime.fromisoformat(session["rest_ends_at"])
                duration = max(1, int(session["rest_duration_seconds"]))
                remaining_float = (ends_at - datetime.now()).total_seconds()
                remaining = max(0, int(remaining_float + 0.999))
                progress = min(1.0, max(0.0, 1.0 - remaining_float / duration))
                complete = remaining_float <= 0
            except (TypeError, ValueError):
                pass
        for meter in tuple(self._meters):
            meter.set_timer_state(progress, remaining, complete)
        if complete and session and not session.get("rest_notified"):
            if db.mark_rest_timer_notified():
                sounds.play_rest_complete()
        return True


_REST_TIMER = RestTimerController()


class BusMeter(Widget):
    """Between-set recovery timer progress and countdown button state."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._progress = 0.0
        self._complete = False
        self.status_label = None
        with self.canvas:
            self._bg_color = Color(*theme.DISPLAY_GLASS)
            self._bg = Rectangle(pos=self.pos, size=self.size)
            self._edge_color = Color(*theme.METAL_DARK)
            self._edge = Line(rectangle=(*self.pos, *self.size), width=dp(0.8))
            self._segments = []
            for _ in range(10):
                color = Color(*theme.VFD_BLUE_DIM)
                rect = Rectangle(pos=self.pos, size=(0, 0))
                self._segments.append((color, rect))
        self.bind(pos=self._draw, size=self._draw)
        self._draw()
        _REST_TIMER.register(self)

    def set_timer_state(self, progress, remaining, complete):
        self._progress = progress
        self._complete = complete
        if self.status_label is not None:
            self.status_label.text = '' if remaining is None or complete else f'{remaining // 60:02d}:{remaining % 60:02d}'
            self.status_label.color = (theme.LED_GREEN if complete else
                                        theme.VFD_ORANGE if remaining is not None else
                                        theme.VFD_CYAN)
        self._draw()

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            touch.grab(self)
            return True
        return super().on_touch_down(touch)

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            if self.collide_point(*touch.pos):
                _REST_TIMER.start_current()
            return True
        return super().on_touch_up(touch)

    def _draw(self, *_):
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._edge.rectangle = (*self.pos, *self.size)
        available = max(0, self.width - dp(6))
        gap = min(dp(2), available / 20)
        segment_w = (available - gap * 9) / len(self._segments)
        segment_h = max(dp(2), self.height - dp(6))
        x = self.x + dp(3)
        y = self.y + dp(3)
        lit_count = int(self._progress * len(self._segments) + 0.999)
        for index, (color, rect) in enumerate(self._segments):
            if index < lit_count:
                color.rgba = theme.LED_GREEN if self._complete else theme.VFD_ORANGE
            else:
                color.rgba = theme.METAL_DARK
            rect.pos = (x, y)
            rect.size = (segment_w, segment_h)
            x += segment_w + gap

    def stop(self):
        pass


class CountdownButton(Button):
    """Small stopwatch key; the remaining time appears beside its icon."""

    def __init__(self, **kwargs):
        super().__init__(size_hint_x=None, width=dp(22), color=theme.VFD_CYAN, font_size=dp(9),
                         background_normal='', background_color=theme.METAL_DARK, **kwargs)
        self.bind(text=self._resize, pos=self._draw, size=self._draw, color=self._draw)

    def _resize(self, *_):
        self.width = dp(46 if self.text else 22)
        self.padding = (dp(13 if self.text else 0), 0)
        self._draw()

    def _draw(self, *_):
        x = round(self.x + dp(9)) if self.text else round(self.center_x)
        y = round(self.center_y - dp(1))
        self.canvas.after.remove_group('stopwatch')
        with self.canvas.after:
            Color(*self.color, group='stopwatch')
            Line(circle=(x, y, dp(4)), width=dp(.7), group='stopwatch')
            Line(points=(x - dp(1.5), y + dp(6), x + dp(1.5), y + dp(6)), width=dp(.65), group='stopwatch')
            Line(points=(x, y + dp(2.5), x, y, x + dp(1.6), y - dp(1)), width=dp(.65), group='stopwatch')


class SystemBus(BoxLayout):
    """Persistent compact equipment-status group for the right side of TopBar."""

    def __init__(self, **kwargs):
        super().__init__(orientation="vertical", size_hint=(None, None),
                         size=(dp(158), dp(44)), padding=[dp(5), dp(3)],
                         spacing=dp(1), **kwargs)
        with self.canvas.before:
            Color(*theme.PANEL)
            self._bg = Rectangle(pos=self.pos, size=self.size)
            Color(*theme.METAL)
            self._border = Line(rectangle=(*self.pos, *self.size), width=dp(0.8))
            Color(*theme.GLASS_HIGHLIGHT)
            self._highlight = Rectangle(pos=self.pos, size=(self.width, dp(1)))
        self.bind(pos=self._draw_frame, size=self._draw_frame)
        fx.surface(self, 'glass', theme.VFD_BLUE, cut=4)

        top = BoxLayout(size_hint_y=None, height=dp(10), spacing=dp(4))
        bus_label = Label(text="SYSTEM BUS", color=theme.METAL_LIGHT, font_size=dp(8),
                          halign="left", valign="middle")
        bus_label.bind(size=bus_label.setter("text_size"))
        top.add_widget(bus_label)
        self._time = Label(text="--:--:--", color=theme.VFD_ORANGE, font_size=dp(9),
                           size_hint_x=None, width=dp(52), halign="right", valign="middle")
        self._time.bind(size=self._time.setter("text_size"))
        top.add_widget(self._time)
        self.add_widget(top)

        rails = BoxLayout(size_hint_y=None, height=dp(11), spacing=dp(3))
        for label_text, color, breathe in (
                ("LNK", theme.VFD_BLUE, False),
                ("AI", theme.VFD_ORANGE, True),
                ("SYN", theme.LED_GREEN, False)):
            rail = BoxLayout(spacing=dp(2))
            label = Label(text=label_text, color=theme.TEXT_MUTED, font_size=dp(8),
                          size_hint_x=None, width=dp(18), halign="left", valign="middle")
            label.bind(size=label.setter("text_size"))
            rail.add_widget(label)
            lamp = StatusLamp(color=color, breathe=breathe,
                              size=(dp(20), dp(3)), pos_hint={"center_y": 0.5})
            if label_text == "AI":
                self._ai_lamp = lamp
            rail.add_widget(lamp)
            rails.add_widget(rail)
        self.add_widget(rails)

        scan_row = BoxLayout(size_hint_y=None, height=dp(15), spacing=dp(4))
        countdown = CountdownButton()
        countdown.bind(on_release=self._start_countdown)
        scan_row.add_widget(countdown)
        meter = BusMeter(size_hint_y=None, height=dp(11), pos_hint={'center_y': .5})
        meter.status_label = countdown
        _REST_TIMER._tick()
        scan_row.add_widget(meter)
        self.add_widget(scan_row)
        self._timer = Clock.schedule_interval(self._refresh_time, 1.0)
        self._refresh_time()

    def _start_countdown(self, *_):
        if not _REST_TIMER.start_current():
            from kivy.uix.popup import Popup
            Popup(title='组间休息倒计时', content=Label(text='请先部署含力量动作的训练计划。',
                                                       color=theme.TEXT_PRIMARY),
                  size_hint=(.88, None), height=dp(120)).open()

    def _refresh_time(self, *_):
        self._refresh_ai_state()
        session = db.get_today_training_session()
        if not session:
            self._time.text = "--:--:--"
            self._time.color = theme.TEXT_MUTED
            return True
        if session.get("duration_seconds") is not None:
            elapsed = int(session["duration_seconds"])
            self._time.color = theme.LED_GREEN
        else:
            try:
                started = datetime.fromisoformat(session["started_at"])
                elapsed = max(0, int((datetime.now() - started).total_seconds()))
            except (TypeError, ValueError):
                elapsed = 0
            self._time.color = theme.VFD_ORANGE
        hours, remainder = divmod(elapsed, 3600)
        minutes, seconds = divmod(remainder, 60)
        self._time.text = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
        return True

    def _refresh_ai_state(self):
        try:
            from llm_config import LLMConfig
            counter = getattr(self, "_ai_cfg_counter", 0) + 1
            self._ai_cfg_counter = counter
            cfg = getattr(self, "_ai_cfg_cache", None)
            if cfg is None or counter % 10 == 0:
                # 每 10 秒重读一次，避免每次刷新都读文件（Android 卡顿）
                cfg = LLMConfig.load()
                self._ai_cfg_cache = cfg
            self._ai_lamp.color = theme.LED_GREEN if cfg.is_configured else theme.VFD_ORANGE
        except Exception:
            self._ai_lamp.color = theme.VFD_ORANGE

    def _draw_frame(self, *_):
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._border.rectangle = (*self.pos, *self.size)
        self._highlight.pos = (self.x + dp(2), self.top - dp(2))
        self._highlight.size = (max(0, self.width - dp(4)), dp(1))

    def on_parent(self, _widget, parent):
        if parent is not None:
            return
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None
        for widget in self.walk():
            if isinstance(widget, BusMeter):
                widget.stop()
            elif isinstance(widget, StatusLamp):
                widget.stop()


class ChannelDisplay(BoxLayout):
    """Framed active-page display balancing the SystemBus module."""

    def __init__(self, title_text, **kwargs):
        super().__init__(orientation="vertical", padding=[dp(5), dp(3)],
                         spacing=dp(2), size_hint_x=None, width=dp(158), **kwargs)
        with self.canvas.before:
            Color(*theme.DISPLAY_GLASS)
            self._bg = Rectangle(pos=self.pos, size=self.size)
            Color(*theme.METAL)
            self._border = Line(rectangle=(*self.pos, *self.size), width=dp(0.8))
            Color(*theme.VFD_ORANGE_DIM)
            self._channel = Rectangle(pos=self.pos, size=(dp(2), self.height))
            Color(*theme.GLASS_HIGHLIGHT)
            self._highlight = Rectangle(pos=self.pos, size=(self.width, dp(1)))
        self.bind(pos=self._draw_frame, size=self._draw_frame)
        fx.surface(self, 'glass', theme.VFD_ORANGE, cut=4)

        top = BoxLayout(size_hint_y=None, height=dp(10), spacing=dp(4))
        channel_label = Label(text="CHANNEL", color=theme.VFD_ORANGE, shorten=True,
                              font_size=dp(8), halign="left", valign="middle")
        channel_label.bind(size=channel_label.setter("text_size"))
        top.add_widget(channel_label)
        self._date_label = Label(text="", color=theme.VFD_BLUE, font_size=dp(8),
                                 size_hint_x=None, width=dp(58), halign="right", valign="middle")
        self._date_label.bind(size=self._date_label.setter("text_size"))
        top.add_widget(self._date_label)
        self.add_widget(top)

        self._page = Label(markup=True,
                     color=theme.TEXT_PRIMARY, font_size=dp(9),
                     size_hint_y=None, height=dp(11), halign="left", valign="middle")
        self._page.bind(size=self._page.setter("text_size"))
        self._page.shorten = True
        self.add_widget(self._page)
        self.set_title(title_text)
        self._schedule = MiniSchedule(size_hint_y=None, height=dp(11))
        self.add_widget(self._schedule)
        self._date_timer = Clock.schedule_interval(self._refresh_date, 60)
        self._refresh_date()

    def _refresh_date(self, *_):
        self._date_label.text = datetime.now().strftime("%Y.%m.%d")
        self._schedule.refresh()
        return True

    def set_title(self, title_text):
        english, _, chinese = title_text.partition('\n')
        self._page.text = f'[b]{chinese or english} / {english}[/b]'

    def _draw_frame(self, *_):
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._border.rectangle = (*self.pos, *self.size)
        self._channel.pos = (self.x + dp(2), self.y + dp(3))
        self._channel.size = (dp(2), max(0, self.height - dp(6)))
        self._highlight.pos = (self.x + dp(2), self.top - dp(2))
        self._highlight.size = (max(0, self.width - dp(4)), dp(1))

    def on_parent(self, _widget, parent):
        if parent is None and self._date_timer is not None:
            self._date_timer.cancel()
            self._date_timer = None


class MiniSchedule(Widget):
    """Seven-slot rectangular week schedule: history cyan, today orange."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._active_dates = {}
        with self.canvas:
            self._slots = []
            for _ in range(7):
                color = Color(*theme.METAL_DARK)
                rect = Rectangle(pos=self.pos, size=(0, 0))
                self._slots.append((color, rect))
        self.bind(pos=self._draw, size=self._draw)
        self.refresh()

    def refresh(self):
        self._active_dates = db.get_active_dates()
        self._draw()

    def _draw(self, *_):
        today = datetime.now().date()
        week_start = today - timedelta(days=today.weekday())
        gap = dp(3)
        slot_w = max(dp(3), (self.width - gap * 6) / 7)
        x = self.x
        for index, (color, rect) in enumerate(self._slots):
            day = week_start + timedelta(days=index)
            if day == today:
                color.rgba = theme.VFD_ORANGE
            elif day.isoformat() in self._active_dates:
                color.rgba = theme.VFD_CYAN
            elif day > today:
                color.rgba = theme.DISPLAY_OFF
            else:
                color.rgba = theme.METAL_DARK
            rect.pos = (x, self.y + dp(2))
            rect.size = (slot_w, max(dp(2), self.height - dp(4)))
            x += slot_w + gap


class TopBar(BoxLayout):
    def __init__(self, title_text, page_selector, **kwargs):
        super().__init__(size_hint_y=None, height=dp(54), padding=[dp(8), dp(4)], spacing=dp(3), **kwargs)
        with self.canvas.before:
            Color(*theme.CHASSIS)
            self._rect = Rectangle(size=self.size, pos=self.pos)
            Color(*theme.METAL_DARK)
            self._metal = Rectangle(size=self.size, pos=self.pos)
            Color(*theme.HAIRLINE)
            self._line = Rectangle(pos=(self.x, self.y), size=(self.width, dp(1)))
        self.bind(size=self._update_rect, pos=self._update_rect)
        fx.surface(self, 'panel', theme.VFD_BLUE, cut=0)
        self._channel_display = ChannelDisplay(title_text)
        self._channel_display.size_hint_y = None
        self._channel_display.height = dp(44)
        self._left_mount = AnchorLayout(size_hint_x=None, anchor_x='left')
        self._left_mount.add_widget(self._channel_display)
        self.add_widget(self._left_mount)
        self.add_widget(page_selector)
        self._system_bus = SystemBus()
        self._right_mount = AnchorLayout(size_hint_x=None, anchor_x='right')
        self._right_mount.add_widget(self._system_bus)
        self.add_widget(self._right_mount)
        self.bind(width=self._resize_modules)
        self._resize_modules()

    def _resize_modules(self, *_):
        available = max(0, self.width - dp(22))
        module_width = min(dp(158), max(0, (available - dp(80)) / 2))
        self._left_mount.width = self._right_mount.width = module_width
        self._channel_display.width = module_width
        self._system_bus.width = module_width

    def set_title(self, title_text):
        self._channel_display.set_title(title_text)

    def _update_rect(self, *args):
        self._rect.size = self.size
        self._rect.pos = self.pos
        self._metal.pos = (self.x + dp(2), self.y + dp(2))
        self._metal.size = (max(0, self.width - dp(4)), max(0, self.height - dp(4)))
        self._line.pos = (self.x, self.y)
        self._line.size = (self.width, dp(1))
