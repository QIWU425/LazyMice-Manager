"""Select numbered samples using recorded litter and sampling provenance."""
from collections import Counter

from fastapi import HTTPException
from sqlalchemy.orm import selectinload

from backend.app.models.models import Mouse
from backend.app.models.qiwulab import GenotypingBatch, Litter, MouseProfile
from backend.app.services.colony_actions import natural_code
from backend.app.services.ear_identity import code_index, reference_index, parent_text
from backend.app.services.current_litters import litter_sources, logged_mouse_ids, parent_codes, worklog_details
from backend.app.services.ear_tags import release_cutoffs


def archived_batches(db, strain):
    for batch in db.query(GenotypingBatch).filter_by(strain=strain).order_by(GenotypingBatch.id.desc()):
        if (batch.data or {}).get('committed'):
            yield batch


def litter_roots(db, litter_ids):
    parents = {}
    for _, detail in worklog_details(db, '分笼'):
        source = detail.get('litter')
        daughters = detail.get('target_litter_ids')
        if type(source) is not int or source not in litter_ids or not isinstance(daughters,list):
            continue
        for daughter in daughters:
            if type(daughter) is int and daughter in litter_ids and daughter != source:
                parents.setdefault(daughter,set()).add(source)

    roots = {}
    for litter_id in litter_ids:
        current = litter_id
        visited = set()
        while len(parents.get(current, ())) == 1 and current not in visited:
            visited.add(current)
            current = next(iter(parents[current]))
        roots[litter_id] = litter_id if current in visited or len(parents.get(current, ())) > 1 else current
    return roots


def sample_groups(db, batch, mouse_id):
    mice = db.query(Mouse).filter_by(strain=batch.strain).options(selectinload(Mouse.cage)).all()
    selectable = {m.id:m for m in mice if m.status not in ('死亡','下落不明')}
    anchor = selectable.get(mouse_id)
    if not anchor:
        raise HTTPException(404, '该编号小鼠不在当前品系的可选范围内')
    profiles = {p.mouse_id:p for p in db.query(MouseProfile).join(Mouse, Mouse.id==MouseProfile.mouse_id)
                .filter(Mouse.strain==batch.strain)}
    litters = {l.id:l for l in db.query(Litter).filter_by(strain=batch.strain)}
    codes = code_index(db, mice)
    tail_logs = list(worklog_details(db, '剪尾'))
    batches = list(archived_batches(db, batch.strain))
    cutoffs = release_cutoffs(db)
    sources = litter_sources(litters.keys(), codes, tail_logs, (b.data for b in batches), cutoffs)
    roots = litter_roots(db, litters.keys())
    source_roots = {mid:{roots[ref] for ref in refs} for mid,refs in sources.items()}
    groups=[]

    def add(group_id, kind, label, ids, confirmed=True, sampled_at=None):
        members=sorted((selectable[mid] for mid in ids & selectable.keys()),key=lambda m:natural_code(m.mouse_code))
        if len(members)<2:
            return
        groups.append({'id':group_id,'kind':kind,'label':label,'confirmed':confirmed,'mice':[
            {'id':m.id,'mouse_code':m.mouse_code,'dob':m.dob,'gender':m.gender,'parents':m.parents,
             'cage_id':m.cage_id,'cage_code':m.cage.cage_code if m.cage else '',
             'tail_sampled_at':sampled_at or (profiles[m.id].tail_sampled_at if m.id in profiles else None),
             'generation':profiles[m.id].generation if m.id in profiles else ''} for m in members]})

    for root in sorted(source_roots.get(anchor.id, ())):
        litter=litters[root]
        add(f'litter:{root}','litter',f'{litter.birth_date} 出生 · 窝次 #{root}',
            {mid for mid,refs in source_roots.items() if root in refs})

    cohort_members=set()
    for log, detail in reversed(tail_logs):
        members=logged_mouse_ids(log,detail,codes,cutoffs)
        if anchor.id in members and log.date:
            add(f'tail:{log.id}','tail',f'{log.date} 剪尾登记 #{log.id}',members,sampled_at=log.date)
            cohort_members.update(members)
    for archived in batches:
        sampled_at=archived.data.get('sampled_at')
        members={sample.get('mouse_id') for sample in archived.data.get('applied',[])}
        if sampled_at and anchor.id in members:
            add(f'assay:{archived.id}','tail',f'{sampled_at} 鉴定批次 · {archived.title}',members,sampled_at=sampled_at)
            cohort_members.update(members)

    exact_litter={m['id'] for g in groups if g['kind']=='litter' for m in g['mice']}
    references = reference_index(db)
    anchor_parents=parent_codes(parent_text(anchor.parents, references))
    if anchor.dob and anchor_parents:
        related={m.id for m in selectable.values() if m.id not in exact_litter and m.dob==anchor.dob
                 and parent_codes(parent_text(m.parents, references))==anchor_parents and
                 (not source_roots.get(anchor.id) or not source_roots.get(m.id))}
        add('possible-litter','litter',f'{anchor.dob} 出生 · 亲本一致，窝次待核对',related | {anchor.id},False)
    sampled_at=profiles[anchor.id].tail_sampled_at if anchor.id in profiles else None
    if sampled_at:
        related={mid for mid,p in profiles.items() if p.tail_sampled_at==sampled_at and mid not in cohort_members}
        add('possible-tail','tail',f'{sampled_at} 同日剪尾 · 批次待核对',related | {anchor.id},False)
    return groups


def result_options(db, strain, gene):
    values=Counter()

    def collect(value):
        value=value.strip() if isinstance(value,str) else ''
        if len(value)<=64 and value not in ('','未鉴定','未检测','待测','?','？','/','-'):
            values[value]+=1

    profiles=db.query(MouseProfile.gene_results).join(Mouse,Mouse.id==MouseProfile.mouse_id).filter(Mouse.strain==strain)
    for results, in profiles:
        collect((results or {}).get(gene))
    for batch in archived_batches(db,strain):
        pages={page['id'] for page in batch.data.get('pages',[]) if page.get('gene')==gene}
        if pages:
            for sample in batch.data.get('samples',[]):
                for page_id in pages:
                    collect((sample.get('results') or {}).get(page_id))
    return sorted(values,key=lambda value:(-values[value],value.casefold(),value))[:80]
