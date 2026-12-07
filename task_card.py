from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.graphics import Color, Rectangle, Line
from kivy.utils import escape_markup
from config import theme
from utils import fx
from utils.appearance import state as appearance
import database as db


class TaskCard(BoxLayout):
    def __init__(self, **kwargs):
        super().__init__(orientation="vertical",
                         size_hint_y=None, height=dp(110),
                         padding=[dp(theme.CARD_PADDING), dp(12)],
                         spacing=dp(6), **kwargs)
        with self.canvas.before:
            Color(*theme.PANEL)
            self._bg = Rectangle(pos=self.pos, size=self.size)
            Color(*theme.BORDER)
            self._border = Line(rectangle=(*self.pos, *self.size), width=dp(1))
            Color(*theme.METAL_LIGHT)
            self._top_edge = Rectangle(pos=self.pos, size=(self.width, dp(1)))
        self.bind(pos=self._redraw, size=self._redraw)
        fx.surface(self, 'panel', theme.VFD_CYAN)

        header = BoxLayout(size_hint_y=None, height=dp(30), spacing=dp(6))
        self._title = Label(text="[color=ff5500][size=10sp]MISSION STATUS[/size][/color]\n[b]今日任务[/b]", markup=True,
                            color=theme.TEXT_PRIMARY, font_size=dp(theme.FONT_H3),
                            halign="left", valign="middle", size_hint_x=1)
        self._title.bind(size=self._title.setter("text_size"))
        header.add_widget(self._title)
        self._count = Label(text="0/0", color=theme.GOLD, font_size=dp(theme.FONT_H3),
                            bold=True, halign="right", valign="middle",
                            size_hint_x=None, width=dp(56))
        self._count.bind(size=self._count.setter("text_size"))
        header.add_widget(self._count)
        self.add_widget(header)

        self._track = BoxLayout(size_hint_y=None, height=dp(8), padding=0)
        self._progress_ratio = 0.0
        with self._track.canvas.before:
            Color(*theme.DISPLAY_GLASS)
            self._track_bg = Rectangle(pos=self._track.pos, size=self._track.size)
        self._track.bind(pos=self._redraw_track, size=self._redraw_track)
        self.add_widget(self._track)

        self._task_scroll = ScrollView(size_hint_y=None, height=dp(36), do_scroll_x=False,
                                       scroll_type=['content', 'bars'], bar_width=dp(3),
                                       bar_color=theme.VFD_CYAN, bar_inactive_color=theme.VFD_CYAN_DIM)
        self._task_rows = BoxLayout(orientation='vertical', size_hint_y=None, padding=(0, 0, dp(6), 0))
        self._task_rows.bind(minimum_height=self._task_rows.setter('height'))
        self._task_scroll.add_widget(self._task_rows)
        self.add_widget(self._task_scroll)
        self._task_snapshot = None
        self._focus_index = 0
        self._focus_tasks = Clock.create_trigger(self._scroll_to_current)
        self.refresh()
        appearance.bind(enhanced=self._redraw_track)

    def _redraw(self, *_):
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._border.rectangle = (*self.pos, *self.size)
        self._top_edge.pos = (self.x + dp(1), self.top - dp(2))
        self._top_edge.size = (max(0, self.width - dp(2)), dp(1))

    def _redraw_track(self, *_):
        self._track_bg.pos = self._track.pos
        self._track_bg.size = self._track.size
        self._track.canvas.after.clear()
        segments = 24
        gap = dp(2)
        segment_w = (self._track.width - gap * (segments - 1)) / segments
        height = self._track.height - dp(2)
        if segment_w <= 0 or height <= 0:
            return
        y = self._track.y + dp(1)
        lit = round(self._progress_ratio * segments)
        with self._track.canvas.after:
            for index in range(segments):
                x = self._track.x + index * (segment_w + gap)
                Color(*(theme.VFD_CYAN if index < lit else theme.VFD_CYAN_DIM))
                Rectangle(pos=(x, y), size=(segment_w, height))
                if index < lit and appearance.enhanced:
                    Color(.75, 1, .96, .42)
                    Rectangle(pos=(x, y + height - dp(1)), size=(segment_w, dp(1)))

    def refresh(self):
        plan = db.get_today_plan()
        self._refresh_task_rows(plan)
        if not plan:
            self._progress_ratio = 0.0
            self._title.text = "[color=ff5500][size=10sp]MISSION STATUS[/size][/color]\n[b]今日任务[/b]"
            self._count.text = "—"
            self._count.color = theme.TEXT_MUTED
            self._redraw_track()
            return
        total = len(plan)
        done = sum(1 for p in plan if p["completed"])
        self._progress_ratio = done / total if total else 0
        self._count.text = f"{done}/{total}"
        self._count.color = theme.GOLD if done < total else theme.ACCENT_CYAN
        self._title.text = "[color=ff5500][size=10sp]MISSION STATUS[/size][/color]\n[b]今日任务[/b]"
        self._redraw_track()

    def _refresh_task_rows(self, plan):
        snapshot = tuple((item['id'], item['exercise_name'], bool(item['completed'])) for item in plan)
        if snapshot == self._task_snapshot:
            return
        self._task_snapshot = snapshot
        self._task_rows.clear_widgets()

        pending = [index for index, (_, _, done) in enumerate(snapshot) if not done]
        current = pending[0] if pending else len(snapshot) - 1
        following = pending[1] if len(pending) > 1 else None
        self._focus_index = current
        # If items in between were completed out of order, show the two live targets together.
        order = list(range(len(snapshot)))
        if following is not None and following != current + 1:
            order.remove(following)
            order.insert(current + 1, following)

        for index in order:
            _, name, done = snapshot[index]
            if done:
                status, color = '完成', '00ffcc'
            elif index == current:
                status, color = '当前', '33ccff'
            elif index == following:
                status, color = '下一个', 'b7c4c6'
            else:
                status, color = '待做', '879395'
            self._add_task_row(f'[color={color}]{index + 1:02d}  {status}  {escape_markup(str(name))}[/color]')
        if not snapshot:
            self._add_task_row('点击核爆按钮生成计划')
        self._focus_tasks()

    def _add_task_row(self, text):
        row = Label(text=text, color=theme.TEXT_MUTED, font_size=dp(theme.FONT_CAPTION),
                    halign='left', valign='middle', markup=True, shorten=True, shorten_from='right',
                    size_hint_y=None, height=dp(18))
        row.bind(size=row.setter('text_size'))
        self._task_rows.add_widget(row)

    def _scroll_to_current(self, _dt):
        overflow = len(self._task_snapshot) * dp(18) - self._task_scroll.height
        offset = max(0, self._focus_index) * dp(18)
        self._task_scroll.scroll_y = 1 - min(1, offset / overflow) if overflow > 0 else 1
