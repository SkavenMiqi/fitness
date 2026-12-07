from kivy.uix.floatlayout import FloatLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import ScreenManager, Screen, SlideTransition
from kivy.animation import Animation
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.graphics import Color, Line, Rectangle
from datetime import date

import theme
import database as db
from topbar import TopBar
from panels import ArchivePanel, BodyPanel, StatsPanel
from panels.archive import _CATEGORY_FILTERS
from nuke_button import NukeButton
from nuke_effects import shake_widget, flash_screen, explode_particles
from battle_report import show_battle_report
from plan_popup import PlanPopup, choose_training_duration
from models.template_plan import template_plan
from models.plan_model import replace_today_plan
from models.template_model import ROTATION_ORDER, next_training_template
from warmup_widget import WarmupWidget
from task_card import TaskCard
from ai_chat import AIChatPanel
from utils.card import CardHolder
from utils.instrument import StatusLamp
from utils import fx
from utils.appearance import state as appearance
from utils.platform import get_app_version
from utils.rotary import PAGE_ICONS, RotaryEncoder


class MainLayout(FloatLayout):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._chassis_surface = fx.chassis(self)

    def init_ui(self):
        from utils.skin import load_skin
        load_skin()
        self.sm = ScreenManager(transition=SlideTransition(duration=0.18))
        screens = [
            ("home", "TRAINING\n今日训练", self._build_home),
            ("archive", "ARCHIVE\n资料馆", self._build_library),
            ("body", "BODY DATA\n身体数据", self._build_body),
            ("stats", "STATISTICS\n统计数据", self._build_stats),
            ("ai", "AI ASSISTANT\n健身助手", self._build_ai),
        ]
        self._screen_order = [name for name, _, _ in screens]
        self._screen_titles = {name: title for name, title, _ in screens}
        for name, _, builder in screens:
            s = Screen(name=name)
            s.add_widget(builder())
            self.sm.add_widget(s)

        self._page_selector = RotaryEncoder(self._preview_page, self._turn_page, value=1,
                                            minimum=1, maximum=len(screens), select_on_tap=True,
                                            icons=tuple(PAGE_ICONS[name] for name in self._screen_order))
        self._topbar = TopBar(self._screen_titles[self.sm.current], self._page_selector)
        layout = BoxLayout(orientation='vertical')
        layout.add_widget(self._topbar)
        layout.add_widget(self.sm)
        self.add_widget(layout)
        self._boot_overlay = BootOverlay()
        self.add_widget(self._boot_overlay)
        Clock.schedule_once(lambda _dt: self._boot_overlay.finish(), 0.82)
        # 切到资料馆时才刷新当前分类，避免训练操作重建大网格。
        self.sm.bind(current=self._on_screen_changed)

    def _on_screen_changed(self, _sm, name):
        self._warmup.set_animation_visible(name == 'home')
        if name != 'ai':
            self._fitness_ai.end_exercise_guidance()
        if name == 'home' and getattr(self, '_template_editor_draft', None) is not None:
            editor = self._template_editor_draft
            editor.reload_templates()
            self.add_widget(editor)
            self._template_editor_draft = None
        self._page_selector.value = self._screen_order.index(name) + 1
        self._page_selector.ticks = 0
        self._page_selector._draw()
        self._topbar.set_title(self._screen_titles[name])
        # 延迟到切页动画后刷新，避免占用动画帧
        pending = getattr(self, '_panel_refresh_event', None)
        if pending is not None:
            pending.cancel()
        self._panel_refresh_event = Clock.schedule_once(
            lambda dt, n=name: self._refresh_panel_for(n) if self.sm.current == n else None, 0.25)

    def _refresh_panel_for(self, name):
        if name == 'archive':
            self._library_panels[self._library_view.current]._refresh()
        elif name == 'stats':
            self._stats_panel.refresh()
        elif name == 'ai':
            self._fitness_ai._refresh_calorie_bar()
            self._fitness_ai._refresh_progress()

    def _preview_page(self, ticks):
        name = self._screen_order[self._page_selector.value - 1 + int(ticks)]
        self._topbar.set_title(self._screen_titles[name])

    def _turn_page(self, ticks):
        if not ticks:
            return
        if self.sm.transition.is_active:
            self.sm.transition.stop()
        self.sm.transition.direction = 'left' if ticks > 0 else 'right'
        self.sm.current = self._screen_order[self._page_selector.value - 1 + int(ticks)]

    def _build_home(self):
        root = BoxLayout(orientation="vertical",
                         padding=[dp(theme.PAGE_MARGIN), dp(theme.PAGE_MARGIN),
                                  dp(theme.PAGE_MARGIN), dp(theme.PAGE_MARGIN)],
                         spacing=dp(theme.CARD_SPACING))

        status = BoxLayout(size_hint_y=None, height=dp(30), spacing=dp(8),
                           padding=[dp(7), 0])
        with status.canvas.before:
            Color(*theme.DISPLAY_GLASS)
            self._home_status_bg = Rectangle(pos=status.pos, size=status.size)
            Color(*theme.VFD_BLUE_DIM)
            self._home_status_line = Line(rectangle=(*status.pos, *status.size), width=dp(0.8))
        status.bind(pos=self._redraw_home_status, size=self._redraw_home_status)
        fx.surface(status, 'glass', theme.VFD_BLUE, cut=4)
        status.add_widget(StatusLamp(color=theme.VFD_BLUE, breathe=True,
                                     pos_hint={"center_y": 0.5}))
        status_text = Label(text="[color=33ccff]ONLINE[/color]   /   今日训练控制台",
                            markup=True, color=theme.TEXT_SECONDARY,
                            font_size=dp(theme.FONT_CAPTION), halign="left", valign="middle")
        status_text.bind(size=status_text.setter("text_size"))
        status.add_widget(status_text)
        root.add_widget(status)

        top_row = BoxLayout(orientation="horizontal", spacing=dp(theme.CARD_SPACING))
        nuke_box = BoxLayout(orientation="vertical", spacing=dp(4))
        nuke_box.add_widget(Label(text='[color=ffae66]DEPLOY[/color] / 核弹部署', markup=True,
                                  color=theme.TEXT_SECONDARY, font_size=dp(11), bold=True,
                                  size_hint_y=None, height=dp(23)))
        for caption, accent, symbol, action in [('顺序部署', theme.VFD_BLUE, 'next', self._deploy_next),
                                                ('手选部署', theme.LED_RED, 'deploy', self._do_nuke),
                                                ('修改模板', theme.VFD_ORANGE, 'create', self._edit_templates)]:
            button = NukeButton(text=caption, color=accent, accent=accent, symbol=symbol)
            button.bind(on_release=action)
            nuke_box.add_widget(button)
            if symbol == 'next':
                self._rotation_badge = Label(color=accent, font_size=dp(11), bold=True,
                                             size_hint=(None, None), size=(dp(26), dp(15)))
                fx.surface(self._rotation_badge, 'glass', accent, cut=3)
                button.add_widget(self._rotation_badge)

                def position_badge(widget, *_):
                    self._rotation_badge.right = widget.right - dp(5)
                    self._rotation_badge.top = widget.top - dp(4)

                button.bind(pos=position_badge, size=position_badge)
                position_badge(button)
                self._refresh_rotation_badge()
        nuke_holder = CardHolder(nuke_box, padding=7, bg=theme.PANEL, accent=theme.VFD_ORANGE)
        nuke_holder.size_hint_x = 0.32
        top_row.add_widget(nuke_holder)

        self._warmup = WarmupWidget(size_hint=(1, 1),
                                    on_complete=self._on_task_completed)
        self._warmup.set_animation_visible(True)
        warmup_holder = CardHolder(self._warmup, padding=9, bg=theme.PANEL, accent=theme.VFD_ORANGE)
        warmup_holder.size_hint_x = 0.68
        top_row.add_widget(warmup_holder)
        root.add_widget(top_row)

        self._task_card = TaskCard()
        root.add_widget(self._task_card)

        def apply_home_theme(*_):
            status.height = dp(30 if appearance.enhanced else 24)
            status.spacing = dp(8 if appearance.enhanced else 6)
            status_text.text = ("[color=33ccff]ONLINE[/color]   /   今日训练控制台"
                                if appearance.enhanced else
                                "[color=33ccff]SYSTEM ONLINE[/color]   今日训练控制台")

        appearance.bind(enhanced=apply_home_theme)
        apply_home_theme()
        return root

    def _redraw_home_status(self, widget, *_):
        self._home_status_bg.pos = widget.pos
        self._home_status_bg.size = widget.size
        self._home_status_line.rectangle = (*widget.pos, *widget.size)

    def _build_library(self):
        from kivy.uix.screenmanager import NoTransition
        self._library_view = ScreenManager(transition=NoTransition())
        self._library_panels = {
            'strength': ArchivePanel(self),
            'cardio': ArchivePanel(self, item_types=['cardio', 'warmup', 'stretch'], filters=_CATEGORY_FILTERS,
                                   title='CARDIO / 有氧 · 热身 · 拉伸'),
        }
        keys = BoxLayout(size_hint_y=None, height=dp(36), padding=[dp(8), 0], spacing=dp(6))
        buttons = {}
        for name, caption in [('strength', '力量动作'), ('cardio', '有氧 · 热身 · 拉伸')]:
            screen = Screen(name=name)
            screen.add_widget(self._library_panels[name])
            self._library_view.add_widget(screen)
            button = Button(text=caption, background_normal='', color=theme.TEXT_PRIMARY, font_size=dp(13))
            button.bind(on_release=lambda _, selected=name: setattr(self._library_view, 'current', selected))
            buttons[name] = button
            keys.add_widget(button)

        def update_tabs(_, selected):
            for name, button in buttons.items():
                button.background_color = theme.VFD_BLUE_DIM if name == selected else theme.PANEL_RAISED
            if self.sm.current == 'archive':
                self._library_panels[selected]._refresh()

        self._library_view.bind(current=update_tabs)
        update_tabs(self._library_view, self._library_view.current)
        root = BoxLayout(orientation='vertical')
        root.add_widget(keys)
        root.add_widget(self._library_view)
        return root
    def _build_body(self): return BodyPanel(self)
    def _build_stats(self):
        self._stats_panel = StatsPanel()
        return self._stats_panel
    def _build_ai(self):
        self._fitness_ai = AIChatPanel()
        return self._fitness_ai

    def _do_nuke(self, btn):
        choose_training_duration(lambda minutes: self.add_widget(
            PlanPopup(on_confirm=lambda tid: self._on_plan_confirmed(btn, tid), training_minutes=minutes)))

    def _deploy_next(self, btn):
        template = next_training_template()
        if template is None:
            self._deployment_notice('没有可部署的推／拉／腿 A、B 模板。')
            return

        def deploy(minutes):
            replace_today_plan(template_plan(template, minutes), rotation_template_id=template['id'])
            self._refresh_rotation_badge()
            self._on_plan_confirmed(btn, template['id'])
            self._deployment_notice(f'已部署：{template["name"]} · {minutes} 分钟')

        def choose_duration():
            choose_training_duration(deploy)

        if not any(not item['completed'] for item in db.get_today_plan()):
            choose_duration()
            return
        body = BoxLayout(orientation='vertical', padding=dp(8), spacing=dp(6))
        message = Label(text=f'今日计划仍有未完成动作。\n是否替换为「{template["name"]}」？')
        message.bind(size=message.setter('text_size'))
        body.add_widget(message)
        controls = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(6))
        popup = Popup(title='顺序部署', content=body, size_hint=(.88, None), height=dp(155))
        for caption, action in [('取消', popup.dismiss), ('选择时长', lambda: (popup.dismiss(), choose_duration()))]:
            key = Button(text=caption, background_normal='', background_color=theme.PANEL_RAISED)
            key.bind(on_release=lambda _, callback=action: callback())
            controls.add_widget(key)
        body.add_widget(controls)
        popup.open()

    def _refresh_rotation_badge(self):
        template = next_training_template()
        self._rotation_badge.text = f'{ROTATION_ORDER.index(template["name"]) + 1}/6' if template else '—'

    def _edit_templates(self, _button):
        plan = db.get_today_plan()
        template_id = next((item['template_id'] for item in plan if item.get('template_id') is not None), None)
        if template_id is None and plan:
            # Older deployments did not store a template ID. Only preselect an exact, unique match.
            exercises = [(item['item_type'], item['exercise_name']) for item in plan]
            matches = [template['id'] for template in db.get_templates()
                       if any(item.get('phase') in (None, 'training') for item in template['items'])
                       and exercises == [(item['type'], item['name']) for item in template_plan(template)
                                         if item.get('phase') != 'warmup']]
            if len(matches) == 1:
                template_id = matches[0]
        self.add_widget(PlanPopup(on_confirm=self._on_template_saved, edit_templates=True,
                                  deployed_template_id=template_id, on_ai=self._open_template_assistant))

    def _open_template_assistant(self, editor):
        self._template_editor_draft = editor
        self.remove_widget(editor)
        self._turn_page(self._screen_order.index('ai') + 1 - self._page_selector.value)
        self._fitness_ai.start_exercise_guidance()

    def _on_template_saved(self, template_id):
        if template_id == getattr(self, '_nuke_template_id', None):
            # The running plan still has the old values; don't write those back over this edit.
            self._nuke_template_id = None
        self._refresh_rotation_badge()
        self._deployment_notice('训练模板已保存。')

    def on_assistant_template_updated(self, name):
        active_id = getattr(self, '_nuke_template_id', None)
        if any(t['id'] == active_id and t['name'] == name for t in db.get_templates()):
            self._nuke_template_id = None
        self._refresh_rotation_badge()

    def _deployment_notice(self, text):
        Popup(title='训练模板', content=Label(text=text), size_hint=(.86, None), height=dp(116)).open()

    def _on_plan_confirmed(self, btn, template_id=None):
        today = date.today().isoformat()
        if not db.is_date_nuked(today):
            db.add_nuke_marker(today)
        self._nuke_template_id = template_id
        db.start_today_training_session()
        self.refresh_heatmap(); self._task_card.refresh()
        if hasattr(self, "_warmup"): self._warmup.show_warmups_for(db.get_today_plan())
        shake_widget(self.sm); flash_screen(self)
        win_x, win_y = btn.to_window(*btn.center)
        local_x, local_y = self.to_widget(win_x, win_y)
        explode_particles(self, local_x, local_y)

    def _on_task_completed(self):
        self.refresh_heatmap()
        if hasattr(self, "_task_card"): self._task_card.refresh()
        plan = db.get_today_plan()
        if plan and all(item["completed"] for item in plan):
            Clock.schedule_once(lambda _dt: show_battle_report(self), 0.35)
        # 全部完成 → 把当前训练量同步回模板
        self._sync_to_template_if_all_done()

    def _sync_to_template_if_all_done(self):
        tid = getattr(self, "_nuke_template_id", None)
        if tid is None:
            return
        plan = db.get_today_plan()
        if not plan or not all(p["completed"] for p in plan):
            return
        tmpls = db.get_templates()
        tmpl = next((t for t in tmpls if t["id"] == tid), None)
        if not tmpl:
            self._nuke_template_id = None
            return
        updated_items = []
        for tp_item in tmpl["items"]:
            plan_item = next(
                (p for p in plan
                 if ((p.get("exercise_id") and p.get("exercise_id") == tp_item.get("exercise_id"))
                     or p["exercise_name"] == tp_item.get("name"))
                 and p["item_type"] == tp_item.get("type")), None)
            if plan_item:
                new_item = dict(tp_item)
                if plan_item["item_type"] == "strength":
                    new_item["sets"] = plan_item.get("target_sets") or tp_item.get("sets", 0)
                    new_item["reps"] = plan_item.get("target_reps") or tp_item.get("reps", 0)
                    new_item["weight"] = plan_item.get("target_weight") or tp_item.get("weight", 0)
                    new_item["weight_step"] = int(plan_item.get("target_weight_step") or tp_item.get("weight_step", 0))
                    new_item["rep_step"] = int(plan_item.get("target_rep_step") or tp_item.get("rep_step", 0))
                    new_item["rest_seconds"] = int(
                        plan_item.get("target_rest_seconds") or tp_item.get("rest_seconds", 120))
                else:
                    new_item["distance"] = plan_item.get("target_distance") or tp_item.get("distance", 0)
                    new_item["duration"] = int(plan_item.get("target_duration") or tp_item.get("duration", 0))
                updated_items.append(new_item)
            else:
                updated_items.append(tp_item)
        db.update_template(tid, tmpl["name"], updated_items)
        self._nuke_template_id = None

    def refresh_heatmap(self):
        if hasattr(self, '_stats_panel'): self._stats_panel.refresh_calendar()
        if hasattr(self, "_task_card"): self._task_card.refresh()


