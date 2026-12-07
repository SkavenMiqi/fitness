from datetime import date
from contextlib import closing
from config.constants import get_default_rest_seconds
from models.database import get_db

def clear_today_plan():
    today = date.today().isoformat()
    conn = get_db()
    conn.execute("DELETE FROM daily_plan WHERE plan_date = ?", (today,))
    conn.commit(); conn.close()

def add_plan_item(item_type, exercise_name, target_sets=None, target_reps=None,
                  target_weight=None, target_weight_step=0, target_rep_step=0,
                  target_distance=None, target_duration=None, exercise_id=None,
                  target_rest_seconds=120):
    today = date.today().isoformat()
    conn = get_db()
    conn.execute("INSERT INTO daily_plan (plan_date, item_type, exercise_name, target_sets, target_reps, target_weight, target_weight_step, target_rep_step, target_distance, target_duration, exercise_id, target_rest_seconds) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (today, item_type, exercise_name, target_sets, target_reps, target_weight, target_weight_step, target_rep_step, target_distance, target_duration, exercise_id, target_rest_seconds))
    conn.commit(); conn.close()


def replace_today_plan(items, *, template_id=None, rotation_template_id=None):
    if not items:
        raise ValueError('请至少选择一个动作')
    today = date.today().isoformat()
    if rotation_template_id is not None:
        template_id = rotation_template_id
    rows = []
    for item in items:
        strength = item.get('type') == 'strength'
        rows.append((today, 'strength' if strength else 'cardio', item['name'],
                     item.get('sets') if strength else None, item.get('reps') if strength else None,
                     item.get('weight', 0) if strength else None,
                     item.get('weight_step', 0) if strength else 0, item.get('rep_step', 0) if strength else 0,
                     None if strength else item.get('distance'), None if strength else item.get('duration'),
                     item.get('exercise_id'), item.get('rest_seconds', get_default_rest_seconds(item['name'])) if strength else 120,
                     template_id, item.get('phase') or 'training'))
    with closing(get_db()) as conn, conn:
        conn.execute('DELETE FROM daily_plan WHERE plan_date = ?', (today,))
        conn.executemany('''INSERT INTO daily_plan (plan_date, item_type, exercise_name, target_sets, target_reps,
            target_weight, target_weight_step, target_rep_step, target_distance, target_duration, exercise_id,
            target_rest_seconds, template_id, phase) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', rows)
        if rotation_template_id is not None:
            conn.execute('''INSERT INTO template_rotation VALUES (1, ?)
                ON CONFLICT(id) DO UPDATE SET last_template_id = excluded.last_template_id''', (rotation_template_id,))

def get_today_plan():
    today = date.today().isoformat()
    conn = get_db()
    rows = conn.execute("SELECT * FROM daily_plan WHERE plan_date = ? ORDER BY id ASC", (today,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def complete_plan_item(plan_id):
    conn = get_db()
    row = conn.execute(
        "SELECT exercise_name, exercise_id FROM daily_plan WHERE id = ? AND completed = 0",
        (plan_id,)).fetchone()
    conn.execute("UPDATE daily_plan SET completed = 1 WHERE id = ?", (plan_id,))
    conn.commit(); conn.close()
    if row:
        exercise_id = row["exercise_id"]
        if not exercise_id:
            from models.catalog_model import find_catalog_exercise
            matched = find_catalog_exercise(None, row["exercise_name"])
            exercise_id = matched["id"] if matched else None
        if exercise_id:
            from models.catalog_model import record_exercise_used
            record_exercise_used(exercise_id)
    from models.training_session_model import finish_today_training_session_if_complete
    finish_today_training_session_if_complete()

def delete_plan_item(plan_id):
    conn = get_db()
    conn.execute("DELETE FROM daily_plan WHERE id = ?", (plan_id,))
    conn.commit(); conn.close()

def update_plan_item(plan_id, **fields):
    allowed = {
        "target_sets", "target_reps", "target_weight",
        "target_weight_step", "target_rep_step",
        "target_distance", "target_duration",
        "target_rest_seconds",
    }
    cols = []
    vals = []
    for k, v in fields.items():
        if k in allowed:
            cols.append(f"{k} = ?")
            vals.append(v)
    if not cols:
        return
    conn = get_db()
    vals.append(plan_id)
    conn.execute(f"UPDATE daily_plan SET {', '.join(cols)} WHERE id = ?", vals)
    conn.commit(); conn.close()
