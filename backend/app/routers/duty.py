"""Duty roster and the read-only combined daily list for every active account.

Everyone signed in can read the roster. Only admins edit it. The combined list for a
day (all managers' plans merged) is available without a duty assignment.
"""
import datetime as dt
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import Field
from sqlalchemy.orm import Session

from backend.app.auth import require_admin, require_auth
from backend.app.auth_database import get_auth_db
from backend.app.database import get_db
from backend.app.models.models import Cage, User
from backend.app.models.qiwulab import DutyDay, WorkPlan
from backend.app.routers.qiwulab import StrictModel, today
from backend.app.routers.workplans import (SECTIONS, WEEKDAYS, clean, plan_view, breeding_markdown, work_display_groups,
    marked_action, check_and_feed_markdown, pending_instruction)
from backend.app.services import duty as duty_service
from backend.app.services.work_buildings import BUILDINGS, SPF, cage_building, duty_note

router = APIRouter(prefix='/api/qiwulab/duty', tags=['Duty'])


def day_view(row):
    d = dt.date.fromisoformat(row.on_date)
    return {'on_date': row.on_date, 'weekday': '周' + WEEKDAYS[d.weekday()], 'people': row.people or [],
            'note': row.note or '', 'updated_by': row.updated_by}


def can_see_day(db, user, on_date):
    return bool(user.is_active)


@router.get('')
def roster(start: Optional[dt.date] = None, end: Optional[dt.date] = None, db: Session = Depends(get_db), user=Depends(require_auth)):
    q = db.query(DutyDay)
    if start: q = q.filter(DutyDay.on_date >= start.isoformat())
    if end: q = q.filter(DutyDay.on_date <= end.isoformat())
    days = [day_view(r) for r in q.order_by(DutyDay.on_date)]
    mine = [d['on_date'] for d in days if any(p.get('username') == user.username for p in d['people'])]
    counts = {}
    cage_buildings = {c.id: cage_building(c) for c in db.query(Cage)}
    for p in db.query(WorkPlan).filter(WorkPlan.status_data['deleted_at'].as_string().is_(None)):
        if any(item_building(item, cage_buildings) == SPF for item in p.items):
            counts[p.scheduled_on] = counts.get(p.scheduled_on, 0) + 1
    for d in days:
        d['plan_count'] = counts.get(d['on_date'], 0)
        d['can_view'] = can_see_day(db, user, d['on_date'])
    return {'days': days, 'mine': mine, 'today': today().isoformat()}


class DayInput(StrictModel):
    usernames: list[str] = Field(default_factory=list, max_length=10)
    extra_names: list[str] = Field(default_factory=list, max_length=10)
    note: str = Field('', max_length=500)


@router.put('/{on_date}')
def save_day(on_date: dt.date, data: DayInput, db: Session = Depends(get_db), auth_db: Session = Depends(get_auth_db), user=Depends(require_admin)):
    users = {u.username: u for u in auth_db.query(User).filter(User.username.in_(data.usernames), User.is_active == True)}
    if len(users) != len(set(data.usernames)): raise HTTPException(422, '有账号不存在或已停用')
    people = [{'username': u, 'name': users[u].display_name or u} for u in dict.fromkeys(data.usernames)]
    people += [{'username': None, 'name': n.strip()} for n in data.extra_names if n.strip()]
    if not people: raise HTTPException(422, '请至少选择一位值班人员；取消值班请删除该日期')
    row = db.get(DutyDay, on_date.isoformat()) or DutyDay(on_date=on_date.isoformat())
    row.people, row.note, row.updated_by = people, data.note.strip(), user.username
    row.updated_at = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    db.add(row); db.commit()
    return day_view(row)


@router.delete('/{on_date}')
def delete_day(on_date: dt.date, db: Session = Depends(get_db), user=Depends(require_admin)):
    row = db.get(DutyDay, on_date.isoformat())
    if not row: raise HTTPException(404, '该日期没有值班安排')
    db.delete(row); db.commit()
    return {'message': '已删除'}


@router.post('/import')
async def import_roster(file: UploadFile = File(...), db: Session = Depends(get_db), auth_db: Session = Depends(get_auth_db), user=Depends(require_admin)):
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024: raise HTTPException(413, '文件过大')
    try: rows = duty_service.parse_docx(data)
    except ValueError as e: raise HTTPException(422, str(e))
    result = duty_service.import_rows(db, rows, auth_db.query(User).filter(User.is_active == True).all(), user.username)
    db.commit()
    return result


