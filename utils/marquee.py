"""TalkApp-style single-line caption that scrolls when it cannot fit."""

from kivy.animation import Animation
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.properties import ColorProperty, NumericProperty, StringProperty
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.label import Label
from kivy.uix.stencilview import StencilView


class MarqueeButton(ButtonBehavior, StencilView):
    text = StringProperty('')
    color = ColorProperty((1, 1, 1, 1))
    font_size = NumericProperty('11sp')
    inset = NumericProperty(0)
    offset = NumericProperty(0)

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.caption = Label(size_hint=(None, None))
        self.add_widget(self.caption)
        self._restart_trigger = Clock.create_trigger(self._restart)
        self.bind(text=self._sync, color=self._sync, font_size=self._sync,
                  width=self._restart_trigger, inset=self._restart_trigger, parent=self._restart_trigger,
                  pos=self._place, height=self._place, offset=self._place)
        self.caption.bind(texture_size=self._restart_trigger)
        self._sync()
        self._restart_trigger()

    def _sync(self, *_):
        self.caption.text = ' '.join(self.text.splitlines())
        self.caption.color = self.color
        self.caption.font_size = self.font_size

    def _place(self, *_):
        self.caption.pos = (self.x + self.inset - self.offset, self.y)
        self.caption.size = (self.caption.texture_size[0], self.height)

    def _restart(self, *_):
        Animation.cancel_all(self, 'offset')
        self.offset = 0
        self._place()
        available = self.width - 2 * self.inset
        distance = self.caption.texture_size[0] - available
        if not self.parent or available <= 0 or distance < 1:
            return
        duration = distance / dp(33)
        motion = (Animation(offset=0, duration=1) + Animation(offset=distance, duration=duration)
                  + Animation(offset=distance, duration=1.1) + Animation(offset=0, duration=duration))
        motion.repeat = True
        motion.start(self)
