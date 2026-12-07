"""Detented metal encoder. Taps never change a setting; one release commits a drag."""
import math
from functools import lru_cache

from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle
from kivy.core.text import Label as CoreLabel
from kivy.animation import Animation
from kivy.metrics import dp
from kivy.properties import NumericProperty
from kivy.uix.widget import Widget
from kivy.graphics.texture import Texture

from config import theme
import sounds


# Vector paths on a 12 × 12 grid; independent of platform fonts and emoji.
PAGE_ICONS = {
    'home': ((1, 4, 1, 8), (3, 2, 3, 10), (3, 6, 9, 6), (9, 2, 9, 10), (11, 4, 11, 8)),
    'archive': ((1, 2, 1, 10, 4, 10, 6, 9, 8, 10, 11, 10, 11, 2, 8, 2, 6, 1, 4, 2, 1, 2), (6, 1, 6, 9)),
    'body': ((1, 1, 1, 3, 3, 5, 9, 5, 11, 3, 11, 1), (4, 8, 4, 10, 6, 11, 8, 10, 8, 8, 6, 7, 4, 8)),
    'stats': ((1, 11, 1, 1, 11, 1), (4, 3, 4, 6), (7, 3, 7, 8), (10, 3, 10, 11)),
    'ai': ((1, 10, 11, 10, 11, 4, 6, 4, 3, 1, 3, 4, 1, 4, 1, 10), (4, 7, 5, 7), (7, 7, 8, 7)),
}


@lru_cache(maxsize=1)
def _machined_face():
    """Reusable anisotropic metal surface, not a stack of visibly banded circles."""
    size = 256
    pixels = bytearray(size * size * 4)
    for py in range(size):
        for px in range(size):
            x, y = (px - 127.5) / 127.5, (py - 127.5) / 127.5
            radius = math.hypot(x, y)
            angle = math.atan2(y, x)
            reflection = (0.5 + 0.5 * math.cos(3 * angle - 0.65)) ** 7
            broad_light = max(0, (-x + y) * 0.35)
            machining = math.sin(radius * 870) * 0.012
            grain = (((px * 17 + py * 97) % 31) / 30 - 0.5) * 0.012
            light = .18 + reflection * .24 + broad_light * .1 + machining + grain
            edge = min(1, max(0, (radius - .91) / .09))
            light *= 1 - edge * .35
            offset = (py * size + px) * 4
            for channel, tint in enumerate((.84, 1.0, 1.12)):
                pixels[offset + channel] = int(min(1, max(0, light * tint)) * 255)
            pixels[offset + 3] = 255
    texture = Texture.create(size=(size, size), colorfmt='rgba')
    texture.blit_buffer(bytes(pixels), colorfmt='rgba', bufferfmt='ubyte')
    texture.mag_filter = 'linear'
    texture.min_filter = 'linear'
    return texture


