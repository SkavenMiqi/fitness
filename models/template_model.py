import json
from models.database import get_db

ROTATION_ORDER = ('推A', '拉A', '腿A', '推B', '拉B', '腿B')

def add_template(name, items):
    conn = get_db()
    conn.execute("INSERT INTO workout_templates (name, items) VALUES (?, ?)", (name, json.dumps(items, ensure_ascii=False)))
    conn.commit(); conn.close()

def get_templates():
    conn = get_db()
    rows = conn.execute("SELECT * FROM workout_templates ORDER BY created_at DESC, id DESC").fetchall()
    conn.close()
    result = []
    for r in rows:
        d = dict(r); d["items"] = json.loads(d["items"]); result.append(d)
    return result


def next_training_template():
    conn = get_db()
    try:
        cursor = conn.execute('SELECT last_template_id FROM template_rotation WHERE id = 1').fetchone()
    finally:
        conn.close()
    by_name = {}
    for row in get_templates():
        if row['name'] in ROTATION_ORDER and any(item.get('phase') in (None, 'training') for item in row['items']):
            by_name.setdefault(row['name'], row)
    last_id = cursor['last_template_id'] if cursor else None
    last_name = next((name for name, row in by_name.items() if row['id'] == last_id), None)
    start = ROTATION_ORDER.index(last_name) + 1 if last_name else 0
    order = ROTATION_ORDER[start:] + ROTATION_ORDER[:start]
    return next((by_name[name] for name in order if name in by_name), None)

def delete_template(template_id):
    conn = get_db()
    conn.execute("DELETE FROM workout_templates WHERE id = ?", (template_id,))
    conn.commit(); conn.close()

def update_template(template_id, name, items):
    conn = get_db()
    conn.execute("UPDATE workout_templates SET name = ?, items = ? WHERE id = ?", (name, json.dumps(items, ensure_ascii=False), template_id))
    conn.commit(); conn.close()