class BootOverlay(FloatLayout):
    """Short cold-start hardware check; it never delays real initialization."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.opacity = 1
        with self.canvas.before:
            Color(*theme.CHASSIS)
            self._background = Rectangle(pos=self.pos, size=self.size)
            Color(*theme.METAL)
            self._frame = Line(rectangle=(0, 0, 0, 0), width=dp(1))
        self.bind(pos=self._draw, size=self._draw)
        terminal = BoxLayout(orientation="vertical", size_hint=(0.78, None), height=dp(172),
                             pos_hint={"center_x": 0.5, "center_y": 0.5},
                             padding=[dp(16), dp(12)], spacing=dp(4))
        with terminal.canvas.before:
            Color(*theme.DISPLAY_GLASS)
            self._terminal_bg = Rectangle(pos=terminal.pos, size=terminal.size)
            Color(*theme.VFD_CYAN_DIM)
            self._terminal_line = Line(rectangle=(*terminal.pos, *terminal.size), width=dp(1))
        terminal.bind(pos=self._draw_terminal, size=self._draw_terminal)
        fx.surface(terminal, 'glass', theme.VFD_BLUE, cut=12)
        lines = (
            "[color=33ccff][b]FITNESS CONTROL TERMINAL[/b][/color]\n"
            "[color=666f70]SYSTEM CHECK / 系统自检[/color]\n\n"
            "DATABASE     [color=00ffcc]OK[/color]\n"
            "TRAINING     [color=ff5500]READY[/color]\n"
            "AI LINK      [color=33ccff]STANDBY[/color]\n\n"
            f"[color=666f70]VERSION {get_app_version()}[/color]"
        )
        label = Label(text=lines, markup=True, color=theme.TEXT_PRIMARY,
                      font_size=dp(theme.FONT_LABEL), halign="left", valign="middle")
        label.bind(size=label.setter("text_size"))
        terminal.add_widget(label)
        self.add_widget(terminal)

    def _draw(self, *_):
        self._background.pos = self.pos
        self._background.size = self.size
        self._frame.rectangle = (self.x + dp(8), self.y + dp(8),
                                 max(0, self.width - dp(16)), max(0, self.height - dp(16)))

    def _draw_terminal(self, widget, *_):
        self._terminal_bg.pos = widget.pos
        self._terminal_bg.size = widget.size
        self._terminal_line.rectangle = (*widget.pos, *widget.size)

    def finish(self):
        animation = Animation(opacity=0, duration=0.16)
        animation.bind(on_complete=lambda *_: self.parent and self.parent.remove_widget(self))
        animation.start(self)

    def on_touch_down(self, touch):
        return False

    def on_touch_move(self, touch):
        return False

    def on_touch_up(self, touch):
        return False
