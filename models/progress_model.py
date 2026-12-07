"""Persistent goals and execution steps for the Fitness assistant."""
import unicodedata
from contextlib import closing

from models.database import get_db


def init_progress(conn):
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS assistant_goal (
            id INTEGER PRIMARY KEY CHECK (id = 1), text TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS assistant_steps (
            id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, title_key TEXT NOT NULL UNIQUE,
            detail TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0, active INTEGER NOT NULL DEFAULT 0
        );
        CREATE UNIQUE INDEX IF NOT EXISTS assistant_one_active_step ON assistant_steps(active) WHERE active = 1;
    ''')


def _text(value, limit, *, required=False):
    if not isinstance(value, str) or len(value.strip()) > limit or (required and not value.strip()):
        raise ValueError(f'请输入有效文本（最多 {limit} 字）')
    return value.strip()


def get_progress():
    with closing(get_db()) as conn:
        conn.execute('BEGIN')
        goal = conn.execute('SELECT text FROM assistant_goal WHERE id = 1').fetchone()
        steps = [dict(row) for row in conn.execute('SELECT id, title, detail, done, active FROM assistant_steps ORDER BY id')]
    return {'goal': goal['text'] if goal else '', 'steps': steps}


def set_goal(text):
    text = _text(text, 1000)
    with closing(get_db()) as conn, conn:
        conn.execute('INSERT INTO assistant_goal VALUES (1, ?) ON CONFLICT(id) DO UPDATE SET text = excluded.text', (text,))


def add_steps(items):
    if not isinstance(items, list) or not 1 <= len(items) <= 12 or any(not isinstance(item, dict) for item in items):
        raise ValueError('请提供 1–12 个步骤')
    rows = []
    for item in items:
        title = _text(item.get('title'), 60, required=True)
        key = ' '.join(unicodedata.normalize('NFKC', title).split()).casefold()
        rows.append((title, key, _text(item.get('detail', ''), 500)))
    with closing(get_db()) as conn, conn:
        return conn.executemany('INSERT INTO assistant_steps(title, title_key, detail) VALUES (?, ?, ?) '
                                'ON CONFLICT(title_key) DO NOTHING', rows).rowcount


def set_step(step_id, *, done=None, active=None):
    if type(step_id) is not int or (done is None and active is None) or any(
            value is not None and type(value) is not bool for value in (done, active)):
        raise ValueError('请选择步骤和有效的完成或当前状态')
    with closing(get_db()) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('SELECT done, active FROM assistant_steps WHERE id = ?', (step_id,)).fetchone()
        if row is None:
            raise ValueError('步骤不存在')
        done = bool(row['done']) if done is None else done
        if done and active:
            raise ValueError('已完成的步骤不能设为当前')
        active = not done and (bool(row['active']) if active is None else active)
        if active:
            conn.execute('UPDATE assistant_steps SET active = 0 WHERE active = 1')
        conn.execute('UPDATE assistant_steps SET done = ?, active = ? WHERE id = ?', (done, active, step_id))


def delete_step(step_id):
    with closing(get_db()) as conn, conn:
        conn.execute('DELETE FROM assistant_steps WHERE id = ?', (step_id,))
