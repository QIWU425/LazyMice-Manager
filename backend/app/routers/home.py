"""Personal home page: the strains I manage, and my work plans with per-item completion."""
import datetime as dt
from collections import Counter
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from backend.app.auth import require_auth
from backend.app.database import get_db
from backend.app.models.models import Cage, Mouse
from backend.app.models.qiwulab import CageProfile, Litter, MouseProfile, MouseStatusEvent, WorkPlan
from backend.app.routers.qiwulab import age_days, get_config, has_result, tail_pending, today
from backend.app.routers.workplans import allowed_strains, execution_record, item_recorded, load_locations, location, plan_view
from backend.app.services.genotype_service import merge_legacy_results
from backend.app.services import cage_use, colony_actions as act, mouse_records
from backend.app.models.breeding import BreedingCycle
from backend.app.services.breeding import cycle_views, cycles_for_parents, parent_retirements
from backend.app.services.current_litters import current_litter_index, current_litters

router = APIRouter(prefix='/api/qiwulab', tags=['Home'])
GONE = ('死亡', '下落不明')


def strain_summary(db, strain, mice, profiles, config, since, tail_handled=frozenset()):
    live = [m for m in mice if m.status not in GONE and m.status != '出笼']
    genes = config.get('strain_genes', {}).get(strain, [])
    results = [merge_legacy_results(m, profiles[m.id].gene_results if m.id in profiles else {}, genes) for m in live]
    distribution = {}
    for gene in genes:
        values = (str(row.get(gene) or '').strip() for row in results)
        counts = Counter(v if has_result(v) else '未鉴定' for v in values)
        distribution[gene] = [{'value': v, 'count': n} for v, n in counts.most_common(8)]
    genotyped = sum(1 for row in results if genes and all(has_result(row.get(g)) for g in genes))
    return {'strain': strain, 'live': len(live), 'male': sum(m.gender == 'M' for m in live),
            'female': sum(m.gender == 'F' for m in live), 'breeding': sum(m.status == '繁育中' for m in live),
            'genotyped': genotyped, 'genes': genes, 'distribution': distribution,
            'tail_pending': sum(tail_pending(m, profiles.get(m.id), config, m.id in tail_handled) for m in live),
            'out': sum(m.status == '出笼' for m in mice), 'dead': sum(m.status == '死亡' for m in mice),
            'missing': sum(m.status == '下落不明' for m in mice)}


def home_plans(db):
    return db.query(WorkPlan).filter(WorkPlan.status_data['deleted_at'].as_string().is_(None))


def execution_view(plan, db, user, *, history=False):
    view=plan_view(plan,db,user)
    if (plan.items and not view['items']) or (not plan.items and not view['can_manage_plan']):
        return None
    result={**view}
    result['can_manage_plan']=view['can_manage_plan'] and not history
    result['items']=view['items'] if history else [i for i in view['items'] if not item_recorded(i)]
    visible={i['key'] for i in result['items']}
    result['buildings']=[{**b,
        'items':[i for i in b['items'] if i['key'] in visible],
        'display_groups':[g for g in b['display_groups'] if g['key'] in visible],
    } for b in view['buildings']]
    return result