def item_building(item, cage_buildings):
    saved = item.get('building_id')
    if saved and (item.get('result') or {}).get('state') == 'done':
        return saved
    return cage_buildings.get(item['cage_id'], saved or SPF)


def render_day(on_date, people, views, building_id):
    """One instruction for a building, merged from every manager's plan."""
    d = dt.date.fromisoformat(on_date)
    active=[v for v in views if not v.get('execution_closed')]
    if views and not active:
        return f'# {BUILDINGS[building_id]} · {on_date}\n\n本楼清单已全部关闭，无待执行指令。\n'
    views=active
    items = work_display_groups([{**i,'owner_name':v['owner_name'],'strain':i.get('strain') or '、'.join(v['strains'])}
                                 for v in views for i in v['items'] if pending_instruction(i)])
    counts = {k: sum(i['section'] == k for i in items) for k, _ in SECTIONS}
    warnings = list(dict.fromkeys(w for v in views for w in v['warnings']))
    out = [f'# {BUILDINGS[building_id]} · {on_date}（周{WEEKDAYS[d.weekday()]}）', '',
           f'> {duty_note(building_id, people)}  ',
           f'> **汇总 {len(views)} 份清单**：' + '；'.join(f'{v["owner_name"]}（{"、".join(v["strains"])}）' for v in views) + '  ',
           '> 仅列待执行项目，已登记、已关闭或需重新核对的项目已省略。  ',
           f'> 共 {len(items)} 项：' + ' · '.join(f'{t} {counts[k]}' for k, t in SECTIONS), '']
    if warnings: out += [f'> **⚠ 处理前请核对（{len(warnings)}）**', *[f'> - {clean(w)}' for w in warnings], '']
    out += ['---', '']
    for index, (kind, title) in enumerate(SECTIONS, 1):
        chosen = [i for i in items if i['section'] == kind]
        out += [f'## {index}. {title}' + (f'（{len(chosen)} 项）' if chosen else ''), '']
        if not chosen and not (kind == 'feedback' and any(v.get('breeding') for v in views)): out.append('本次无。')
        for n, i in enumerate(chosen, 1):
            out += [f'{n}. **{i["location"]}**（{i["strain"]} · {"、".join(i["owner_names"])}）  ', f'   {marked_action(i)}',
                    *[f'   - {x}' for x in i['notes']]]
        if kind=='feedback':out+=['',*breeding_markdown([b for v in views for b in v.get('breeding',[])])]
        out.append('')
    feeds = list({f['cage_id']:f for v in views for f in v['feeding'] if f['included']}.values())
    out += check_and_feed_markdown(feeds,'检查各负责品系的小鼠数量、状态、饮水和饲料')
    return '\n'.join(out).rstrip() + '\n'


def summary_plan(view):
    return {k:view[k] for k in ('id','owner','owner_name','strains','progress','items','warnings')}


@router.get('/{on_date}/plan')
def day_plan(on_date: dt.date, db: Session = Depends(get_db), auth_db: Session = Depends(get_auth_db), user=Depends(require_auth)):
    key = on_date.isoformat()
    row = db.get(DutyDay, key)
    people = row.people if row else []
    names = {u.username: u.display_name or u.username for u in auth_db.query(User)}
    plans = db.query(WorkPlan).filter(WorkPlan.scheduled_on == key, WorkPlan.status_data['deleted_at'].as_string().is_(None)).order_by(WorkPlan.id).all()
    views = []
    for p in plans:
        v = plan_view(p, db)
        v['owner_name'] = names.get(p.owner, p.owner)
        views.append(v)
    buildings = []
    for building_id, label in BUILDINGS.items():
        groups = []
        for view in views:
            group = next(g for g in view['buildings'] if g['id'] == building_id)
            if group['items'] or group['breeding'] or any(f['included'] for f in group['feeding']):
                strains = {v['strain'] for key in ('items','breeding','feeding') for v in group[key] if v['strain']}
                groups.append({**view, **group, 'id':view['id'], 'strains':[s for s in view['strains'] if s in strains] or view['strains']})
        buildings.append({'id':building_id,'label':label,'assignment':duty_note(building_id, people).replace('**',''),
                          'plans':[summary_plan(g) for g in groups], 'markdown':render_day(key, people, groups, building_id)})
    return {'on_date': key, 'weekday': '周' + WEEKDAYS[on_date.weekday()], 'people': people,
            'plans': [summary_plan(v) for v in views], 'buildings':buildings,
            'markdown': '\n---\n\n'.join(group['markdown'] for group in buildings)}
