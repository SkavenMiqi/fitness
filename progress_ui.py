"""Goal and execution-step controls inside the Fitness assistant."""
from sqlite3 import Error as DatabaseError

from kivy.metrics import dp
from kivy.graphics import Color, Rectangle
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.widget import Widget

from config import theme
from models import progress_model
from utils import fx


class LedMeter(Widget):
    """TalkApp's segmented progress display."""

    def __init__(self, done, total):
        super().__init__(size_hint_y=None, height=dp(6))
        self.done, self.total = done, total
        self.bind(pos=self._draw, size=self._draw)
        self._draw()

    def _draw(self, *_):
        self.canvas.clear()
        if self.total <= 0:
            return
        count = min(self.total, 20)
        lit = round(count * self.done / self.total)
        gap = dp(2)
        width = max(1, (self.width - gap * (count - 1)) / count)
        with self.canvas:
            for index in range(count):
                Color(*(theme.LED_GREEN if index < lit else theme.METAL_DARK))
                Rectangle(pos=(self.x + index * (width + gap), self.y), size=(width, self.height))


def _button(text, action, **kwargs):
    control = Button(text=text, background_normal='', background_color=theme.PANEL_RAISED,
                     color=theme.VFD_CYAN, font_size=dp(13), **kwargs)
    control.bind(on_release=lambda _: action())
    return control


class ProgressPopup(Popup):
    def __init__(self, on_change, on_prompt):
        super().__init__(title='健身进度', size_hint=(.92, .86))
        self.on_change = on_change
        self.on_prompt = on_prompt
        body = BoxLayout(orientation='vertical', padding=dp(8), spacing=dp(6))
        self.listing = BoxLayout(orientation='vertical', size_hint_y=None, spacing=dp(5))
        self.listing.bind(minimum_height=self.listing.setter('height'))
        scroll = ScrollView(do_scroll_x=False)
        scroll.add_widget(self.listing)
        body.add_widget(scroll)
        actions = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(6))
        actions.add_widget(_button('编辑目标', lambda: self._edit(goal=True)))
        actions.add_widget(_button('添加步骤', self._edit))
        actions.add_widget(_button('关闭', self.dismiss))
        body.add_widget(actions)
        self.status = Label(size_hint_y=None, height=0, color=theme.DANGER, font_size=dp(12))
        body.add_widget(self.status)
        self.content = body
        fx.surface(body, 'panel', theme.VFD_CYAN, cut=5)
        self.refresh()

    def refresh(self):
        progress = progress_model.get_progress()
        self.listing.clear_widgets()
        goal = Label(text='目标：' + (progress['goal'] or '尚未设置'), size_hint_y=None,
                     halign='left', color=theme.TEXT_PRIMARY, font_size=dp(14))
        goal.bind(width=lambda widget, width: setattr(widget, 'text_size', (width, None)),
                  texture_size=lambda widget, size: setattr(widget, 'height', size[1] + dp(12)))
        self.listing.add_widget(goal)
        steps = progress['steps']
        done = sum(step['done'] for step in steps)
        self.listing.add_widget(Label(text=f'执行步骤 · {done}/{len(steps)}',
                                     size_hint_y=None, height=dp(32), color=theme.VFD_ORANGE))
        if steps:
            self.listing.add_widget(LedMeter(done, len(steps)))
        else:
            self.listing.add_widget(Label(text='可手动添加，或请健身助手帮你拆解目标。',
                                         size_hint_y=None, height=dp(42), color=theme.TEXT_MUTED, font_size=dp(12)))
        for index, step in enumerate(steps, 1):
            row = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(5))
            toggle = _button('完成' if step['done'] else '待办',
                             lambda item=step: self._apply(lambda: progress_model.set_step(item['id'], done=not item['done'])),
                             size_hint_x=None, width=dp(54))
            toggle.color = theme.LED_GREEN if step['done'] else theme.TEXT_MUTED
            row.add_widget(toggle)
            suffix = ' · 当前' if step['active'] else ''
            caption = _button(f'{index}. {step["title"]}{suffix}', lambda item=step: self._details(item))
            caption.shorten = True
            caption.bind(size=caption.setter('text_size'))
            row.add_widget(caption)
            self.listing.add_widget(row)

    def _apply(self, action, *, error=None):
        try:
            action()
        except (ValueError, DatabaseError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else '进度保存失败，请重试'
            if error:
                error.title = message
            else:
                self.status.text = message
                self.status.height = dp(24)
            return False
        self.status.height = 0
        self.status.text = ''
        self.refresh()
        self.on_change()
        return True

    def _edit(self, *, goal=False):
        body = BoxLayout(orientation='vertical', padding=dp(8), spacing=dp(6))
        text = TextInput(text=progress_model.get_progress()['goal'] if goal else '',
                         hint_text='目标（每行一项）' if goal else '步骤名称', multiline=goal)
        body.add_widget(text)
        detail = TextInput(hint_text='步骤说明（可选）')
        if not goal:
            body.add_widget(detail)
        editor = Popup(title='编辑目标' if goal else '添加步骤', content=body, size_hint=(.9, .55))

        def save():
            if goal:
                action = lambda: progress_model.set_goal(text.text)
            else:
                action = lambda: progress_model.add_steps([{'title': text.text, 'detail': detail.text}])
            if self._apply(action, error=editor):
                editor.dismiss()

        body.add_widget(_button('保存', save, size_hint_y=None, height=dp(42)))
        body.add_widget(_button('取消', editor.dismiss, size_hint_y=None, height=dp(42)))
        editor.open()

    def _details(self, step):
        body = BoxLayout(orientation='vertical', padding=dp(8), spacing=dp(6))
        body.add_widget(TextInput(text=step['title'] + '\n\n' + (step['detail'] or '暂无说明'), readonly=True))
        detail = Popup(title='步骤详情', content=body, size_hint=(.9, .62))

        def proceed():
            if self._apply(lambda: progress_model.set_step(step['id'], active=True), error=detail):
                detail.dismiss()
                self.dismiss()
                self.on_prompt(f'接下来进行这一步：{step["title"]}。{step["detail"]} 请告诉我现在该怎么做。')

        def confirm_delete():
            confirm_body = BoxLayout(orientation='vertical', padding=dp(8), spacing=dp(6))
            confirm = Popup(title='确定删除这个步骤？', content=confirm_body, size_hint=(.8, None), height=dp(165))

            def remove():
                if self._apply(lambda: progress_model.delete_step(step['id']), error=confirm):
                    confirm.dismiss()
                    detail.dismiss()

            confirm_body.add_widget(_button('确认删除', remove))
            confirm_body.add_widget(_button('取消', confirm.dismiss))
            confirm.open()

        if not step['done']:
            body.add_widget(_button('设为当前并填入提醒', proceed, size_hint_y=None, height=dp(42)))
        body.add_widget(_button('删除步骤…', confirm_delete, size_hint_y=None, height=dp(42)))
        body.add_widget(_button('关闭', detail.dismiss, size_hint_y=None, height=dp(42)))
        detail.open()