@router.get('/home')
def home(scope: Literal['mine', 'all'] = 'mine', db: Session = Depends(get_db), user=Depends(require_auth)):
    if user.role not in ('admin', 'researcher'): raise HTTPException(403, '首页仅供品系负责人和管理员使用')
    strains = allowed_strains(db, user)
    config = get_config(db)
    since = (today() - dt.timedelta(days=29)).isoformat()
    mice = db.query(Mouse).filter(Mouse.strain.in_(strains)).all() if strains else []
    profiles = {p.mouse_id: p for p in db.query(MouseProfile).filter(MouseProfile.mouse_id.in_([m.id for m in mice]))} if mice else {}
    by_strain = {}
    for m in mice: by_strain.setdefault(m.strain, []).append(m)
    handled = mouse_records.tail_handled_ids(db, [m.id for m in mice])
    rows = [strain_summary(db, s, by_strain.get(s, []), profiles, config, since, handled) for s in strains]
    cages = db.query(Cage).filter(Cage.strain.in_(strains), cage_use.active_cage_filter()).options(selectinload(Cage.mice)).all() if strains else []
    cage_profiles = {p.cage_id: p for p in db.query(CageProfile).filter(CageProfile.cage_id.in_([c.id for c in cages]))} if cages else {}
    litters = db.query(Litter).filter(Litter.strain.in_(strains), Litter.cage_id.in_([c.id for c in cages])).all() if cages else []
    occupied_litter_ids = {l.cage_id for l in litters if l.quantity_unknown or l.count > (l.tagged_count or 0)}
    occupied = [c for c in cages if c.id in occupied_litter_ids or any(m.status not in cage_use.ABSENT for m in c.mice)]
    recent_deaths = db.query(func.count(func.distinct(MouseStatusEvent.mouse_id))).join(Mouse, Mouse.id == MouseStatusEvent.mouse_id).filter(
        Mouse.strain.in_(strains), Mouse.status == '死亡', MouseStatusEvent.kind.in_(['安乐死', '死亡']),
        MouseStatusEvent.on_date.between(since, today().isoformat())).scalar() if strains else 0
    totals = {k: sum(r[k] for r in rows) for k in ('live', 'male', 'female', 'breeding', 'genotyped', 'tail_pending', 'out', 'dead', 'missing')}
    totals.update(cages=len(occupied), all_cages=len(cages),
                  breeding_cages=sum(1 for c in occupied if (cage_profiles.get(c.id) and cage_profiles[c.id].kind == '繁育笼') or any(m.status == '繁育中' for m in c.mice)),
                  unplaced=sum(1 for c in occupied if not (cage_profiles.get(c.id) and cage_profiles[c.id].rack_id is not None)),
                  pups=sum(max(0, l.count - l.tagged_count) for l in litters if not l.quantity_unknown),
                  unknown_litters=sum(1 for l in litters if l.quantity_unknown),
                  deaths_30d=recent_deaths)
    query = home_plans(db)
    if user.role=='admin' and scope=='mine':query=query.filter(WorkPlan.owner==user.username)
    plans = []
    for p in query.order_by(WorkPlan.scheduled_on.desc(), WorkPlan.id.desc()):
        if not set(p.strains).intersection(strains) or execution_record(p):continue
        if not p.items and not (p.status_data or {}).get('execution_review'):continue
        view=execution_view(p,db,user)
        if view and (view['items'] or view['can_manage_plan']):plans.append(view)
    retirements = parent_retirements(db, (c.id for c in cages))
    latest = {}
    for event in retirements:
        latest.setdefault((event['cage_id'], event['label']), event)
    return {'strains': strains, 'totals': totals, 'rows': rows, 'tail_age_days': config['tail_age_days'],
            'plans': plans, 'parent_retirements': list(latest.values())}


@router.get('/home/work-history')
def work_history(start:dt.date,end:dt.date,on_date:dt.date,scope:Literal['mine','all']='mine',
                 db:Session=Depends(get_db),user=Depends(require_auth)):
    if user.role not in ('admin','researcher'):raise HTTPException(403,'历史清单仅供品系负责人和管理员使用')
    if not start<=on_date<=end or (end-start).days>41:raise HTTPException(422,'请选择日历中的日期')
    strains=set(allowed_strains(db,user))
    counts=Counter();views=[]
    query=home_plans(db).filter(WorkPlan.scheduled_on.between(start.isoformat(),end.isoformat()))
    for plan in query.order_by(WorkPlan.scheduled_on,WorkPlan.id.desc()):
        record=execution_record(plan)
        if not record or not strains.intersection(plan.strains):continue
        permitted_items=[]
        for item in plan.items:
            strain=item.get('strain')
            if not strain and item.get('cage_id'):
                cage=db.get(Cage,item['cage_id'])
                strain=cage.strain if cage else None
            if user.role=='admin' or strain in strains:permitted_items.append(item)
        if plan.items and not permitted_items:continue
        involved=user.username in (plan.owner,record.get('by')) or any((i.get('result') or {}).get('by')==user.username for i in permitted_items)
        if not involved and not (user.role=='admin' and scope=='all'):continue
        counts[plan.scheduled_on]+=1
        if plan.scheduled_on==on_date.isoformat():
            view=execution_view(plan,db,user,history=True)
            if view:views.append(view)
    return {'counts':dict(counts),'plans':views}


def detail_mice(db, mice, config, strain, *, profiles=None, locations=None):
    if profiles is None:
        profiles = {p.mouse_id: p for p in db.query(MouseProfile).filter(MouseProfile.mouse_id.in_([m.id for m in mice]))} if mice else {}
    if locations is None:
        locations = load_locations(db, {m.cage_id for m in mice if m.cage_id})
    statuses = mouse_records.current_statuses(db, [m.id for m in mice])
    genes = config.get('strain_genes', {}).get(strain, [])
    rows = []
    for m in mice:
        p = profiles.get(m.id)
        status = mouse_records.current_status_view(statuses.get(m.id), m.status)
        results = merge_legacy_results(m, p.gene_results if p else {}, genes)
        cage = locations[Cage].get(m.cage_id)
        age = age_days(m.dob)
        rows.append({'id': m.id, 'mouse_code': m.mouse_code, 'gender': m.gender, 'dob': m.dob, 'age_days': age,
                     'age_weeks': round(age / 7, 1) if age is not None else None, 'status': m.status,
                     'current_status': status['kind'] if status else '',
                     'cage_id': m.cage_id, 'cage_code': cage.cage_code if cage else '',
                     'location': location(db, cage, locations) if cage else '未入笼', 'generation': p.generation if p else '',
                     'parents': m.parents or '', 'genes': {g: results.get(g, '') for g in (genes or list(results))}})
    return genes, rows


