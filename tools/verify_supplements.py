"""Isolated supplement persistence/aggregation regression check, no user DB writes."""
import os
import sys
import tempfile
import sqlite3
from pathlib import Path
from datetime import date, timedelta

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from models import supplement_model as model

with tempfile.TemporaryDirectory(prefix='supplements-', dir=os.environ.get('TEMP')) as folder:
    path = os.path.join(folder, 'test.db')
    def connect():
        conn = sqlite3.connect(path)
        conn.row_factory = sqlite3.Row
        return conn
    model.get_db = connect
    conn = connect()
    model.init_supplements(conn)
    conn.close()
    identifier = model.save_supplement('维C测试', 2, '粒', [{'name': '维生素C', 'amount': 1, 'unit': 'g'}])
    model.set_schedule(identifier, '早餐后，计划不是摄入')
    assert not model.daily_intakes()
    first = model.record_intake(identifier, 1, request_id='unique-call')
    assert model.record_intake(identifier, 1, request_id='unique-call') == first
    summary = model.daily_summary()
    assert len(summary['records']) == 1
    assert summary['totals'][0]['amount'] == 500
    assert summary['totals'][0]['unit'] == 'mg'
    for amount in (-1, float('nan'), float('inf'), 0):
        try:
            model.record_intake(identifier, amount)
            raise AssertionError('Invalid intake accepted')
        except ValueError:
            pass
    try:
        model.record_intake(identifier, 1, (date.today()+timedelta(days=1)).isoformat())
        raise AssertionError('Future intake accepted')
    except ValueError:
        pass
    model.archive_supplement(identifier)
    assert not model.list_supplements()
    assert len(model.daily_intakes()) == 1
    assert model.delete_intake(first)
    assert not model.daily_intakes()
print('PASS: product, schedule isolation, intake, units, idempotency, validation, archive and undo')
