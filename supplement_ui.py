"""Supplement inventory and actual-intake console inside the AI page."""
import json
from datetime import date, datetime
from kivy.uix.popup import Popup
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.label import Label
from kivy.uix.textinput import TextInput
from kivy.metrics import dp
from utils.instrument import MechanicalButton
from config import theme
from models import supplement_model as model


def label(text, height=34):
    widget = Label(text=text, color=theme.TEXT_PRIMARY, font_size=dp(12),
                   size_hint_y=None, height=dp(height), halign='left', valign='middle')
    widget.bind(size=widget.setter('text_size'))
    return widget


def key(text, callback, color=theme.VFD_CYAN):
    button = MechanicalButton(text=text, kind='system', color=color,
                              size_hint_y=None, height=dp(40), font_size=dp(12))
    button.bind(on_release=lambda *_: callback())
    return button


def scroll_body():
    scroll = ScrollView(do_scroll_x=False)
    body = BoxLayout(orientation='vertical', spacing=dp(7), padding=dp(10), size_hint_y=None)
    body.bind(minimum_height=body.setter('height'))
    scroll.add_widget(body)
    return scroll, body


class SupplementEditor(Popup):
    def __init__(self, data=None, image_path='', on_saved=None, **kwargs):
        super().__init__(title='补剂档案 / 核对配料表', size_hint=(.95, .94), **kwargs)
        self.image_path = image_path
        scroll, body = scroll_body()
        self.content = scroll
        self.fields = {}
        data = data or {}
        body.add_widget(label('成分数量必须对应下方“每份数量”；看不清的成分请留空，不猜测。', 44))
        for name, caption, default, multiline in (
            ('name', '补剂名称', '', False), ('brand', '品牌', '', False),
            ('serving_size', '每份数量，例如 2', 1, False), ('serving_unit', '数量单位，例如 粒 / 勺 / ml', '粒', False),
            ('ingredients', '每份成分 JSON（可空数组 []）', [], True),
            ('label_text', '标签原文 / 每份说明', '', True),
            ('schedule_note', '计划备注（不会自动记为已服用）', '', True), ('notes', '其他备注', '', True)):
            body.add_widget(label(caption))
            value = data.get(name, default)
            if name == 'ingredients':
                value = json.dumps(value, ensure_ascii=False, indent=1)
            field = TextInput(text=str(value), multiline=multiline, size_hint_y=None,
                              height=dp(112 if name == 'ingredients' else 64 if multiline else 40),
                              background_color=theme.DISPLAY_GLASS, foreground_color=theme.TEXT_PRIMARY,
                              cursor_color=theme.VFD_CYAN, font_size=dp(13))
            self.fields[name] = field
            body.add_widget(field)
        body.add_widget(label('成分示例：[{"name":"维生素C","amount":100,"unit":"mg"}]', 46))
        if image_path:
            from kivy.uix.image import Image
            body.add_widget(Image(source=model.label_path(image_path), size_hint_y=None, height=dp(180), allow_stretch=True))
        self.status = label('', 54)
        body.add_widget(self.status)
        def save():
            try:
                values = {name: field.text for name, field in self.fields.items()}
                values['ingredients'] = json.loads(values['ingredients'])
                model.save_supplement(label_image=self.image_path, **values)
                if on_saved:
                    on_saved()
                self.dismiss()
            except Exception as error:
                self.status.text = str(error)
        body.add_widget(key('确认保存档案（不记录摄入）', save))
        body.add_widget(key('取消', self.dismiss, theme.TEXT_MUTED))


class IntakeEditor(Popup):
    def __init__(self, product, on_saved, **kwargs):
        super().__init__(title='记录实际服用 / ' + product['name'], size_hint=(.9, .66), **kwargs)
        body = BoxLayout(orientation='vertical', spacing=dp(8), padding=dp(12))
        self.content = body
        body.add_widget(label('只记录已经吃下的数量，不是包装建议量。', 42))
        body.add_widget(label('实际数量（' + product['serving_unit'] + '）'))
        quantity = TextInput(text='', multiline=False, input_filter='float', size_hint_y=None, height=dp(42))
        body.add_widget(quantity)
        body.add_widget(label('服用时间，可补录：YYYY-MM-DD HH:MM'))
        taken = TextInput(text=datetime.now().isoformat(sep=' ', timespec='minutes'), multiline=False, size_hint_y=None, height=dp(42))
        body.add_widget(taken)
        status = label('', 50)
        body.add_widget(status)
        def save():
            try:
                model.record_intake(product['id'], quantity.text, taken.text)
                on_saved()
                self.dismiss()
            except Exception as error:
                status.text = str(error)
        body.add_widget(key('确认已服用', save))
        body.add_widget(key('取消', self.dismiss, theme.TEXT_MUTED))


