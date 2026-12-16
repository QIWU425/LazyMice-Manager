import datetime as dt
import json
from typing import Literal, Optional
from backend.app.services.ear_identity import find_by_code, require_identified
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.orm import Session
from backend.app.auth import require_auth
from backend.app.database import get_db
from backend.app.models.models import Mouse, Cage, TransferLog
from backend.app.models.qiwulab import Litter, LabConfig
from backend.app.models.breeding import BreedingCycle, BreedingLitter, BreedingLitterLink
from backend.app.services.breeding import cycle_views, litter_view, parent_identity, cycles_for_parents, has_parent_id
from backend.app.services.colony_access import require_strain_manager

router=APIRouter(prefix='/api/qiwulab/breeding',tags=['Breeding history'])


class Strict(BaseModel):
    model_config=ConfigDict(extra='forbid')


class ParentInput(Strict):
    mouse_id: Optional[int]=Field(default=None,gt=0)
    mouse_code: str=Field(default='',max_length=64)
    role: Literal['father','mother','unknown']='unknown'
    removed_on: Optional[dt.date]=None
    removal_note: str=Field(default='',max_length=2000)


class ParentDeparture(Strict):
    mouse_id: Optional[int]=Field(default=None,gt=0)
    mouse_code: str=Field(default='',max_length=64)
    removed_on: dt.date
    removal_note: str=Field(min_length=1,max_length=2000)


class CycleInput(Strict):
    strain: str=Field(min_length=1,max_length=128)
    cage_id: Optional[int]=Field(default=None,gt=0)
    mating_date: Optional[dt.date]=None
    parents: list[ParentInput]=Field(default_factory=list,max_length=10)
    notes: str=Field(default='',max_length=10000)
    version: Optional[int]=None
    previous_cycle_id: Optional[int]=Field(default=None,gt=0)
    previous_cycle_version: Optional[int]=None
    confirm_parent_correction: bool=False
    departures: list[ParentDeparture]=Field(default_factory=list,max_length=10)
    hide_previous: bool=True


class LitterInput(Strict):
    label: str=Field(default='',max_length=32)
    birth_date: Optional[dt.date]=None
    total_count: Optional[int]=Field(default=None,ge=0,le=200)
    male_count: Optional[int]=Field(default=None,ge=0,le=200)
    female_count: Optional[int]=Field(default=None,ge=0,le=200)
    state: Literal['historical','current','resolved','lost']='historical'
    raw_text: str=Field(default='',max_length=10000)
    notes: str=Field(default='',max_length=10000)
    version: Optional[int]=None
    confirm_loss: bool=False

    @model_validator(mode='after')
    def counts(self):
        if self.male_count is not None and self.female_count is not None:
            total=self.male_count+self.female_count
            if self.total_count is None:self.total_count=total
            elif total>self.total_count:raise ValueError('雄鼠数与雌鼠数之和不能超过总数')
        if self.total_count is not None and any(x is not None and x>self.total_count for x in (self.male_count,self.female_count)):
            raise ValueError('性别数量不能超过总数')
        return self


def start_write(db):
    db.rollback();db.connection().exec_driver_sql('BEGIN IMMEDIATE')


def check_cycle(db,cycle_id,user,write=False):
    c=db.get(BreedingCycle,cycle_id)
    if not c:raise HTTPException(404,'繁殖周期不存在')
    if write:require_strain_manager(db,c.strain,user)
    return c


def log(db,user,action,cycle,detail):
    from backend.app.routers.qiwulab import today
    db.add(TransferLog(action_type=action,mouse_codes=', '.join(p.get('mouse_code','') for p in cycle.parents or []),mouse_count=len(cycle.parents or []),operator=user.username,date=today().isoformat(),notes=json.dumps(detail,ensure_ascii=False)))


@router.get('/cycles')
def list_cycles(mouse_id:Optional[int]=None,cage_id:Optional[int]=None,strain:Optional[str]=None,current_parents:bool=False,db:Session=Depends(get_db),user=Depends(require_auth)):
    q=db.query(BreedingCycle)
    if strain:q=q.filter(BreedingCycle.strain==strain)
    if current_parents:
        cage=db.get(Cage,cage_id) if cage_id is not None else None
        if not cage:raise HTTPException(422,'请选择当前笼位')
        require_strain_manager(db,cage.strain,user)
        q=q.filter(BreedingCycle.strain==cage.strain)
        from backend.app.routers.qiwulab import age_days
        parents=[{'id':m.id,'mouse_code':m.mouse_code} for m in cage.mice if m.status not in ('死亡','下落不明','出笼') and (m.status=='繁育中' or (age_days(m.dob) or 0)>=42)]
        return {'items':cycles_for_parents(cycle_views(db,q.all()),parents)}
    if cage_id is not None:q=q.filter(BreedingCycle.cage_id==cage_id)
    if mouse_id is not None:
        mouse=db.get(Mouse,mouse_id)
        if not mouse:raise HTTPException(404,'小鼠不存在')
        q=q.filter(has_parent_id([mouse_id]))
    cycles=q.order_by(BreedingCycle.mating_date.desc(),BreedingCycle.id.desc()).all()
    return {'items':cycle_views(db,cycles)}


