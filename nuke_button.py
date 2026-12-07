from kivy.uix.button import Button
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.graphics import Color, Ellipse, Line, Quad, Rectangle, RoundedRectangle, Triangle
from kivy.properties import BooleanProperty, NumericProperty
from kivy.metrics import dp
import math
from datetime import date
from utils import fx
from utils.appearance import state as appearance
import theme
import database as db
import sounds

_BG_NORMAL = theme.PANEL
_BG_NUKED = (0.16, 0.035, 0.018, 1)
_ICON_NORMAL = theme.VFD_ORANGE
_ICON_NUKED = theme.LED_RED
_METAL = theme.METAL
_METAL_DARK = theme.METAL_DARK

class NukeButton(Button):
    nuked_today = BooleanProperty(False)
    _glow = NumericProperty(0.15)

    def __init__(self, accent=None, symbol='deploy', **kwargs):
        super().__init__(background_normal='', background_color=(0, 0, 0, 0),
                         halign='center', valign='bottom', padding=(0, dp(6)), font_size=dp(13), bold=True, **kwargs)
        self._accent = accent
        self._symbol = symbol
        self._bg = _BG_NORMAL
        self._icon = accent or _ICON_NORMAL
        self.bind(pos=self._draw, size=self._draw, _glow=self._draw)
        self.bind(size=self.setter('text_size'))
        self.bind(nuked_today=self._on_nuked_changed)
        appearance.bind(enhanced=self._draw)
        self.nuked_today = db.is_date_nuked(date.today().isoformat())
        Clock.schedule_once(lambda dt: self._start_glow(), 0.5)

    def _start_glow(self):
        anim = (Animation(_glow=0.32, duration=2.0, transition="linear") +
                Animation(_glow=0.05, duration=2.0, transition="linear"))
        anim.repeat = True
        anim.start(self)

    def _on_nuked_changed(self, *_):
        if self._accent is not None:
            self._bg = _BG_NORMAL
            self._icon = self._accent
        elif self.nuked_today:
            self._bg = _BG_NUKED
            self._icon = _ICON_NUKED
        else:
            self._bg = _BG_NORMAL
            self._icon = _ICON_NORMAL
        self._draw()

    def on_press(self):
        sounds.play_explosion()
        if self._accent is not None:
            self._bg = sounds.lighten(_BG_NORMAL)
            self._icon = sounds.lighten(self._accent)
        elif self.nuked_today:
            self._bg = sounds.lighten(_BG_NUKED)
            self._icon = sounds.lighten(_ICON_NUKED)
        else:
            self._bg = sounds.lighten(_BG_NORMAL)
            self._icon = sounds.lighten(_ICON_NORMAL)
        self._draw()

    def on_release(self):
        self._on_nuked_changed()

    def _draw(self, *args):
        self.canvas.before.clear()
        self.canvas.after.clear()
        x, y = self.x, self.y
        w, h = self.width, self.height
        caption_height = dp(23) if self.text else 0
        cx, cy = self.center_x, self.center_y + caption_height / 2
        bg, icon = self._bg, self._icon
        unit = min(w - dp(8), h - caption_height - dp(5))
        if unit <= 0:
            return
        outer_r = unit * .42
        face_r = outer_r * .77
        hub_r = face_r * 0.26
        face_highlight = tuple(.036 + channel * .075 for channel in icon[:3]) + (1,)
        with self.canvas.before:
            Color(*bg)
            RoundedRectangle(pos=(x, y), size=(w, h), radius=[dp(5)])
            Color(*theme.BORDER)
            Line(rounded_rectangle=(x + dp(.5), y + dp(.5), w - dp(1), h - dp(1), dp(5)), width=.65)
            Color(*icon[:3], .48 + self._glow if appearance.enhanced else .48)
            Line(points=(x + dp(2), cy - outer_r * .4, x + dp(2), cy + outer_r * .4), width=dp(.85))
            if self.text:
                Color(*theme.DISPLAY_GLASS)
                RoundedRectangle(pos=(x + dp(5), y + dp(3)), size=(w - dp(10), dp(19)), radius=[dp(3)])

            # Recessed metal bezel.
            Color(.025, .03, .034, 1)
            seat = outer_r + dp(2)
            Ellipse(pos=(cx - seat, cy - seat - dp(1)), size=(2 * seat, 2 * seat))
            Color(*_METAL_DARK)
            Ellipse(pos=(cx - outer_r, cy - outer_r), size=(outer_r * 2, outer_r * 2))
            Color(*_METAL)
            Line(circle=(cx, cy, outer_r), width=dp(1.45))
            Color(*theme.METAL_LIGHT[:3], .72)
            Line(circle=(cx, cy, outer_r, -53, 53), width=dp(.85), cap='none')
            Color(*theme.BORDER_DIM)
            Line(circle=(cx, cy, outer_r * 0.90), width=dp(1))

            # Dark button face and active inner ring.
            Color(1, 1, 1, 1)
            Ellipse(pos=(cx - face_r, cy - face_r), size=(face_r * 2, face_r * 2),
                    texture=fx.gradient_texture(face_highlight, theme.DISPLAY_GLASS)
                    if appearance.enhanced else fx.gradient_texture(theme.DISPLAY_GLASS, theme.DISPLAY_GLASS))
            Color(*icon[:3], .73)
            Line(circle=(cx, cy, face_r), width=dp(1.25))

        with self.canvas.after:
            for index in range(24):
                major = index % 3 == 0
                angle = math.radians(index * 15 - 90)
                inner = outer_r * (.80 if major else .84)
                end = outer_r * .91
                alpha, width = (.82, 1.05) if major else (.31, .6)
                Color(*icon[:3], alpha)
                Line(points=(
                    cx + math.cos(angle) * inner, cy + math.sin(angle) * inner,
                    cx + math.cos(angle) * end, cy + math.sin(angle) * end,
                ), width=dp(width))

            self._draw_symbol(cx, cy, face_r, hub_r, icon)

    def _draw_symbol(self, cx, cy, face_r, hub_r, icon):
        Color(*icon)
        if self._symbol == 'next':
            # Two solid chevrons read as forward/next at small sizes.
            for offset in (-.58, .02):
                left = cx + face_r * offset
                edge = left + face_r * .30
                tip = left + face_r * .61
                mid = left + face_r * .31
                height = face_r * .38
                Quad(points=(left, cy + height, edge, cy + height, tip, cy, mid, cy))
                Quad(points=(mid, cy, tip, cy, edge, cy - height, left, cy - height))
        elif self._symbol == 'create':
            edge = face_r * .57
            leg = edge * .54
            for direction in (-1, 1):
                x, y = cx + direction * edge, cy + direction * edge
                Line(points=(x - direction * leg, y, x, y, x, y - direction * leg), width=dp(1.7), cap='none')
            arm = face_r * .34
            stem = max(dp(1), face_r * .17)
            Rectangle(pos=(cx - arm, cy - stem / 2), size=(2 * arm, stem))
            Rectangle(pos=(cx - stem / 2, cy - arm), size=(stem, 2 * arm))
        else:
            for index in range(3):
                angle = math.radians(index * 120 - 90)
                spread = math.radians(28)
                inner = hub_r * 1.32
                outer = face_r * 0.72
                Triangle(points=(
                    cx + math.cos(angle - spread) * inner,
                    cy + math.sin(angle - spread) * inner,
                    cx + math.cos(angle) * outer,
                    cy + math.sin(angle) * outer,
                    cx + math.cos(angle + spread) * inner,
                    cy + math.sin(angle + spread) * inner,
                ))

            Color(*theme.DISPLAY_GLASS)
            Ellipse(pos=(cx - hub_r, cy - hub_r), size=(hub_r * 2, hub_r * 2))
            Color(*icon)
            Line(circle=(cx, cy, hub_r), width=dp(1.6))
            Ellipse(pos=(cx - hub_r * 0.22, cy - hub_r * 0.22),
                    size=(hub_r * 0.44, hub_r * 0.44))