class SupplementPanel(Popup):
    def __init__(self, chat, **kwargs):
        super().__init__(title='SUPPLEMENT LOG / 补剂记录', size_hint=(.97, .95), **kwargs)
        self.chat = chat
        scroll, self.body = scroll_body()
        self.content = scroll
        self.day = date.today().isoformat()
        self.refresh()

    def refresh(self):
        body = self.body
        body.clear_widgets()
        row = BoxLayout(size_hint_y=None, height=dp(40), spacing=dp(6))
        for text, callback in [('手动建档', lambda: SupplementEditor(on_saved=self.refresh).open()),
                               ('配料表识图', self.pick_label), ('AI 分析规划', self.analyse)]:
            row.add_widget(key(text, callback))
        body.add_widget(row)
        day = TextInput(text=self.day, multiline=False, size_hint_y=None, height=dp(40), hint_text='YYYY-MM-DD')
        body.add_widget(day)
        def query():
            try:
                date.fromisoformat(day.text)
                self.day = day.text
                self.refresh()
            except ValueError:
                day.text = self.day
        body.add_widget(key('查询日期', query))
        summary = model.daily_summary(self.day)
        body.add_widget(label(self.day + ' / 已服用 ' + str(len(summary['records'])) + ' 次', 36))
        for record in summary['records']:
            text = f"{record['taken_at'][11:16]}  {record['snapshot']['name']}  {record['quantity']:g}{record['unit']}"
            row = BoxLayout(size_hint_y=None, height=dp(42), spacing=dp(5))
            row.add_widget(label(text, 42))
            button = key('撤销', lambda rid=record['id']: self.confirm_delete(rid), theme.LED_RED)
            button.size_hint_x = None
            button.width = dp(60)
            row.add_widget(button)
            body.add_widget(row)
        body.add_widget(label('成分汇总（只含已保存的标签成分）', 38))
        for component in summary['totals']:
            body.add_widget(label(f"{component['name']}：{component['amount']:g} {component['unit']}", 28))
        body.add_widget(label('补剂档案 / 点击记录实际摄入', 38))
        for product in model.list_supplements():
            body.add_widget(key(product['name'] + ' / 记录服用', lambda p=product: IntakeEditor(p, self.refresh).open(), theme.VFD_ORANGE))
            if product['schedule_note']:
                body.add_widget(label('计划：' + product['schedule_note'], 44))
            body.add_widget(key('查看标签 / ' + product['name'], lambda p=product: self.detail(p), theme.VFD_BLUE))
        archived = [product for product in model.list_supplements(True) if product['archived']]
        if archived:
            body.add_widget(label('已归档补剂 / 点击恢复', 36))
            for product in archived:
                body.add_widget(key('恢复 / ' + product['name'], lambda pid=product['id']: (model.archive_supplement(pid, False), self.refresh()), theme.TEXT_MUTED))
        body.add_widget(key('关闭', self.dismiss, theme.TEXT_MUTED))

    def detail(self, product):
        popup = Popup(title=product['name'], size_hint=(.92, .85))
        scroll, body = scroll_body()
        popup.content = scroll
        text = f"每份 {product['serving_size']:g}{product['serving_unit']}\n" + product['label_text']
        text += '\n' + '\n'.join(f"{item['name']} {item['amount']:g}{item['unit']} / 份" for item in product['ingredients'])
        widget = label(text, max(90, len(text.splitlines()) * 23))
        body.add_widget(widget)
        if product['label_image']:
            from kivy.uix.image import Image
            body.add_widget(Image(source=model.label_path(product['label_image']), size_hint_y=None, height=dp(240), allow_stretch=True))
        body.add_widget(key('归档（保留历史摄入）', lambda: (model.archive_supplement(product['id']), popup.dismiss(), self.refresh())))
        body.add_widget(key('关闭', popup.dismiss))
        popup.open()

    def confirm_delete(self, identifier):
        popup = Popup(title='撤销摄入记录', size_hint=(.85, .3))
        body = BoxLayout(orientation='vertical', padding=dp(10), spacing=dp(8))
        body.add_widget(label('确认删除这次实际摄入记录？'))
        body.add_widget(key('确认撤销', lambda: (model.delete_intake(identifier), popup.dismiss(), self.refresh()), theme.LED_RED))
        body.add_widget(key('取消', popup.dismiss))
        popup.content = body
        popup.open()

    def pick_label(self):
        self.dismiss()
        self.chat._pick_supplement_label()

    def analyse(self):
        self.dismiss()
        self.chat._fill_prompt('请查询我的补剂档案和今日实际摄入，检查重复成分、缺失标签与记录，给出服用时间规划建议。计划不要记为已服用，不要把建议当作处方。')