def save_cycle(db,data,user,cycle=None):
    require_strain_manager(db,data.strain,user)
    if cycle and cycle.version!=data.version:raise HTTPException(409,'繁殖周期已更新，请刷新')
    if cycle and cycle.strain!=data.strain:raise HTTPException(422,'不能更换繁殖周期的品系')
    if data.cage_id is not None:
        cage=db.get(Cage,data.cage_id)
        if not cage or cage.strain!=data.strain:raise HTTPException(422,'笼位必须属于本品系')
    parents=[]
    previous_locations={parent_identity(p):p['removed_cage_id'] for p in cycle.parents if p.get('removed_cage_id')} if cycle else {}
    for p in data.parents:
        if p.removed_on:
            from backend.app.routers.qiwulab import today
            if p.removed_on>today() or (data.mating_date and p.removed_on<data.mating_date) or not p.removal_note.strip():
                raise HTTPException(422,'请核对亲本移出日期及去向或原因；移出日期不能早于配对或晚于今天')
        elif p.removal_note.strip():raise HTTPException(422,'填写移出去向或原因时，也须登记实际移出日期')
        value=p.model_dump(mode='json')
        if p.mouse_id is not None:
            m=db.get(Mouse,p.mouse_id)
            if not m or m.strain!=data.strain:
                original=next((parent for parent in (cycle.parents if cycle else []) if parent.get('mouse_id')==p.mouse_id),None)
                if not original or any((original.get(k) or '')!=(value.get(k) or '') for k in ('mouse_code','removed_on','removal_note')) or (original.get('role') or 'unknown')!=p.role:
                    raise HTTPException(422,'新增亲本必须属于本品系，移交亲本的原历史身份须保留')
                value=dict(original)
            else:
                original = next((parent for parent in (cycle.parents if cycle else [])
                                 if parent.get('mouse_id') == m.id), None)
                value['mouse_code'] = (original or {}).get('mouse_code') or m.mouse_code
        elif not p.mouse_code.strip():raise HTTPException(422,'未知档案的亲本需填写原鼠号')
        else:
            value['mouse_code']=p.mouse_code.strip()
            # An exact, case-sensitive code can arrive before autocomplete finishes.
            m=find_by_code(db, value['mouse_code'])
            if m and m.strain == data.strain:
                value['mouse_id'] = m.id
                value['mouse_code'] = m.mouse_code
        actual_cage=previous_locations.get(parent_identity(value))
        if actual_cage and p.removed_on:value['removed_cage_id']=actual_cage
        parents.append(value)
    require_identified(db, [p['mouse_id'] for p in parents if p.get('mouse_id')])
    identities=[p['mouse_id'] or ('code',p['mouse_code']) for p in parents]
    if len(identities)!=len(set(identities)):raise HTTPException(422,'亲本不能重复')
    if data.previous_cycle_id:
        if cycle:raise HTTPException(422,'更换亲本须新建配对阶段')
        previous=check_cycle(db,data.previous_cycle_id,user,True)
        if previous.version!=data.previous_cycle_version:raise HTTPException(409,'原配对已更新，请刷新后重新登记更换')
        if previous.strain!=data.strain:raise HTTPException(422,'新旧配对必须属于同一品系')
        if not data.mating_date or (previous.mating_date and data.mating_date.isoformat()<previous.mating_date):
            raise HTTPException(422,'请填写不早于原配对日期的更换日期')
        if not parents:raise HTTPException(422,'请登记新阶段的亲本')
        if {parent_identity(p) for p in parents}=={parent_identity(p) for p in previous.parents}:
            raise HTTPException(422,'亲本组合未改变；请核对新亲本鼠号')
        removed={parent_identity(p) for p in previous.parents}-{parent_identity(p) for p in parents}
        departures={parent_identity(p.model_dump()):p for p in data.departures}
        if set(departures)!=removed or len(departures)!=len(data.departures):
            raise HTTPException(422,'请为每只移出的原亲本登记移出日期及去向或原因')
        from backend.app.routers.qiwulab import today
        if data.mating_date>today():raise HTTPException(422,'亲本更换只登记已发生的操作，日期不能晚于今天')
        for departure in departures.values():
            if departure.removed_on>today() or (previous.mating_date and departure.removed_on.isoformat()<previous.mating_date) or not departure.removal_note.strip():
                raise HTTPException(422,'请核对移出日期（原配对开始至今天）及去向或原因')
        previous.parents=[{**p,**({'removed_on':departures[parent_identity(p)].removed_on.isoformat(),'removal_note':departures[parent_identity(p)].removal_note.strip()} if parent_identity(p) in departures else {})} for p in previous.parents]
        previous.version+=1
        key=f'breeding-cycle-meta:{previous.id}'
        meta=db.get(LabConfig,key) or LabConfig(key=key,value={})
        meta.value={**(meta.value or {}),'hidden':data.hide_previous,'closed_on':data.mating_date.isoformat()};db.add(meta)
    parent_changed=bool(cycle and {parent_identity(p)+(p.get('role','unknown'),) for p in parents}!={parent_identity(p)+(p.get('role','unknown'),) for p in cycle.parents})
    if parent_changed and db.query(BreedingLitter).filter_by(cycle_id=cycle.id).first() and not data.confirm_parent_correction:
        raise HTTPException(409,'此配对已有窝次；实际更换亲本请新建配对阶段。仅修正录入错误时，需再次确认更正历史亲本。')
    c=cycle or BreedingCycle(strain=data.strain,version=1)
    old_parents=list(cycle.parents or []) if cycle else []
    for k in ('cage_id','notes'):setattr(c,k,getattr(data,k))
    c.parents=parents;c.mating_date=data.mating_date.isoformat() if data.mating_date else None
    if cycle:c.version+=1
    db.add(c);db.flush();log(db,user,'编辑繁殖周期' if cycle else '新增繁殖周期',c,{'cycle_id':c.id,'version':c.version,'previous_cycle_id':data.previous_cycle_id,'parent_correction':parent_changed,'previous_parents':old_parents,'parents':parents,'departures':[p.model_dump(mode='json') for p in data.departures]});db.commit()
    return cycle_views(db,[c])[0]


