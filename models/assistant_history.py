"""Local, text-only history for the Fitness assistant."""
from contextlib import closing
from datetime import datetime

from models.database import get_db


def init_history(conn):
    conn.execute('''CREATE TABLE IF NOT EXISTS assistant_history (
        id INTEGER PRIMARY KEY, sent_at TEXT NOT NULL, prompt TEXT NOT NULL, reply TEXT NOT NULL
    )''')


def save_turn(prompt, reply):
    with closing(get_db()) as conn, conn:
        conn.execute('INSERT INTO assistant_history(sent_at, prompt, reply) VALUES (?, ?, ?)',
                     (datetime.now().isoformat(timespec='seconds'), prompt, reply))


def browse(*, before=None, limit=30):
    sql = 'SELECT id, sent_at, prompt, reply FROM assistant_history'
    params = ()
    if before is not None:
        sql += ' WHERE id < ?'
        params = (before,)
    with closing(get_db()) as conn:
        return [dict(row) for row in conn.execute(sql + ' ORDER BY id DESC LIMIT ?', (*params, limit))]
