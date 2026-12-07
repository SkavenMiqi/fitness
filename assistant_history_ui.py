"""Browse saved Fitness assistant replies without changing the current chat."""
from sqlite3 import Error as DatabaseError

from kivy.metrics import dp
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

from config import theme
from models import assistant_history
from utils import fx


class AssistantHistoryPopup(Popup):
    PAGE_SIZE = 30

    def __init__(self):
        super().__init__(title='健身助手 · 历史浏览', size_hint=(.92, .86))
        self._before = None
        body = BoxLayout(orientation='vertical', spacing=dp(6), padding=dp(8))
        self._rows = BoxLayout(orientation='vertical', size_hint_y=None, spacing=dp(4))
        self._rows.bind(minimum_height=self._rows.setter('height'))
        scroll = ScrollView(do_scroll_x=False)
        scroll.add_widget(self._rows)
        body.add_widget(scroll)
        controls = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        self._more = Button(text='更早记录', background_normal='', background_color=theme.PANEL_RAISED)
        self._more.bind(on_release=self._load)
        controls.add_widget(self._more)
        close = Button(text='关闭', background_normal='', background_color=theme.PANEL_RAISED)
        close.bind(on_release=lambda _: self.dismiss())
        controls.add_widget(close)
        body.add_widget(controls)
        self.content = body
        fx.surface(body, 'panel', theme.VFD_BLUE, cut=5)
        self._load()

    def _load(self, *_):
        try:
            rows = assistant_history.browse(before=self._before, limit=self.PAGE_SIZE + 1)
        except DatabaseError:
            self.title = '历史读取失败 · 可重试'
            return
        self.title = '健身助手 · 历史浏览'
        self._more.disabled = len(rows) <= self.PAGE_SIZE
        if not rows and self._before is None:
            self._rows.add_widget(Label(text='还没有历史记录', color=theme.TEXT_MUTED,
                                        size_hint_y=None, height=dp(44)))
        for entry in rows[:self.PAGE_SIZE]:
            snippet = ' '.join(entry['prompt'].split())[:60]
            row = Button(text=f'{entry["sent_at"].replace("T", " ")}\n{snippet}',
                         halign='left', valign='middle', shorten=True, padding=[dp(10), 0],
                         font_size=dp(13), size_hint_y=None, height=dp(54),
                         background_normal='', background_color=theme.PANEL_RAISED, color=theme.TEXT_PRIMARY)
            row.bind(size=row.setter('text_size'), on_release=lambda _, item=entry: self._details(item))
            self._rows.add_widget(row)
            self._before = entry['id']

    @staticmethod
    def _details(entry):
        text = f'你\n{entry["prompt"]}\n\n健身助手\n{entry["reply"]}'
        details = TextInput(text=text, readonly=True, background_normal='', background_color=theme.DISPLAY_GLASS,
                            foreground_color=theme.TEXT_PRIMARY, font_size=dp(14), padding=[dp(10), dp(8)])
        Popup(title=entry['sent_at'].replace('T', ' '), content=details, size_hint=(.90, .8)).open()