@router.post('/cycles')
def create_cycle(data:CycleInput,db:Session=Depends(get_db),user=Depends(require_auth)):
    start_write(db);return save_cycle(db,data,user)


@router.put('/cycles/{cycle_id}')
def update_cycle(cycle_id:int,data:CycleInput,db:Session=Depends(get_db),user=Depends(require_auth)):
    start_write(db);return save_cycle(db,data,user,check_cycle(db,cycle_id,user,True))


class VisibilityInput(Strict):
    hidden: bool
    version: int


@router.put('/cycles/{cycle_id}/visibility')
def set_cycle_visibility(cycle_id:int,data:VisibilityInput,db:Session=Depends(get_db),user=Depends(require_auth)):
    start_write(db);cycle=check_cycle(db,cycle_id,user,True)
    if cycle.version!=data.version:raise HTTPException(409,'配对记录已更新，请刷新')
    key=f'breeding-cycle-meta:{cycle.id}';meta=db.get(LabConfig,key) or LabConfig(key=key,value={})
    meta.value={**(meta.value or {}),'hidden':data.hidden};db.add(meta);cycle.version+=1
    log(db,user,'隐藏旧配对' if data.hidden else '恢复显示配对',cycle,{'cycle_id':cycle.id,'hidden':data.hidden})
    db.commit();return cycle_views(db,[cycle])[0]


@router.delete('/cycles/{cycle_id}')
def delete_cycle(cycle_id:int,version:int=Query(...,ge=1),db:Session=Depends(get_db),user=Depends(require_auth)):
    start_write(db);cycle=check_cycle(db,cycle_id,user,True)
    if cycle.version!=version:raise HTTPException(409,'繁殖周期已更新，请刷新')
    if db.query(BreedingLitter).filter_by(cycle_id=cycle_id).first():
        raise HTTPException(409,'此周期仍有窝次记录；请先检查并单独处理窝次')
    log(db,user,'删除繁殖周期',cycle,{'cycle_id':cycle.id})
    meta=db.get(LabConfig,f'breeding-cycle-meta:{cycle.id}')
    if meta:db.delete(meta)
    db.delete(cycle);db.commit();return {'deleted':True}


