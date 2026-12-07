from kivy.uix.floatlayout import FloatLayout
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.gridlayout import GridLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.utils import escape_markup
from kivy.graphics import Color, Rectangle, Line
import theme
from utils import fx
import database as db
from models.plan_model import replace_today_plan
from models.template_model import ROTATION_ORDER
from models.template_plan import PHASE_LABELS, TRAINING_LIMITS, prepare_template_items, template_plan
from panels.archive import ArchivePanel
from panels.strength import STRENGTH_PRESETS
from panels.cardio import CARDIO_PRESETS
from panels.preset_grid import EXERCISE_ICONS, EXERCISE_COLORS, _rgba_hex
from config.constants import TEMPLATE_ICONS, TEMPLATE_COLORS, get_default_rest_seconds

_PHASE_LABEL = {'warmup': '热身', 'stretch': '拉伸'}


def choose_training_duration(on_select):
    controls = BoxLayout(spacing=dp(6), padding=dp(8))
    popup = Popup(title='选择训练时长', content=controls, size_hint=(.9, None), height=dp(120))

    def select(minutes):
        popup.dismiss()
        on_select(minutes)

    for minutes, count in TRAINING_LIMITS.items():
        button = Button(text=f'{minutes} 分钟\n最多 {count} 个训练动作', font_size=dp(12),
                        background_normal='', background_color=theme.PANEL_RAISED)
        button.bind(on_release=lambda _, duration=minutes: select(duration))
        controls.add_widget(button)
    popup.open()

class _WheelLabel(Label):
    def __init__(self, plan_popup, idx, key, min_val, max_val, signed=False, step=1, **kwargs):
        super().__init__(**kwargs)
        self.pp = plan_popup
        self.idx = idx
        self.key = key
        self.min_val = min_val
        self.max_val = max_val
        self.signed = signed
        self.step = step
        self._last_y = None

    def _format(self, val):
        if not self.signed:
            return str(int(val))
        if val > 0:
            return f"+{int(val)}"
        return str(int(val))

    def _color_for(self, val):
        if not self.signed:
            return theme.TEXT_PRIMARY
        if val > 0:
            return (0.92, 0.26, 0.26, 1)
        if val < 0:
            return theme.VFD_CYAN
        return theme.TEXT_MUTED

    def on_touch_down(self, touch):
        if self.collide_point(*touch.pos):
            touch.grab(self)
            self._last_y = touch.y
            self.color = theme.VFD_ORANGE
            return True
        return False

    def on_touch_move(self, touch):
        if touch.grab_current is self:
            dy = touch.y - self._last_y
            if abs(dy) > dp(4):
                delta = 1 if dy > 0 else -1
                item = self.pp._selected[self.idx]
                cur = int(float(item.get(self.key, 0)))
                new_val = max(self.min_val, min(self.max_val, cur + delta * self.step))
                self.pp._update_item(self.idx, self.key, new_val)
                self.text = self._format(new_val)
                self._last_y = touch.y
            return True
        return False

    def on_touch_up(self, touch):
        if touch.grab_current is self:
            touch.ungrab(self)
            item = self.pp._selected[self.idx]
            cur = int(float(item.get(self.key, 0)))
            self.color = self._color_for(cur)
            return True
        return False