class RotaryEncoder(Widget):
    ticks = NumericProperty(0)

    def __init__(self, on_preview, on_commit, value=0, minimum=0, maximum=None,
                 spring=False, select_on_tap=False, icons=(), **kwargs):
        super().__init__(**kwargs)
        self.value = value
        self.minimum = minimum
        self.maximum = maximum
        self.spring = spring
        self.select_on_tap = select_on_tap and not spring and maximum is not None and maximum > minimum
        self.icons = icons
        self._labels = {}
        self._preview = on_preview
        self._commit = on_commit
        self._uid = None
        self._origin = 0
        self._last_angle = None
        self._rotation = 0
        self._face_texture = None if icons else _machined_face()
        self.bind(pos=self._draw, size=self._draw, ticks=self._draw)

    def _angle(self):
        if self.spring:
            return 90 - max(-3, min(3, self.ticks)) * 18
        if self.maximum is not None:
            value = max(self.minimum, min(self.maximum, self.value + self.ticks))
            return 225 - (value-self.minimum) / max(1, self.maximum-self.minimum) * 270
        return 120-self.ticks*12

    def _label(self, text, x, y, size):
        key = (text, size)
        if key not in self._labels:
            label = CoreLabel(text=text, font_size=size, color=theme.TEXT_SECONDARY)
            label.refresh()
            self._labels[key] = label.texture
        texture = self._labels[key]
        Rectangle(texture=texture, pos=(x-texture.width/2, y-texture.height/2), size=texture.size)

    def _bounded_ticks(self, ticks):
        if not self.spring and self.maximum is not None:
            return max(self.minimum-self.value, min(self.maximum-self.value, ticks))
        return ticks

    def _icon_offsets(self):
        return max(0, min(dp(22), self.width / 2 - dp(7))), max(0, min(dp(17), self.height / 2 - dp(8)))

    def _page_dial_center(self):
        return round(self.center_x), round(self.center_y - dp(3))

    def _draw_icons(self, x, y, divisions):
        offset_x, offset_y = self._icon_offsets()
        for index, paths in enumerate(self.icons):
            angle = math.radians(225 - index * 270 / divisions)
            cx = round(x + math.cos(angle) * offset_x)
            cy = round(y + math.sin(angle) * offset_y)
            active = index + self.minimum == self.value + self.ticks
            if active:
                Color(.025, .13, .12, 1)
                RoundedRectangle(pos=(cx - dp(6), cy - dp(6)), size=(dp(12), dp(12)), radius=[dp(2)])
            Color(*(theme.VFD_CYAN if active else theme.METAL_LIGHT))
            for path in paths:
                points = [round((cx if i % 2 == 0 else cy) + dp((point - 6) * .8))
                          for i, point in enumerate(path)]
                Line(points=points, width=dp(.7 if active else .6), cap='none', joint='bevel')

    def _draw_page_dial(self, x, y, radius):
        with self.canvas:
            Color(.012, .018, .022, 1)
            Ellipse(pos=(x - radius, y - radius), size=(2 * radius, 2 * radius))
            Color(.40, .46, .50, 1)
            Line(circle=(x, y, radius), width=dp(.8))
            Color(.72, .78, .81, 1)
            Line(circle=(x, y, radius, -54, 54), width=dp(.75), cap='none')
            face = radius - dp(2.5)
            Color(.09, .115, .13, 1)
            Ellipse(pos=(x - face, y - face), size=(2 * face, 2 * face))
            Color(.23, .29, .32, 1)
            Line(circle=(x, y, face), width=dp(.55))
            angle = math.radians(self._angle())
            dx, dy = math.cos(angle), math.sin(angle)
            Color(.64, .71, .74, 1)
            Line(points=(x, y, x + dx * face * .46, y + dy * face * .46), width=dp(.65), cap='none')
            Color(*theme.VFD_ORANGE)
            Line(points=(x + dx * face * .46, y + dy * face * .46,
                         x + dx * face * .90, y + dy * face * .90), width=dp(1), cap='none')
            self._draw_icons(x, y, len(self.icons) - 1)

    def _draw(self, *_):
        self.canvas.clear()
        radius = min(self.width, self.height) * .35
        x, y = self.center
        if self.icons:
            radius = min(dp(10), self.width / 4, self.height / 2 - dp(12))
            if radius > dp(5):
                self._draw_page_dial(*self._page_dial_center(), radius)
            return
        with self.canvas:
            # Inset mounting well and engraved fixed scale.
            Color(.018, .027, .035, 1)
            Ellipse(pos=(x-radius, y-radius), size=(radius*2, radius*2))
            Color(.34, .41, .45, 1)
            Line(circle=(x, y, radius), width=dp(.65))
            divisions = int(self.maximum-self.minimum) if self.maximum is not None and not self.spring else 12
            for index in range(divisions+1):
                angle = math.radians(225-index*270/divisions)
                major = self.select_on_tap or index % (2 if divisions == 12 else 5) == 0
                inner = .88 if major else .93
                Color(*(theme.VFD_CYAN if self.select_on_tap and index + self.minimum == self.value + self.ticks
                        else (.65, .74, .77, .85 if major else .48)))
                Line(points=(x+math.cos(angle)*radius*inner, y+math.sin(angle)*radius*inner,
                              x+math.cos(angle)*radius*.98, y+math.sin(angle)*radius*.98), width=dp(.55))
            Color(1, 1, 1, 1)
            if self.spring:
                for text, degrees in [('−', 155), ('0', 90), ('+', 25)]:
                    angle = math.radians(degrees)
                    self._label(text, x+math.cos(angle)*radius*1.22,
                                y+math.sin(angle)*radius*1.22, dp(9))
            elif self.maximum is not None:
                interval = 2 if divisions == 12 else 5 if divisions == 20 else max(1, int(math.ceil(divisions/6)))
                for number in range(int(self.minimum), int(self.maximum)+1, interval):
                    angle = math.radians(225-(number-self.minimum)*270/divisions)
                    self._label(str(number), x+math.cos(angle)*radius*1.22,
                                y+math.sin(angle)*radius*1.22, dp(8))
            # Raised barrel, drop shadow and directional rim lighting.
            Color(0, .005, .009, .85)
            Ellipse(pos=(x-radius*.82+dp(1), y-radius*.82-dp(2.5)), size=(radius*1.64, radius*1.64))
            Color(.12, .17, .21, 1)
            Ellipse(pos=(x-radius*.81, y-radius*.81), size=(radius*1.62, radius*1.62))
            Color(.63, .72, .77, .8)
            Line(ellipse=(x-radius*.81, y-radius*.81, radius*1.62, radius*1.62, 0, 180), width=dp(.7))
            for index in range(76):
                angle = index * math.tau / 76 + math.radians(self._angle())
                brightness = .19 + .29 * max(0, math.cos(angle - math.radians(125)))
                Color(brightness*.85, brightness, brightness*1.13, 1)
                Line(points=(x+math.cos(angle)*radius*.70, y+math.sin(angle)*radius*.70,
                             x+math.cos(angle)*radius*.79, y+math.sin(angle)*radius*.79), width=dp(.65))
            Color(.025, .045, .065, 1)
            Ellipse(pos=(x-radius*.70, y-radius*.70), size=(radius*1.4, radius*1.4))
            Color(1, 1, 1, 1)
            Ellipse(pos=(x-radius*.665, y-radius*.665), size=(radius*1.33, radius*1.33), texture=self._face_texture)
            Color(.69, .78, .82, .6)
            Line(circle=(x, y, radius*.675), width=dp(.55))
            angle = math.radians(self._angle())
            Color(.025, .035, .04, 1)
            Line(points=(x+math.cos(angle)*radius*.43, y+math.sin(angle)*radius*.43,
                         x+math.cos(angle)*radius*.62, y+math.sin(angle)*radius*.62), width=dp(2))
            Color(*theme.VFD_ORANGE)
            Line(points=(x+math.cos(angle)*radius*.45, y+math.sin(angle)*radius*.45,
                         x+math.cos(angle)*radius*.60, y+math.sin(angle)*radius*.60), width=dp(1.1))

    def on_touch_down(self, touch):
        if not self.collide_point(*touch.pos):
            return super().on_touch_down(touch)
        if self.disabled:
            return False
        if getattr(touch, 'is_mouse_scrolling', False):
            delta = 1 if touch.button == 'scrollup' else -1
            if self.select_on_tap and not self._bounded_ticks(delta):
                return True
            Animation.cancel_all(self, 'ticks')
            self.ticks = self._bounded_ticks(delta)
            self._preview(self.ticks)
            sounds.play_rotary_tick()
            self._commit(self.ticks)
            if self.spring:
                Animation(ticks=0, duration=.16, t='out_quad').start(self)
            return True
        if self._uid is not None:
            return False
        self._uid = touch.uid
        Animation.cancel_all(self, 'ticks')
        self.ticks = 0
        self._origin_x = touch.x
        self._origin = touch.y
        self._rotation = 0
        x, y = self._page_dial_center() if self.icons else self.center
        self._last_angle = math.atan2(touch.y - y, touch.x - x)
        self._circular = math.hypot(touch.x - x, touch.y - y) > min(self.width, self.height) * .18
        self._drag_ticks = 0
        self._moved = False
        touch.grab(self)
        return True

    def on_touch_move(self, touch):
        if touch.uid != self._uid:
            return super().on_touch_move(touch)
        if math.hypot(touch.x - self._origin_x, touch.y - self._origin) > dp(5):
            self._moved = True
        if self._circular:
            x, y = self._page_dial_center() if self.icons else self.center
            angle = math.atan2(touch.y - y, touch.x - x)
            delta = (angle-self._last_angle+math.pi) % math.tau-math.pi
            self._rotation -= delta
            self._last_angle = angle
            ticks = int(self._rotation/math.radians(18))
        else:
            # A centre grab uses vertical dragging instead of unstable angular motion.
            ticks = int((touch.x-self._origin_x)/dp(12)) if self.spring else int((touch.y-self._origin)/dp(12))
        ticks = self._bounded_ticks(ticks)
        if ticks != self._drag_ticks:
            self.ticks = ticks
            self._drag_ticks = ticks
            self._preview(ticks)
            sounds.play_rotary_tick()
        return True

    def on_touch_up(self, touch):
        if touch.uid != self._uid:
            return super().on_touch_up(touch)
        touch.ungrab(self)
        self._uid = None
        if self.spring:
            Animation(ticks=0, duration=.16, t='out_quad').start(self)
        if self._drag_ticks:
            self._commit(self._drag_ticks)
        elif self.select_on_tap and not self._moved and self.collide_point(*touch.pos):
            x, y = self._page_dial_center() if self.icons else self.center
            dx, dy = touch.x - x, touch.y - y
            if math.hypot(dx, dy) < dp(10):
                selected = self.minimum if self.value == self.maximum else self.value + 1
            else:
                if self.icons:
                    offset_x, offset_y = self._icon_offsets()
                    dx, dy = dx / max(1, offset_x), dy / max(1, offset_y)
                angle = math.degrees(math.atan2(dy, dx))
                spacing = 270 / (self.maximum - self.minimum)
                selected = min(range(self.minimum, self.maximum + 1), key=lambda index:
                               abs((angle - (225 - (index - self.minimum) * spacing) + 180) % 360 - 180))
            if selected != self.value:
                sounds.play_rotary_tick()
                self._commit(selected - self.value)
        return True