def save_litter(db,c,data,user,litter=None):
    if litter and litter.version!=data.version:raise HTTPException(409,'窝次已更新，请刷新')
    l=litter or BreedingLitter(cycle_id=c.id,version=1)
    link=db.get(BreedingLitterLink,l.id) if l.id else None
    if link:
        operational=db.get(Litter,link.litter_id)
        if operational:
            from backend.app.routers.workplans import require_litter_not_deleted, sync_litter_reservations
            from backend.app.services import cage_use, colony_actions
            from backend.app.routers.qiwulab import today
            require_litter_not_deleted(db,operational.id)
            require_strain_manager(db,operational.strain,user)
            if operational.strain!=c.strain:
                raise HTTPException(409,'关联整窝的品系与繁殖周期不一致')
            if not data.birth_date or data.birth_date>today():
                raise HTTPException(422,'请核对整窝出生日期')
            new_date=data.birth_date.isoformat()
            retime=new_date!=l.birth_date
            resize=data.total_count!=l.total_count
            transition=data.state!=l.state
            # An edit to historical text must never copy a birth total over live stock.
            if retime or resize or transition:
                cage=cage_use.active_cage(db,operational.cage_id)
                if not cage or cage.strain!=c.strain or l.state=='lost':
                    raise HTTPException(409,'已丢失的整窝或已归档的来源笼只可补充历史备注')
                tagged=operational.tagged_count or 0
                if retime:
                    if tagged:raise HTTPException(409,'本窝已有编号档案，请先核对出生日期')
                    old_date=operational.birth_date
                    operational.birth_date=new_date
                    dates=set(cage.litter_birth_dates or [])
                    if cage.litter_birth_date:dates.add(cage.litter_birth_date)
                    if not db.query(Litter.id).filter(Litter.cage_id==cage.id,Litter.id!=operational.id,Litter.birth_date==old_date).first():
                        dates.discard(old_date)
                    dates.add(new_date)
                    cage.litter_birth_dates=sorted(dates)
                    cage.litter_birth_date=max(dates)
                if resize:
                    if tagged and (data.total_count is None or data.total_count<tagged):
                        raise HTTPException(422,'总数不能少于已编号数量')
                    operational.quantity_unknown=data.total_count is None
                    operational.count=data.total_count or 0
                if transition:
                    operational.tail_excluded=data.state!='current'
                if data.state=='lost':
                    if not data.confirm_loss:
                        raise HTTPException(409,'请确认将剩余未编号幼鼠清零，已编号个体去留须单独登记')
                    colony_actions.set_untagged(operational,0)
                    colony_actions.note(db,user,f'{today().isoformat()} 整窝丢失：{new_date} 出生，未编号余量清零，已编号个体不变',cage=cage,color='red')
                remaining=colony_actions.untagged(operational)
                if data.state=='resolved' and remaining!=0:
                    raise HTTPException(422,'本窝仍有未编号幼鼠，请先核对实际剩余数量')
                if data.state=='current' and remaining==0:
                    raise HTTPException(422,'当前整窝须保留未编号幼鼠；整窝丢失请明确选择相应状态')
                sync_litter_reservations(db,operational,remaining,sync_history=False)
                if remaining==0:
                    cage_use.after_departures(db,[cage.id],user,today())
            if data.notes!=l.notes or data.raw_text!=l.raw_text:
                operational.notes=data.notes or data.raw_text
    for k in ('label','total_count','male_count','female_count','state','raw_text','notes'):setattr(l,k,getattr(data,k))
    l.birth_date=data.birth_date.isoformat() if data.birth_date else None
    if litter:l.version+=1
    db.add(l);db.flush();log(db,user,'编辑窝次' if litter else '新增窝次',c,{'litter_id':l.id,'label':l.label,'version':l.version});db.commit()
    return litter_view(l,{l.id:link.litter_id} if link else {})


@router.post('/cycles/{cycle_id}/litters')
def create_litter(cycle_id:int,data:LitterInput,db:Session=Depends(get_db),user=Depends(require_auth)):
    start_write(db);return save_litter(db,check_cycle(db,cycle_id,user,True),data,user)


@router.put('/litters/{litter_id}')
def update_litter(litter_id:int,data:LitterInput,db:Session=Depends(get_db),user=Depends(require_auth)):
    start_write(db);l=db.get(BreedingLitter,litter_id)
    if not l:raise HTTPException(404,'窝次不存在')
    return save_litter(db,check_cycle(db,l.cycle_id,user,True),data,user,l)


@router.delete('/litters/{litter_id}')
def delete_litter(litter_id:int,version:int=Query(...,ge=1),db:Session=Depends(get_db),user=Depends(require_auth)):
    start_write(db);l=db.get(BreedingLitter,litter_id)
    if not l:raise HTTPException(404,'窝次不存在')
    c=check_cycle(db,l.cycle_id,user,True)
    if l.version!=version:raise HTTPException(409,'窝次已更新，请刷新')
    if db.get(BreedingLitterLink,l.id):raise HTTPException(409,'此窝已关联剪尾整窝，请改状态保留关联历史')
    log(db,user,'删除窝次',c,{'litter_id':l.id,'label':l.label});db.delete(l);db.commit();return {'deleted':True}