class PlanPopup(FloatLayout):
    def __init__(self, on_confirm, *, edit_templates=False, deployed_template_id=None, on_ai=None,
                 training_minutes=None, **kwargs):
        super().__init__(size_hint=(1, 1), **kwargs)
        self._on_confirm = on_confirm
        self._edit_templates = edit_templates
        self._on_ai = on_ai
        self._training_minutes = training_minutes
        self._selected = []
        self._current_tmpl_id = None
        self._deployed_template_id = deployed_template_id
        self._preview_labels = {}
        self._build_ui()
        if self._edit_templates and deployed_template_id in self._templates:
            self._select_template(deployed_template_id)
        else:
            self._refresh_selected()

    def on_touch_down(self, touch):
        super().on_touch_down(touch)
        return True

    def on_touch_move(self, touch):
        super().on_touch_move(touch)
        return True

    def on_touch_up(self, touch):
        super().on_touch_up(touch)
        return True

    def _build_ui(self):
        self.clear_widgets()
        with self.canvas.before:
            Color(*theme.OVERLAY)
            self._bg = Rectangle(pos=self.pos, size=self.size)
        self.bind(pos=lambda _, p: setattr(self._bg, "pos", p),
                  size=lambda _, s: setattr(self._bg, "size", s))

        card = BoxLayout(orientation="vertical", padding=dp(12), spacing=dp(6),
                         size_hint=(0.92, 0.95), pos_hint={"center_x": 0.5, "center_y": 0.5})
        with card.canvas.before:
            Color(*theme.CHASSIS)
            self._card_rect = Rectangle(pos=card.pos, size=card.size)
            Color(*theme.METAL_LIGHT)
            self._card_line = Line(rectangle=(*card.pos, *card.size), width=dp(1))
        card.bind(pos=lambda _, p: setattr(self._card_rect, "pos", p),
                  size=lambda _, s: setattr(self._card_rect, "size", s))
        card.bind(
            pos=lambda _, p: setattr(self._card_line, "rectangle",
                                     (p[0], p[1], card.width, card.height)),
            size=lambda _, s: setattr(self._card_line, "rectangle",
                                      (card.x, card.y, s[0], s[1])),
        )
        self.add_widget(card)
        fx.surface(card, 'panel', theme.VFD_ORANGE, cut=14)

        hdr = BoxLayout(size_hint_y=None, height=dp(36))
        hdr.add_widget(Label(text='[b]PROGRAM BANK[/b]  修改训练模板' if self._edit_templates
                               else f'[b]PROGRAM LOAD[/b]  部署今日任务 · {self._training_minutes} 分钟',
                              markup=True, color=theme.VFD_ORANGE, font_size=dp(14),
                             halign="left", valign="middle"))
        close_btn = Button(text="[font=Symbols]✕[/font]", size_hint_x=None, width=dp(36),
                           background_normal="", background_color=(0,0,0,0),
                           color=theme.TEXT_MUTED, font_size=dp(18), markup=True)
        close_btn.bind(on_press=lambda _: self._dismiss())
        hdr.add_widget(close_btn)
        card.add_widget(hdr)

        if self._edit_templates:
            name_row = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(6))
            self._template_name = TextInput(hint_text='输入模板名称', multiline=False)
            name_row.add_widget(self._template_name)
            new_btn = Button(text='新增模板', size_hint_x=None, width=dp(76), font_size=dp(12),
                             background_normal='', background_color=theme.PANEL_RAISED)
            new_btn.bind(on_release=lambda _: self._select_template(None))
            name_row.add_widget(new_btn)
            self._delete_btn = Button(text='删除', size_hint_x=None, width=dp(54), font_size=dp(12),
                                      background_normal='', background_color=theme.PANEL_RAISED,
                                      color=theme.LED_RED, disabled=True)
            self._delete_btn.bind(on_release=self._confirm_delete_template)
            name_row.add_widget(self._delete_btn)
            card.add_widget(name_row)
        else:
            card.add_widget(Label(text="PROGRAM BANK / 选择训练模板", color=theme.METAL_LIGHT,
                                  font_size=dp(11), size_hint_y=None, height=dp(18)))

        self.reload_templates()
        if self._edit_templates:
            tools = BoxLayout(size_hint_y=None, height=dp(34), spacing=dp(6))
            for caption, action in [('选模板', self._open_template_library), ('加动作', self._open_exercise_library),
                                    ('AI 帮选', self._ask_ai)]:
                button = Button(text=caption, background_normal='', background_color=theme.PANEL_RAISED)
                button.bind(on_release=action)
                tools.add_widget(button)
            card.add_widget(tools)
        else:
            self._build_manual_picker(card, self._templates.values(),
                                      {name: index for index, name in enumerate(ROTATION_ORDER, start=1)})
            self._build_exercise_grid(card)

        card.add_widget(Label(text="SEQUENCE MONITOR / 已选动作", color=theme.VFD_ORANGE,
                              font_size=dp(13), size_hint_y=None, height=dp(20), bold=True))
        self._selected_box = BoxLayout(orientation="vertical", spacing=dp(4), size_hint_y=None)
        self._selected_box.bind(minimum_height=self._selected_box.setter("height"))
        self._selected_scroll = ScrollView(size_hint_y=.55, do_scroll_x=False)
        self._selected_scroll.add_widget(self._selected_box)
        card.add_widget(self._selected_scroll)

        self._feedback = Label(text='', color=theme.VFD_ORANGE, size_hint_y=None, height=0, font_size=dp(12))
        card.add_widget(self._feedback)
        confirm_btn = Button(text='保存模板' if self._edit_templates else 'EXECUTE / 确认部署',
                             size_hint_y=None, height=dp(46), background_normal='',
                             background_color=theme.VFD_ORANGE, color=(0, 0, 0, 1), font_size=dp(15))
        confirm_btn.bind(on_release=lambda _: self._confirm())
        card.add_widget(confirm_btn)

    def reload_templates(self):
        templates = db.get_templates()
        slots = {name: index for index, name in enumerate(ROTATION_ORDER)}
        templates.sort(key=lambda template: (slots.get(template['name'], len(slots)),
                                             template['id'] != self._deployed_template_id))
        self._templates = {template['id']: template for template in templates}

    def _build_manual_picker(self, card, templates, slots):
        custom_grid = GridLayout(cols=3, size_hint_y=None, spacing=dp(6))
        custom_grid.bind(minimum_height=custom_grid.setter('height'))
        base_grid = GridLayout(cols=3, size_hint_y=None, spacing=dp(6))
        base_grid.bind(minimum_height=base_grid.setter('height'))
        for tmpl in templates:
            name = tmpl["name"]
            tid = tmpl["id"]
            icon = TEMPLATE_ICONS.get(name, "")
            clr = TEMPLATE_COLORS.get(name, theme.VFD_ORANGE)
            if icon:
                hex_clr = _rgba_hex(clr)
                display = f"[color={hex_clr}][font=Symbols]{icon}[/font][/color] {name}"
            else:
                display = name
            btn = Button(text=display, markup=bool(icon), pos_hint={'x': 0, 'y': 0},
                          background_normal="", background_color=theme.PANEL_RAISED,
                         color=theme.TEXT_PRIMARY, font_size=dp(13))
            btn.bind(on_release=lambda _, template_id=tid: self._select_template(template_id))
            tile = FloatLayout(size_hint_y=None, height=dp(40))
            tile.add_widget(btn)
            if name in slots:
                tile.add_widget(Label(text=str(slots[name]), color=theme.VFD_BLUE,
                                      font_size=dp(10), bold=True, size_hint=(None, None),
                                      size=(dp(16), dp(16)), pos_hint={'right': 1, 'top': 1}))
            grid = base_grid if name in slots else custom_grid
            grid.add_widget(tile)
        card.add_widget(base_grid)
        if custom_grid.children:
            card.add_widget(Label(text='自建模板', color=theme.METAL_LIGHT, font_size=dp(11),
                                  size_hint_y=None, height=dp(16)))
            template_scroll = ScrollView(size_hint_y=None, height=dp(40),
                                         do_scroll_x=False)
            template_scroll.add_widget(custom_grid)
            card.add_widget(template_scroll)


    def _build_exercise_grid(self, card):
        scroll = ScrollView(size_hint_y=.45, do_scroll_x=False, do_scroll_y=True)
        ex_box = BoxLayout(orientation="vertical", size_hint_y=None, spacing=dp(4))
        ex_box.bind(minimum_height=ex_box.setter("height"))

        ex_box.add_widget(Label(text="STRENGTH INPUT / 力量训练", color=theme.VFD_ORANGE,
                                font_size=dp(12), size_hint_y=None, height=dp(18)))
        presets = list(STRENGTH_PRESETS)
        for name in db.get_custom_exercises("strength"):
            if name not in presets: presets.append(name)
        # 扩充后的全部动作可从分页资料馆添加；部署快捷网格只列原有精选动作。
        for ex in db.search_catalog(item_type='strength', limit=500, curated_only=True):
            name = ex["name_zh"]
            if name not in presets:
                presets.append(name)
        self._strength_grid = GridLayout(cols=3, size_hint_y=None, spacing=dp(3))
        self._strength_grid.bind(minimum_height=self._strength_grid.setter("height"))
        for name in presets:
            self._strength_grid.add_widget(self._make_exercise_btn(name, "strength"))
        ex_box.add_widget(self._strength_grid)

        ex_box.add_widget(Label(text="CARDIO INPUT / 有氧·热身·拉伸", color=theme.VFD_CYAN,
                                font_size=dp(12), size_hint_y=None, height=dp(18)))
        presets = list(CARDIO_PRESETS)
        for name in db.get_custom_exercises("cardio"):
            if name not in presets: presets.append(name)
        for ex in db.search_catalog(limit=500, item_types=['cardio', 'warmup', 'stretch'], curated_only=True):
            name = ex["name_zh"]
            if name not in presets:
                presets.append(name)
        self._cardio_grid = GridLayout(cols=3, size_hint_y=None, spacing=dp(3))
        self._cardio_grid.bind(minimum_height=self._cardio_grid.setter("height"))
        for name in presets:
            self._cardio_grid.add_widget(self._make_exercise_btn(name, "cardio"))
        ex_box.add_widget(self._cardio_grid)

        scroll.add_widget(ex_box)
        card.add_widget(scroll)

    def _make_exercise_btn(self, name, ex_type):
        icon = EXERCISE_ICONS.get(name, "•")
        clr = EXERCISE_COLORS.get(name, theme.TEXT_MUTED)
        hex_clr = _rgba_hex(clr)
        display = "[color=" + hex_clr + "][font=Symbols]" + icon + "[/font][/color] " + name
        btn = Button(text=display, markup=True, size_hint=(1, None), height=dp(40),
                      background_normal="", background_color=theme.PANEL,
                     color=theme.TEXT_PRIMARY, font_size=dp(11))
        btn.bind(on_press=lambda _, n=name, t=ex_type: self._add_to_selected(t, n))
        return btn

    def _open_template_library(self, _button):
        content = BoxLayout(orientation='vertical', spacing=dp(6), padding=dp(6))
        search = TextInput(hint_text='搜模板名或动作名', multiline=False, size_hint_y=None, height=dp(36))
        content.add_widget(search)
        scroll = ScrollView(do_scroll_x=False)
        grid = GridLayout(cols=2, size_hint_y=None, spacing=dp(6))
        grid.bind(minimum_height=grid.setter('height'))
        scroll.add_widget(grid)
        content.add_widget(scroll)
        popup = Popup(title='模板资料馆', content=content, size_hint=(.94, .86))

        def select(button):
            self._select_template(button.template_id)
            popup.dismiss()

        def refresh(_, text):
            query = text.strip().casefold()
            grid.clear_widgets()
            scroll.scroll_y = 1
            for tid, template in self._templates.items():
                name = template['name']
                actions = [item['name'] for item in template['items']]
                if not any(query in value.casefold() for value in [name, *actions]):
                    continue
                kind = f'顺序 {ROTATION_ORDER.index(name) + 1}/6' if name in ROTATION_ORDER else '自建模板'
                if tid == self._current_tmpl_id:
                    kind += ' · 当前选中'
                preview = escape_markup('、'.join(actions[:2]))
                button = Button(text=f'[b]{escape_markup(name)}[/b]\n{kind} · {len(actions)} 项\n{preview}',
                                markup=True, size_hint_y=None, height=dp(78), font_size=dp(11),
                                valign='middle', halign='left', padding=(dp(6), 0),
                                background_normal='', background_color=theme.PANEL_RAISED)
                button.bind(size=button.setter('text_size'))
                button.template_id = tid
                button.bind(on_release=select)
                grid.add_widget(button)
            if not grid.children:
                grid.add_widget(Label(text='没有匹配的模板', color=theme.TEXT_MUTED,
                                      size_hint_y=None, height=dp(40)))

        search.bind(text=refresh)
        refresh(search, '')
        popup.open()

    def _open_exercise_library(self, _button, phase='training', replace_index=None):
        def select(exercise):
            ex_type = 'strength' if exercise['item_type'] == 'strength' else 'cardio'
            self._add_to_selected(ex_type, exercise['name_zh'], exercise_id=exercise['id'],
                                  phase=phase, replace_index=replace_index)
            popup.dismiss()

        item_types = ['strength', 'cardio'] if phase == 'training' else [phase]
        archive = ArchivePanel(None, item_types=item_types,
                               filters=[('', '全部')] if phase != 'training' else None,
                               title='点击卡片添加动作', on_select=select)
        content = BoxLayout(orientation='vertical')
        content.add_widget(archive)
        custom = [(kind, name) for kind in ('strength', 'cardio') for name in db.get_custom_exercises(kind)]
        if custom and phase == 'training' and replace_index is None:
            button = Button(text='自建动作', size_hint_y=None, height=dp(34), background_normal='',
                            background_color=theme.PANEL_RAISED)
            button.bind(on_release=lambda _: self._open_custom_exercises(popup, custom))
            content.add_widget(button)
        popup = Popup(title='动作资料馆', content=content, size_hint=(.96, .93))
        archive._refresh()
        popup.open()

    def _open_custom_exercises(self, archive_popup, exercises):
        scroll = ScrollView(do_scroll_x=False)
        grid = GridLayout(cols=2, size_hint_y=None, spacing=dp(6))
        grid.bind(minimum_height=grid.setter('height'))
        scroll.add_widget(grid)
        popup = Popup(title='自建动作', content=scroll, size_hint=(.88, .7))

        def select(kind, name):
            self._add_to_selected(kind, name)
            popup.dismiss()
            archive_popup.dismiss()

        for kind, name in exercises:
            button = Button(text=name, size_hint_y=None, height=dp(40), background_normal='',
                            background_color=theme.PANEL_RAISED)
            button.bind(on_release=lambda _, t=kind, n=name: select(t, n))
            grid.add_widget(button)
        popup.open()

    def _ask_ai(self, _button):
        if self._on_ai is None:
            return
        self._on_ai(self)

    def _add_to_selected(self, ex_type, name, exercise_id=None, phase='training', replace_index=None):
        item = {'type': ex_type, 'name': name, 'phase': phase}
        if exercise_id is not None:
            item['exercise_id'] = exercise_id
        if ex_type == "strength":
            item.update({"sets": 3, "reps": 10, "weight": 0,
                         "rest_seconds": get_default_rest_seconds(name)})
        else:
            item.update({'distance': 0, 'duration': {'warmup': 5, 'stretch': 3, 'training': 30}[phase]})
        if replace_index is None:
            self._selected.append(item)
        else:
            self._selected[replace_index] = item
        self._refresh_selected()

    def _select_template(self, template_id):
        template = self._templates.get(template_id)
        self._current_tmpl_id = template_id
        if self._edit_templates:
            name = template['name'] if template else ''
            # 固定循环按名称识别预设；允许改动作，不允许改掉循环名称。
            self._template_name.text = name
            self._template_name.readonly = name in ROTATION_ORDER
            self._delete_btn.disabled = template is None or name in ROTATION_ORDER
            self._selected = template_plan(template) if template and any(
                item.get('phase') in (None, 'training') for item in template['items']) else []
            self._feedback.height = 0
        else:
            try:
                self._selected = template_plan(template, self._training_minutes)
            except ValueError as error:
                self._selected = []
                self._show_feedback(str(error))
        self._refresh_selected()

    def _confirm_delete_template(self, _button):
        template_id = self._current_tmpl_id
        template = self._templates.get(template_id)
        if template is None or template['name'] in ROTATION_ORDER:
            return
        body = BoxLayout(orientation='vertical', spacing=dp(8), padding=dp(8))
        message = Label(text=f'删除「{template["name"]}」？\n今日任务和训练记录会保留。',
                        halign='center', valign='middle')
        message.bind(size=message.setter('text_size'))
        body.add_widget(message)
        controls = BoxLayout(size_hint_y=None, height=dp(36), spacing=dp(6))
        popup = Popup(title='删除自建模板', content=body, size_hint=(.88, None), height=dp(155))
        cancel = Button(text='取消', background_normal='', background_color=theme.PANEL_RAISED)
        cancel.bind(on_release=lambda _: popup.dismiss())
        controls.add_widget(cancel)
        confirm = Button(text='确认删除', background_normal='', background_color=theme.LED_RED)

        def delete(_):
            db.delete_template(template_id)
            popup.dismiss()
            self._dismiss()

        confirm.bind(on_release=delete)
        controls.add_widget(confirm)
        body.add_widget(controls)
        popup.open()

    def _refresh_selected(self):
        self._selected_box.clear_widgets()
        for phase, label in PHASE_LABELS.items():
            group = BoxLayout(orientation='vertical', size_hint_y=None, padding=dp(4), spacing=dp(3))
            group.bind(minimum_height=group.setter('height'))
            fx.surface(group, 'glass', theme.VFD_CYAN if phase != 'training' else theme.VFD_ORANGE)
            header = BoxLayout(size_hint_y=None, height=dp(26))
            header.add_widget(Label(text=label, font_size=dp(12), color=theme.TEXT_PRIMARY))
            if self._edit_templates:
                add = Button(text='添加', size_hint_x=None, width=dp(54), font_size=dp(11),
                             background_normal='', background_color=theme.PANEL_RAISED)
                add.bind(on_release=lambda button, kind=phase: self._open_exercise_library(button, kind))
                header.add_widget(add)
            group.add_widget(header)
            for idx, item in enumerate(self._selected):
                if (item.get('phase') or 'training') == phase:
                    group.add_widget(self._make_selected_row(idx, item))
            self._selected_box.add_widget(group)

    def _make_selected_row(self, idx, item):
        row = BoxLayout(orientation="vertical", size_hint_y=None, height=dp(70),
                        spacing=dp(2), padding=[dp(6), dp(2)])
        with row.canvas.before:
            Color(*theme.DISPLAY_GLASS)
            row_bg = Rectangle(pos=row.pos, size=row.size)

        def redraw(*_):
            row_bg.pos = row.pos
            row_bg.size = row.size
        row.bind(pos=redraw, size=redraw)

        line1 = BoxLayout(size_hint_y=None, height=dp(28), spacing=dp(4))
        phase = item.get("phase")
        if phase in _PHASE_LABEL:
            tag = Label(text=_PHASE_LABEL[phase], color=theme.VFD_BLUE,
                        size_hint_x=None, width=dp(34),
                        font_size=dp(10), bold=True, halign="left", valign="middle")
            line1.add_widget(tag)
        name_label = Label(text=item["name"], color=theme.TEXT_PRIMARY,
                           size_hint_x=0.30 if phase not in _PHASE_LABEL else 0.22,
                           font_size=dp(12), bold=True,
                           halign="left", valign="middle")
        name_label.bind(size=name_label.setter("text_size"))
        line1.add_widget(name_label)
        if item.get("type") == "strength":
            line1.add_widget(self._make_stepper(idx, "sets", item.get("sets", 3), 1, 20))
            line1.add_widget(Label(text="组", color=theme.TEXT_MUTED,
                                   size_hint_x=0.04, font_size=dp(12)))
            line1.add_widget(self._make_stepper(idx, "reps", item.get("reps", 10), 1, 50))
            line1.add_widget(Label(text="次", color=theme.TEXT_MUTED,
                                   size_hint_x=0.04, font_size=dp(12)))
            line1.add_widget(self._make_stepper(idx, "weight", item.get("weight", 0), 0, 300))
            line1.add_widget(Label(text="kg", color=theme.TEXT_MUTED,
                                   size_hint_x=0.04, font_size=dp(12)))
        else:
            if item.get("phase") in _PHASE_LABEL:
                # 热身/拉伸只调时长
                line1.add_widget(Label(text="", size_hint_x=0.06))
                line1.add_widget(self._make_stepper(idx, "duration", item.get("duration", 3), 1, 30))
                line1.add_widget(Label(text="min", color=theme.TEXT_MUTED,
                                       size_hint_x=0.04, font_size=dp(12)))
            else:
                line1.add_widget(self._make_stepper(idx, "distance", item.get("distance", 0), 0, 100))
                line1.add_widget(Label(text="km", color=theme.TEXT_MUTED,
                                       size_hint_x=0.04, font_size=dp(12)))
                line1.add_widget(self._make_stepper(idx, "duration", item.get("duration", 30), 1, 300))
                line1.add_widget(Label(text="min", color=theme.TEXT_MUTED,
                                       size_hint_x=0.04, font_size=dp(12)))
        del_btn = Button(text="×", size_hint_x=0.08,
                         background_normal="", background_color=(0, 0, 0, 0),
                         color=theme.LED_RED, font_size=dp(14), bold=True)
        del_btn.bind(on_press=lambda _, i=idx: self._remove_item(i))
        line1.add_widget(del_btn)
        if self._edit_templates and phase in _PHASE_LABEL:
            replace = Button(text='换', size_hint_x=None, width=dp(28), font_size=dp(11),
                             background_normal='', background_color=theme.PANEL_RAISED)
            replace.bind(on_release=lambda button: self._open_exercise_library(button, phase, idx))
            line1.add_widget(replace)
        row.add_widget(line1)

        if item.get("type") == "strength":
            line2 = BoxLayout(size_hint_y=None, height=dp(24), spacing=dp(4))
            line2.add_widget(Label(text="递增减", color=theme.TEXT_MUTED,
                                   size_hint_x=0.16, font_size=dp(11),
                                   halign="right", valign="middle"))
            line2.add_widget(self._make_stepper(idx, "weight_step", item.get("weight_step", 0), -50, 50, signed=True))
            line2.add_widget(Label(text="kg/组", color=theme.TEXT_MUTED,
                                   size_hint_x=0.08, font_size=dp(11)))
            line2.add_widget(self._make_stepper(idx, "rep_step", item.get("rep_step", 0), -20, 20, signed=True))
            line2.add_widget(Label(text="次/组", color=theme.TEXT_MUTED,
                                   size_hint_x=0.08, font_size=dp(11)))
            line2.add_widget(Label(text="休", color=theme.TEXT_MUTED,
                                   size_hint_x=0.05, font_size=dp(11)))
            line2.add_widget(self._make_stepper(
                idx, "rest_seconds",
                item.get("rest_seconds", get_default_rest_seconds(item.get("name"))),
                30, 300, step=15))
            line2.add_widget(Label(text="秒", color=theme.TEXT_MUTED,
                                   size_hint_x=0.05, font_size=dp(11)))
            self._preview_labels[idx] = None
            preview = Label(text="", color=theme.VFD_CYAN, font_size=dp(10),
                            size_hint_x=0.24, halign="left", valign="middle")
            preview.bind(size=preview.setter("text_size"))
            self._preview_labels[idx] = preview
            line2.add_widget(preview)
            row.add_widget(line2)
            self._update_preview(idx, item)
        return row

    def _make_stepper(self, idx, key, initial, min_val, max_val, signed=False, step=1):
        box = BoxLayout(orientation="vertical", size_hint_x=None, width=dp(34), spacing=dp(0))
        up = Label(text="▲", color=theme.TEXT_MUTED, font_size=dp(10),
                   halign="center", valign="middle", size_hint_y=0.15)
        box.add_widget(up)
        init_val = int(initial)
        if signed:
            init_text = (f"+{init_val}" if init_val > 0 else str(init_val))
            init_color = ((0.92, 0.26, 0.26, 1) if init_val > 0
                          else theme.VFD_CYAN if init_val < 0
                          else theme.TEXT_MUTED)
        else:
            init_text = str(init_val)
            init_color = theme.TEXT_PRIMARY
        wheel = _WheelLabel(plan_popup=self, idx=idx, key=key, min_val=min_val, max_val=max_val,
                            signed=signed, step=step, text=init_text, color=init_color,
                            font_size=dp(14), bold=True, halign="center", valign="middle",
                            size_hint_y=0.7)
        wheel.bind(size=wheel.setter("text_size"))
        box.add_widget(wheel)
        down = Label(text="▼", color=theme.TEXT_MUTED, font_size=dp(10),
                     halign="center", valign="middle", size_hint_y=0.15)
        box.add_widget(down)
        return box

    def _update_item(self, idx, key, value):
        if idx < len(self._selected):
            self._selected[idx][key] = value
            self._update_preview(idx, self._selected[idx])

    def _update_preview(self, idx, item):
        if idx not in self._preview_labels:
            return
        lbl = self._preview_labels[idx]
        if lbl is None:
            return
        sets = int(item.get("sets", 0) or 0)
        reps = int(item.get("reps", 0) or 0)
        w = float(item.get("weight", 0) or 0)
        ws = float(item.get("weight_step", 0) or 0)
        rs = int(item.get("rep_step", 0) or 0)
        if sets <= 0:
            lbl.text = ""
            return
        per_group = []
        for s in range(sets):
            gw = max(0, w + ws * s)
            gr = max(0, reps + rs * s)
            per_group.append(f"{gw:g}/{int(gr)}")
        lbl.text = "  ".join(per_group)

    def _remove_item(self, idx):
        if idx < len(self._selected):
            self._selected.pop(idx)
            self._refresh_selected()

    def _confirm(self):
        if not any(item.get('phase') in (None, 'training') for item in self._selected):
            return self._show_feedback('请至少选择一个正式训练动作')
        if self._edit_templates:
            name = self._template_name.text.strip()
            template_id = self._current_tmpl_id
            if template_id is not None and not any(row['id'] == template_id for row in db.get_templates()):
                return self._show_feedback('该模板已删除，请选择其他模板或新增模板')
            if not name:
                return self._show_feedback('请输入模板名称')
            if any(row['name'] == name and row['id'] != template_id for row in db.get_templates()):
                return self._show_feedback('已有同名模板，请换一个名称')
            items = prepare_template_items(name, self._selected)
            if template_id is None:
                db.add_template(name, items)
            else:
                db.update_template(template_id, name, items)
            self._dismiss()
            self._on_confirm(template_id)
            return
        template = self._templates.get(self._current_tmpl_id)
        replace_today_plan(prepare_template_items(template['name'] if template else '', self._selected,
                                                  self._training_minutes), template_id=self._current_tmpl_id)
        self._on_confirm(self._current_tmpl_id)
        self._dismiss()

    def _show_feedback(self, message):
        self._feedback.text = message
        self._feedback.height = dp(18)

    def _dismiss(self):
        if self.parent:
            self.parent.remove_widget(self)