def visible_strain(db, user, strain):
    if user.role not in ('admin', 'researcher') or strain not in allowed_strains(db, user):
        raise HTTPException(403, '只能查看自己负责品系的明细')


@router.get('/home/breeding')
def breeding_detail(strain: str, db: Session = Depends(get_db), user=Depends(require_auth)):
    """Breeding cages of one strain, each with its parents (adults) and current pups."""
    visible_strain(db, user, strain)
    config = get_config(db)
    cages = []
    # A reused cage must never inherit the previous occupants' litters.
    cycles = cycle_views(db, db.query(BreedingCycle).filter(BreedingCycle.strain == strain).all())
    litter_index = current_litter_index(db, strain)
    known_parent_ids = {p.get('mouse_id') for cycle in cycles for p in cycle['parents']}
    strain_cages = db.query(Cage).filter(Cage.strain == strain, cage_use.active_cage_filter()).options(selectinload(Cage.mice)).all()
    cage_ids = {c.id for c in strain_cages}
    locations = load_locations(db, cage_ids)
    live_mice = [m for c in strain_cages for m in c.mice if m.strain == strain and m.status not in cage_use.ABSENT]
    genes, details = detail_mice(db, live_mice, config, strain, locations=locations)
    by_mouse = {row['id']: row for row in details}
    by_cage = {}
    for litter in db.query(Litter).filter(Litter.cage_id.in_(cage_ids), Litter.strain == strain).order_by(Litter.birth_date):
        if litter.quantity_unknown or litter.count > litter.tagged_count:
            by_cage.setdefault(litter.cage_id, []).append({
                'birth_date': litter.birth_date, 'count': None if litter.quantity_unknown else litter.count - litter.tagged_count})
    retirements = {}
    for event in parent_retirements(db, cage_ids):
        retirements.setdefault(event['cage_id'], []).append(event)
    for c in strain_cages:
        live = [m for m in c.mice if m.id in by_mouse]
        profile = locations[CageProfile].get(c.id)
        active_breeding = bool((profile and profile.kind == '繁育笼') or any(m.status == '繁育中' for m in live))
        if not (active_breeding or any(m.id in known_parent_ids for m in live)): continue
        parents = [m for m in live if m.status == '繁育中' or m.id in known_parent_ids]
        if not parents:
            parents = [m for m in live if (age_days(m.dob) or 0) >= 42]
        young = [m for m in live if m not in parents]
        order = lambda m: ({'M': 0, 'F': 1}.get(m.gender, 2), m.mouse_code)
        parent_rows = [by_mouse[m.id] for m in sorted(parents, key=order)]
        young_rows = [by_mouse[m.id] for m in sorted(young, key=order)]
        litters = by_cage.get(c.id, [])
        if not live and not litters: continue
        history = cycles_for_parents(cycles, parent_rows)
        current = current_litters(litter_index, c, parent_rows, history, genes, has_result)
        if not active_breeding and not current: continue
        cages.append({'cage_id': c.id, 'cage_code': c.cage_code, 'location': location(db, c, locations), 'mating_date': c.mating_date,
                      'genes': genes, 'parents': parent_rows, 'young': young_rows, 'litters': litters,
                      'parent_retirements': retirements.get(c.id, []),
                      'breeding_cycles': history, 'litter_count': sum(len(cycle['litters']) for cycle in history),
                      'current_litters': current, 'current_litter_count': len(current),
                      'former_breeding': not active_breeding, 'cage_kind': profile.kind if profile else ''})
    cages.sort(key=lambda c: act.natural_code(c['cage_code']))
    return {'strain': strain, 'genes': config.get('strain_genes', {}).get(strain, []), 'cages': cages}


@router.get('/home/genotype')
def genotype_detail(strain: str, gene: str, value: str, db: Session = Depends(get_db), user=Depends(require_auth)):
    """Live mice of one strain whose result for `gene` is `value` ('未鉴定' = no usable result)."""
    visible_strain(db, user, strain)
    config = get_config(db)
    live = [m for m in db.query(Mouse).filter(Mouse.strain == strain) if m.status not in GONE and m.status != '出笼']
    profiles = {p.mouse_id: p for p in db.query(MouseProfile).filter(MouseProfile.mouse_id.in_([m.id for m in live]))} if live else {}
    names = config.get('strain_genes', {}).get(strain, [])
    def result(m):
        p = profiles.get(m.id)
        results = merge_legacy_results(m, p.gene_results if p else {}, names)
        return str(results.get(gene) or '').strip()
    chosen = [m for m in live if (not has_result(result(m)) if value == '未鉴定' else result(m) == value)]
    locations = load_locations(db, {m.cage_id for m in chosen if m.cage_id})
    chosen.sort(key=lambda m: (act.natural_code(getattr(locations[Cage].get(m.cage_id), 'cage_code', '~')), m.mouse_code))
    genes, rows = detail_mice(db, chosen, config, strain, profiles=profiles, locations=locations)
    return {'strain': strain, 'gene': gene, 'value': value, 'genes': genes, 'mice': rows}
