"""Shared template preparation for the editor, console and assistant."""

from copy import deepcopy

from models.catalog_model import get_catalog_exercise
from models.template_model import ROTATION_ORDER

TRAINING_LIMITS = {40: 5, 60: 6, 80: 7}
PHASE_LABELS = {'warmup': '练前热身', 'training': '训练内容', 'stretch': '练后拉伸'}

_PHASE_DEFAULTS = {
    'warmup': {
        '推': ('0778', '3011', '3239'),
        '拉': ('0778', '0688', '3239'),
        '腿': ('3561', '1368', '3119'),
        'default': ('0778',),
    },
    'stretch': {
        '推': ('1271', '0643', '0669'),
        '拉': ('1339', '1365', '0794'),
        '腿': ('1511', '0613', '1398'),
        'default': ('1604', '1511'),
    },
}


def _fill_phase(items, name, phase):
    standard = name in ROTATION_ORDER
    key = next((part for part in ('推', '拉', '腿') if part in name), 'default')
    if key == 'default' and '蹲' in name:
        key = '腿'
    defaults = _PHASE_DEFAULTS[phase][key]
    minimum = 3 if standard else (0 if items else len(defaults))
    names = {item['name'] for item in items}
    ids = {item.get('exercise_id') for item in items}
    # The other presets also provide choices if a saved item matches a default by name or ID.
    fallback = (source for group in _PHASE_DEFAULTS[phase].values() for source in group)
    candidates = dict.fromkeys((*defaults, *fallback))
    for source in candidates:
        if len(items) >= minimum:
            break
        exercise_id = f'gymvisual-{source}'
        if exercise_id in ids:
            continue
        exercise = get_catalog_exercise(exercise_id)
        if exercise is None or exercise['name_zh'] in names:
            continue
        names.add(exercise['name_zh'])
        items.append({'type': 'cardio', 'phase': phase, 'name': exercise['name_zh'], 'distance': 0,
                      'duration': 2 if phase == 'warmup' else 3, 'exercise_id': exercise_id})


def prepare_template_items(name, items, minutes=None):
    phases = {phase: [] for phase in PHASE_LABELS}
    for item in deepcopy(items):
        phase = item.get('phase') or 'training'
        if phase not in phases:
            raise ValueError('无效的训练模块')
        phases[phase].append(item)
    if not phases['training']:
        raise ValueError('请至少选择一个正式训练动作')
    for phase in ('warmup', 'stretch'):
        _fill_phase(phases[phase], name, phase)
    if minutes is not None:
        phases['training'] = phases['training'][:TRAINING_LIMITS[minutes]]
    return phases['warmup'] + phases['training'] + phases['stretch']


def template_plan(template, minutes=None):
    return prepare_template_items(template['name'], template['items'], minutes)
