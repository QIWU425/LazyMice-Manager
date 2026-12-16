"""Building assignments for work instructions, independent of rack coordinates."""
import json
import re
from pathlib import Path

SPF = 'housing'
EMERGENCY = 'observation'
BUILDINGS = {SPF: '饲养区处理', EMERGENCY: '观察区处理'}
EMERGENCY_ROOM = '观察区'


def _norm_code(code):
    return re.sub(r'^VI[-_.\s]*(?=\d)', '', str(code or '').strip(), flags=re.I).upper()


try:
    _site = json.loads(Path(__file__).parents[1].joinpath('work-buildings.local').read_text(encoding='utf-8'))
except FileNotFoundError:
    _site = {}

EMERGENCY_CAGES = frozenset(_norm_code(code) for code in _site.get('emergency_cages', ()) if _norm_code(code))
EMERGENCY_CONTACTS = tuple(_site.get('emergency_contacts', ()))


def cage_building(cage):
    if cage.room == EMERGENCY_ROOM or _norm_code(cage.cage_code) in EMERGENCY_CAGES:
        return EMERGENCY
    return SPF


def duty_note(building_id, people=()):
    if building_id == EMERGENCY:
        names = '、'.join(EMERGENCY_CONTACTS)
        return ('**负责人**：' + names + '，自行协调进房人员' if names else '**进房安排**：负责人自行协调')
    return '**值班**：' + ('、'.join(p['name'] for p in people) or '未排班')
