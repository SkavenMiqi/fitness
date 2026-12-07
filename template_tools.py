"""Fitness assistant access to the same templates and deployment rules as the UI."""

from datetime import date

import database as db
from models.plan_model import replace_today_plan
from models.template_model import ROTATION_ORDER
from models.template_plan import TRAINING_LIMITS, prepare_template_items, template_plan


_ITEM = {
    'type': 'object',
    'properties': {
        'name': {'type': 'string'},
        'type': {'type': 'string', 'enum': ['strength', 'cardio']},
        'phase': {'type': 'string', 'enum': ['warmup', 'training', 'stretch']},
        'sets': {'type': 'integer', 'minimum': 1},
        'reps': {'type': 'integer', 'minimum': 1},
        'weight': {'type': 'number', 'minimum': 0},
        'duration': {'type': 'integer', 'minimum': 1, 'description': '分钟'},
    },
    'required': ['name', 'type'],
}

TOOLS = [{
    'type': 'function',
    'function': {
        'name': 'manage_training_templates',
        'description': ('查看、保存、删除或部署 Fitness 模板。save 使用完整动作列表；已有同名模板会更新。'
                        '练前和练后可用 phase 指定，省略时自动补齐。用户只要求创建时用 save，不部署。'
                        '部署前必须问用户选 40/60/80 分钟；若提示有未完成任务，先确认替换再传 replace_existing=true。'),
        'parameters': {
            'type': 'object',
            'properties': {
                'action': {'type': 'string', 'enum': ['list', 'save', 'delete', 'deploy']},
                'name': {'type': 'string', 'description': '模板原名'},
                'items': {'type': 'array', 'items': _ITEM},
                'minutes': {'type': 'integer', 'enum': list(TRAINING_LIMITS)},
                'replace_existing': {'type': 'boolean'},
            },
            'required': ['action'],
        },
    },
}]


def manage_training_templates(action, name='', items=None, minutes=None, replace_existing=False):
    templates = db.get_templates()
    if action == 'list':
        return {'templates': templates}
    name = name.strip()
    if not name:
        raise ValueError('需要模板名称')
    template = next((row for row in templates if row['name'] == name), None)
    if action == 'save':
        normalized = []
        for item in items or []:
            row = dict(item)
            if row['type'] not in ('strength', 'cardio') or not row['name'].strip():
                raise ValueError('每个动作需有名称和有效类型')
            row['name'] = row['name'].strip()
            if row.get('phase') in ('warmup', 'stretch'):
                row['type'] = 'cardio'
            exercise = db.find_catalog_exercise(None, row['name'])
            if exercise:
                row['exercise_id'] = exercise['id']
                row['name'] = exercise['name_zh']
            if row['type'] == 'strength':
                row.setdefault('sets', 3)
                row.setdefault('reps', 10)
            else:
                row.setdefault('duration', 3 if row.get('phase') in ('warmup', 'stretch') else 10)
                row.setdefault('distance', 0)
            normalized.append(row)
        prepared = prepare_template_items(name, normalized)
        if template is None:
            db.add_template(name, prepared)
        else:
            db.update_template(template['id'], name, prepared)
        return {'saved': name, 'items': prepared}
    if template is None:
        raise ValueError('未找到该模板，请先查看模板列表')
    if action == 'delete':
        if name in ROTATION_ORDER:
            raise ValueError('顺序部署的基础模板不可删除，可以修改动作')
        db.delete_template(template['id'])
        return {'deleted': name}
    if action == 'deploy':
        if minutes not in TRAINING_LIMITS:
            raise ValueError('请先选择 40、60 或 80 分钟')
        if not replace_existing and any(not row['completed'] for row in db.get_today_plan()):
            raise ValueError('今日还有未完成动作，请先确认是否替换')
        plan = template_plan(template, minutes)
        replace_today_plan(plan, template_id=template['id'])
        db.start_today_training_session()
        today = date.today().isoformat()
        if not db.is_date_nuked(today):
            db.add_nuke_marker(today)
        return {'deployed': name, 'template_id': template['id'], 'minutes': minutes,
                'training_count': sum(item.get('phase') in (None, 'training') for item in plan)}
    raise ValueError('未知模板操作')
