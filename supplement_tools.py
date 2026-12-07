"""Supplement AI tools expose records; label extraction remains a reviewed draft."""
import json
from models import supplement_model as model

INSTRUCTIONS = '''补剂规则：只把用户明确说已经吃下的数量记录为实际摄入；计划、推荐量、标签每份量不等于已服用。
先查档案取得真实ID和计量单位；数量或单位不清楚先问，不猜测，不自动换算勺和克、滴和毫升。补剂成分只按确认标签汇总，不能把IU随意转成mg。
分析需要区分已摄入、计划、缺失标签和一般建议。不要给出诊断或处方；不确定相互作用要明确。
只有用户明确要求保存计划时调用save_supplement_schedule，不能将计划写成摄入。'''


def tool(name, description, properties, required=()):
    return {'type': 'function', 'function': {'name': name, 'description': description,
            'parameters': {'type': 'object', 'properties': properties, 'required': list(required)}}}


TOOLS = [
    tool('list_supplements', '查询已确认的补剂档案、每份量、成分与计划备注', {}),
    tool('get_supplement_intakes', '查询某天实际补剂摄入及成分汇总；默认今天', {'date': {'type': 'string'}}),
    tool('record_supplement_intake', '用户明确已经服用时记录实际摄入；quantity单位必须与档案一致', {
        'supplement_id': {'type': 'string'}, 'quantity': {'type': 'number'},
        'taken_at': {'type': 'string', 'description': '可选本地ISO时间，补录需明确日期时间'}, 'notes': {'type': 'string'}}, ('supplement_id', 'quantity')),
    tool('save_supplement_schedule', '保存用户明确确认的服用计划备注，不记录摄入', {
        'supplement_id': {'type': 'string'}, 'note': {'type': 'string'}}, ('supplement_id', 'note')),
]


def dispatch(name, args, request_id=None):
    if name == 'list_supplements':
        return json.dumps(model.list_supplements(), ensure_ascii=False)
    if name == 'get_supplement_intakes':
        return json.dumps(model.daily_summary(args.get('date')), ensure_ascii=False)
    if name == 'record_supplement_intake':
        identifier = model.record_intake(args['supplement_id'], args['quantity'], args.get('taken_at'), args.get('notes', ''), request_id)
        return json.dumps({'ok': True, 'record_id': identifier, 'message': '已保存实际摄入'}, ensure_ascii=False)
    if name == 'save_supplement_schedule':
        model.set_schedule(args['supplement_id'], args['note'])
        return '已保存计划备注，未记录为已服用'
    return None
