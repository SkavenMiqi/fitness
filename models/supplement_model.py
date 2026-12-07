"""Supplement labels and actual intake, independent of meals and planned doses."""
import json
import math
import os
import shutil
import uuid
from datetime import date, datetime

from models.database import get_db
from utils.platform import _data_dir


def init_supplements(conn):
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS supplements (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, brand TEXT NOT NULL DEFAULT '',
            serving_size REAL NOT NULL, serving_unit TEXT NOT NULL,
            ingredients_json TEXT NOT NULL DEFAULT '[]', label_text TEXT NOT NULL DEFAULT '',
            label_image TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
            schedule_note TEXT NOT NULL DEFAULT '', archived INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS supplement_intakes (
            id TEXT PRIMARY KEY, supplement_id TEXT NOT NULL,
            taken_at TEXT NOT NULL, quantity REAL NOT NULL, unit TEXT NOT NULL,
            snapshot_json TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '',
            request_id TEXT UNIQUE, created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_supplement_taken ON supplement_intakes(taken_at);
    ''')


def _number(value, label, allow_zero=False):
    value = float(value)
    if not math.isfinite(value) or value < 0 or (not allow_zero and value == 0):
        raise ValueError(label + '必须为有限正数' if not allow_zero else label + '不能为负数')
    return value


def _text(value, label, maximum=4000):
    if not isinstance(value, str) or len(value) > maximum:
        raise ValueError(label + '格式错误或过长')
    return value.strip()


def validate_product(name, serving_size, serving_unit, ingredients=None, **extra):
    name = _text(name, '名称', 200)
    unit = _text(serving_unit, '计量单位', 30)
    if not name or not unit:
        raise ValueError('名称与计量单位必填')
    size = _number(serving_size, '每份数量')
    if ingredients is None:
        ingredients = []
    if not isinstance(ingredients, list) or len(ingredients) > 150:
        raise ValueError('成分必须为数组，最多150项')
    clean = []
    for item in ingredients:
        component = _text(item.get('name'), '成分名称', 150)
        amount_unit = _text(item.get('unit'), '成分单位', 30)
        if not component or not amount_unit:
            raise ValueError('每项成分需填写名称、数量与单位')
        clean.append({'name': component, 'amount': _number(item.get('amount'), '成分含量', True), 'unit': amount_unit})
    return {'name': name, 'serving_size': size, 'serving_unit': unit, 'ingredients': clean,
            **{key: _text(extra.get(key, ''), key) for key in ('brand', 'label_text', 'notes', 'schedule_note')}}


def preserve_label(path):
    """Never keep a reference to Android's reusable ai_pick.jpg cache file."""
    if not path or not os.path.isfile(path):
        raise ValueError('配料表图片不存在')
    if os.path.getsize(path) > 4 * 1024 * 1024:
        raise ValueError('配料表图片应小于4MB')
    folder = os.path.join(_data_dir(), 'supplement_labels')
    os.makedirs(folder, exist_ok=True)
    extension = os.path.splitext(path)[1].lower()
    if extension not in ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.bmp'):
        raise ValueError('请选择图片文件')
    relative = 'supplement_labels/' + uuid.uuid4().hex + extension
    shutil.copyfile(path, os.path.join(_data_dir(), relative))
    return relative


def label_path(relative):
    if not relative:
        return ''
    base = os.path.realpath(os.path.join(_data_dir(), 'supplement_labels'))
    full = os.path.realpath(os.path.join(_data_dir(), relative))
    if os.path.commonpath([base, full]) != base:
        raise ValueError('无效配料表路径')
    return full


def save_supplement(name, serving_size, serving_unit, ingredients=None, label_image='', **extra):
    data = validate_product(name, serving_size, serving_unit, ingredients, **extra)
    if label_image and not os.path.isfile(label_path(label_image)):
        raise ValueError('已保存的配料表图片不存在')
    identifier = uuid.uuid4().hex
    conn = get_db()
    try:
        with conn:
            conn.execute('INSERT INTO supplements (id,name,brand,serving_size,serving_unit,ingredients_json,label_text,label_image,notes,schedule_note,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                         (identifier, data['name'], data['brand'], data['serving_size'], data['serving_unit'], json.dumps(data['ingredients'], ensure_ascii=False),
                          data['label_text'], label_image, data['notes'], data['schedule_note'], datetime.now().isoformat(timespec='seconds')))
    finally:
        conn.close()
    return identifier


def list_supplements(include_archived=False):
    conn = get_db()
    try:
        rows = conn.execute('SELECT * FROM supplements ' + ('' if include_archived else 'WHERE archived=0 ') + 'ORDER BY created_at,id').fetchall()
        return [dict(row, ingredients=json.loads(row['ingredients_json'])) for row in rows]
    finally:
        conn.close()


def get_supplement(identifier):
    return next((item for item in list_supplements(True) if item['id'] == identifier), None)


def set_schedule(identifier, note):
    note = _text(note, '计划备注')
    conn = get_db()
    try:
        with conn:
            cursor = conn.execute('UPDATE supplements SET schedule_note=? WHERE id=?', (note, identifier))
            if cursor.rowcount != 1:
                raise ValueError('找不到补剂档案')
    finally:
        conn.close()


def archive_supplement(identifier, archived=True):
    conn = get_db()
    try:
        with conn:
            conn.execute('UPDATE supplements SET archived=? WHERE id=?', (int(archived), identifier))
    finally:
        conn.close()


def record_intake(supplement_id, quantity, taken_at=None, notes='', request_id=None):
    product = get_supplement(supplement_id)
    if not product or product['archived']:
        raise ValueError('请先建立或恢复补剂档案')
    amount = _number(quantity, '实际摄入数量')
    taken = datetime.now() if not taken_at else datetime.fromisoformat(taken_at)
    if taken.tzinfo is not None:
        taken = taken.astimezone().replace(tzinfo=None)
    if taken > datetime.now():
        raise ValueError('未来计划不能记为已摄入')
    notes = _text(notes, '备注')
    identifier = uuid.uuid4().hex
    snapshot = {'name': product['name'], 'brand': product['brand'], 'serving_size': product['serving_size'],
                'serving_unit': product['serving_unit'], 'ingredients': product['ingredients']}
    conn = get_db()
    try:
        with conn:
            if request_id:
                existing = conn.execute('SELECT id FROM supplement_intakes WHERE request_id=?', (request_id,)).fetchone()
                if existing:
                    return existing['id']
            conn.execute('INSERT INTO supplement_intakes (id,supplement_id,taken_at,quantity,unit,snapshot_json,notes,request_id,created_at) VALUES (?,?,?,?,?,?,?,?,?)',
                         (identifier, supplement_id, taken.isoformat(timespec='seconds'), amount, product['serving_unit'], json.dumps(snapshot, ensure_ascii=False), notes, request_id, datetime.now().isoformat(timespec='seconds')))
    finally:
        conn.close()
    return identifier


def daily_intakes(day=None):
    day = date.fromisoformat(day or date.today().isoformat()).isoformat()
    conn = get_db()
    try:
        return [dict(row, snapshot=json.loads(row['snapshot_json'])) for row in conn.execute('SELECT * FROM supplement_intakes WHERE substr(taken_at,1,10)=? ORDER BY taken_at,id', (day,))]
    finally:
        conn.close()


def delete_intake(identifier):
    conn = get_db()
    try:
        with conn:
            result = conn.execute('DELETE FROM supplement_intakes WHERE id=?', (identifier,))
            return result.rowcount == 1
    finally:
        conn.close()


def daily_summary(day=None):
    records = daily_intakes(day)
    totals = {}
    products = {}
    for record in records:
        snapshot = record['snapshot']
        product_key = (record['supplement_id'], record['unit'])
        products.setdefault(product_key, {'name': snapshot['name'], 'quantity': 0, 'unit': record['unit']})['quantity'] += record['quantity']
        for component in snapshot['ingredients']:
            unit = component['unit']
            scale = {'g': 1000, 'mg': 1, 'mcg': .001, 'μg': .001, 'µg': .001, 'ug': .001}.get(unit)
            normalized = 'mg' if scale is not None else unit
            key = (component['name'], normalized)
            totals[key] = totals.get(key, 0) + component['amount'] * (scale if scale is not None else 1) * record['quantity'] / snapshot['serving_size']
    return {'date': day or date.today().isoformat(), 'records': records, 'products': list(products.values()),
            'totals': [{'name': name, 'amount': amount, 'unit': unit} for (name, unit), amount in sorted(totals.items())],
            'note': '仅汇总已确认标签与实际摄入；名称不同不自动合并，IU不转换mg；不包含膳食摄入。计划不算已服用。'}
