"""Auditable full rebuild from a caller-supplied workbook specification.

No production database is opened by parsing. Source files and reports are private
deployment inputs, never application source. Parsing preserves case in ear tags.
"""
import datetime as dt
import hashlib
import json
import re
import posixpath
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree as ET

import openpyxl
from openpyxl.utils.cell import range_boundaries, coordinate_from_string, column_index_from_string
from openpyxl.utils.datetime import from_excel


def cell_text(value):
    if value is None:return ''
    if isinstance(value,(dt.datetime,dt.date)):return value.date().isoformat() if isinstance(value,dt.datetime) else value.isoformat()
    if isinstance(value,float) and value.is_integer():return str(int(value))
    return str(value).strip()


def parse_date(value):
    text=cell_text(value)
    if not text:return None
    if re.fullmatch(r'\d{5}',text) and 20000<int(text)<60000:return from_excel(int(text)).date().isoformat()
    patterns=[(r'^(20\d{2})(\d{2})(\d{2})(?:$|[^\d])',0),(r'^(\d{2})(\d{2})(\d{2})$',2000),
              (r'^(20\d{2})[./年-](\d{1,2})[./月-](\d{1,2})',0),(r'^(\d{2})[./-](\d{1,2})[./-](\d{1,2})',2000)]
    for pattern,offset in patterns:
        m=re.match(pattern,text)
        if m:
            try:return dt.date(int(m[1])+offset,int(m[2]),int(m[3])).isoformat()
            except ValueError:pass
    for fmt in ('%m/%d/%Y','%m/%d/%y'):
        try:return dt.datetime.strptime(text,fmt).date().isoformat()
        except ValueError:pass
    return None


def cage_code(value):
    text=cell_text(value)
    m=re.search(r'(?:VI[-_])?(\d{3})[-.]([A-Za-z]|\d+(?:-\d+)?)',text,re.I)
    return f'{m[1]}-{m[2]}' if m else text


def ear_key(code,strain=''):
    m=re.match(r'^#?([A-Za-z]*)(\d+)',code)
    return (m[1],str(int(m[2])),strain if not m[1] else '') if m else (code,'',strain)


def litter_cell(value):
    raw=cell_text(value)
    result={'birth_date':None,'total_count':None,'male_count':None,'female_count':None,'raw_text':raw,'state':'historical','notes':''}
    m=re.match(r'^\s*((?:20\d{2}|\d{2})[./-]\d{1,2}[./-]\d{1,2}|20\d{6}|\d{6})\s*(.*)',raw)
    if not m:return result
    tail=m[2]
    if not re.match(r'[（(]|(?:新?生)',tail):return result
    result['birth_date']=parse_date(m[1])
    counts={}
    for number,gender in re.findall(r'(\d+)\s*([MF♂♀])',tail,re.I):counts['male_count' if gender.upper() in ('M','♂') else 'female_count']=int(number)
    result.update(counts)
    explicit=re.search(r'(?:新?生)\s*(\d+)\s*只|[（(]\s*(\d+)\s*(?:[）),，;；]|只)',tail)
    if explicit:result['total_count']=int(next(x for x in explicit.groups() if x is not None))
    if len(counts)==2:
        total=sum(counts.values())
        if result['total_count'] is None:result['total_count']=total
        elif result['total_count']!=total:result['notes']='原文总数与性别合计不一致；保留原文，结构化性别数待核对';result['male_count']=result['female_count']=None
    if re.search(r'dead|死亡|食仔|淘汰|安乐死',tail,re.I) and not re.search(r'疑似|可能|未确认',tail):result['state']='lost'
    return result


def workbook_rows(path):
    """Skip formatting-only giant dimensions, but retain every populated cell."""
    workbook=openpyxl.load_workbook(path,read_only=True,data_only=True)
    with ZipFile(path) as archive:
        for sheet in workbook:
            xml=ET.fromstring(archive.read(sheet._worksheet_path))
            ns={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
            populated=[c.attrib['r'] for c in xml.findall('.//s:sheetData/s:row/s:c',ns) if c.find('s:v',ns) is not None or c.find('s:is',ns) is not None or c.find('s:f',ns) is not None]
            maximum_col=max((column_index_from_string(coordinate_from_string(c)[0]) for c in populated),default=1)
            maximum_row=max((coordinate_from_string(c)[1] for c in populated),default=1)
            merged=[range_boundaries(c.attrib['ref']) for c in xml.findall('.//s:mergeCell',ns)]
            comments=defaultdict(list)
            relpath=posixpath.join(posixpath.dirname(sheet._worksheet_path),'_rels',posixpath.basename(sheet._worksheet_path)+'.rels')
            if relpath in archive.namelist():
                for rel in ET.fromstring(archive.read(relpath)):
                    if rel.attrib.get('Type','').endswith('/comments'):
                        target=rel.attrib['Target'];target=target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join(posixpath.dirname(sheet._worksheet_path),target))
                        for comment in ET.fromstring(archive.read(target)).findall('.//s:comment',ns):
                            coordinate=comment.attrib['ref'];row=coordinate_from_string(coordinate)[1]
                            comments[row].append(coordinate+': '+''.join(n.text or '' for n in comment.findall('.//s:t',ns)))
            rows={i:[cell_text(v) for v in row] for i,row in enumerate(sheet.iter_rows(max_row=maximum_row,max_col=maximum_col,values_only=True),1)}
            for c1,r1,c2,r2 in merged:
                if c1==c2 and r1 in rows and c1<=maximum_col:
                    value=rows[r1][c1-1]
                    for r in range(r1,r2+1):
                        if r in rows and not rows[r][c1-1]:rows[r][c1-1]=value
            yield sheet.title,[(i,v,comments.get(i,[])) for i,v in rows.items() if any(v) or comments.get(i)]
    workbook.close()


def parse_workbooks(spec):
    records=[];group_rows=[];archives=[];warnings=[];sources=[];summaries=[];reference_genotypes=[]
    for source in spec['sources']:
        path=Path(source['path']).resolve()
        digest=hashlib.sha256(path.read_bytes()).hexdigest();strain=source['strain']
        sources.append({'file':path.name,'sha256':digest,'bytes':path.stat().st_size,'strain':strain})
        for sheet,rows in workbook_rows(path):
            labels={};header_start=0;stats=Counter()
            role=source.get('sheet_roles',{}).get(sheet,'support' if 'mating' in sheet.lower() or sheet=='HFD' else 'primary')
            if sheet in source.get('reference_sheets',[]):role='reference'
            for number,values,comments in rows:
                source_key=f'{digest}:{sheet}:{number}'
                if any(v.lower()=='mice id' for v in values):
                    labels={i:v for i,v in enumerate(values) if v};header_start=next(i for i,v in labels.items() if v.lower()=='mice id');stats['header']+=1;continue
                payload={'file':path.name,'sha256':digest,'strain':strain,'sheet':sheet,'row':number,'labels':labels.copy(),'values':{str(i):v for i,v in enumerate(values) if v},'comments':comments}
                archives.append({'source_key':source_key,'strain':strain,'payload':payload,'category':'参考记录'})
                retest=source.get('reference_genotype_sheets',{}).get(sheet)
                if retest and len(values)>retest.get('code_column',0):
                    code=values[retest.get('code_column',0)]
                    if re.match(r'^[A-Za-z]+\d+',code):
                        extract=lambda mapping:{gene:values[int(column)] for column,gene in mapping.items() if int(column)<len(values)}
                        reference_genotypes.append({'source':source_key,'strain':strain,'code':code,'genes':extract(retest['result_columns']),
                                                    'previous_genes':extract(retest.get('previous_columns',{}))})
                        archives[-1]['category']='重新鉴定来源';stats['reference_genotype']+=1;continue
                status_index=next((i for i,v in enumerate(values[:12]) if v.lower() in ('live','dead','missing')),None)
                if not labels or status_index is None or role=='reference':stats['reference']+=1;continue
                start=status_index-4
                if start<0:stats['unparsed']+=1;warnings.append({'source':source_key,'reason':'无法定位鼠号列'});continue
                shift=start-header_start
                find=lambda name:next((i+shift for i,label in labels.items() if label.lower()==name),None)
                father,cage=find('father'),find('cage no.')
                if father is None or cage is None:stats['unparsed']+=1;warnings.append({'source':source_key,'reason':'缺少父本/笼号表头'});continue
                get=lambda i: values[i] if i is not None and 0<=i<len(values) else ''
                code=get(start);born=parse_date(get(start+1));sex={'♂':'M','♀':'F','M':'M','F':'F'}.get(get(start+3),'未知')
                def gene_name(label):
                    clean=re.split(r'[（(]',label)[0].strip()
                    return source.get('gene_aliases',{}).get(clean,clean)
                genes={gene_name(labels.get(i-shift,'')):get(i) for i in range(status_index+1,father) if labels.get(i-shift)}
                mating_col=find('mating date')
                litter_values=[{'label':re.sub(r'(?i)^litter\s*','L',label),'column':i,**litter_cell(get(i+shift))} for i,label in labels.items() if re.match(r'litter',label,re.I) and get(i+shift)]
                remarks=[f'{labels.get(i-shift) or "备注"}：{v}' for i,v in enumerate(values) if v and i>cage and not re.match(r'litter',labels.get(i-shift,''),re.I)]
                remarks.extend(comments)
                item={'code':code,'key':ear_key(code,strain),'dob':born,'gender':sex,'generation':get(start+2),'strain':strain,
                      'status_raw':get(status_index).lower(),'genes':genes,'parents':f'父本: {get(father)}; 母本: {get(father+1)}',
                      'cage_code':cage_code(get(cage)),'mating_date':parse_date(get(mating_col)),'treatment':get(cage-2),'treatment_at':parse_date(get(cage-1)),
                      'death_date':parse_date(get(cage-3)),'notes':'\n'.join(remarks),'litters':litter_values,
                      'sheet':sheet,'row':number,'source':source_key,'role':role,'priority':source.get('sheet_priority',{}).get(sheet,0),'sources':[source_key]}
                if get(start+1) and not born:warnings.append({'source':source_key,'reason':'出生日期无法解析','value':get(start+1)})
                if '新生' in code or '只' in code or code in ('','若干','待打耳标'):
                    match=re.search(r'(\d+)\s*只',code);item['count']=int(match[1]) if match else None
                    group_rows.append(item);archives[-1]['category']='整窝来源';stats['litter']+=1
                else:
                    records.append(item);archives[-1]['category']='个体来源';stats['individual']+=1
            summaries.append({'strain':strain,'sheet':sheet,'role':role,'nonempty_rows':len(rows),**stats})
    return {'records':records,'litter_rows':group_rows,'archives':archives,'warnings':warnings,'sources':sources,'sheet_summary':summaries,'reference_genotypes':reference_genotypes}


def merge_records(raw,spec):
    excluded=[];groups=defaultdict(list);support=[]
    decisions=spec.get('excluded_history',[])
    for r in raw['records']:
        if any(r['strain']==d['strain'] and r['code']==d['code'] and r['status_raw']==d.get('status','dead') for d in decisions):excluded.append(r);continue
        if r['role']=='primary':groups[(tuple(r['key']),r['dob'],r['gender'])].append(r)
        else:support.append(r)
    ambiguous=[]
    for r in support:
        k=(tuple(r['key']),r['dob'],r['gender'])
        if k in groups:groups[k].append(r);continue
        matches=[g for g in groups if g[0]==k[0]]
        compatible=[g for g in matches if g[1]==k[1] or (g[2]==k[2] and any(x['strain']==r['strain'] for x in groups[g]))]
        if len(compatible)==1:groups[compatible[0]].append(r)
        elif len(matches)==1:groups[matches[0]].append(r)
        elif not matches:groups[k].append(r)
        else:ambiguous.append(r)
    mice=[];blockers=[]
    known_strains={s['strain'] for s in spec['sources']}
    for key,rows in groups.items():
        primary=[r for r in rows if r['role']=='primary'] or rows
        def rank(r):return (r['cage_code'].split('-')[0]+'品系'==r['strain'],r['priority'],r['row'])
        main=max(primary,key=rank);item=dict(main);item['sources']=[r['source'] for r in rows]
        item['genes']=dict(main['genes'])
        for row in rows:
            for gene,value in row['genes'].items():
                if not item['genes'].get(gene):item['genes'][gene]=value
        notes=list(dict.fromkeys(r['notes'] for r in rows if r['notes']))
        for row in rows:
            if row is main:continue
            differences=[]
            for field,label in (('dob','出生日期'),('gender','性别'),('parents','亲本')):
                if row[field] and main[field] and row[field]!=main[field]:differences.append(f'{label}：{row[field]}')
            for gene,value in row['genes'].items():
                if value and main['genes'].get(gene) and value!=main['genes'][gene]:differences.append(f'{gene}：{value}')
            if differences:notes.append(f'字段差异（当前按主表；{row["sheet"]} 第{row["row"]}行）：'+ '；'.join(differences))
        item['notes']='\n\n'.join(notes)
        if item['status_raw']=='live' and item['cage_code'].split('-')[0]+'品系' in known_strains:item['strain']=item['cage_code'].split('-')[0]+'品系'
        if item['status_raw']=='live' and not item['cage_code']:blockers.append({'kind':'live_without_cage','code':item['code'],'source':item['source']})
        item['status']='死亡' if item['status_raw']=='dead' else '下落不明' if item['status_raw']=='missing' else '繁育中' if item['treatment']=='交配' else '出笼' if '带出' in item['treatment'] else '在笼'
        mice.append(item)
    by_tag=defaultdict(list)
    for m in mice:by_tag[tuple(m['key'])].append(m)
    for key,items in by_tag.items():
        if len(items)<2:continue
        alive=[m for m in items if m['status'] not in ('死亡','下落不明')]
        if len(alive)>1:blockers.append({'kind':'duplicate_living_tag','tag':items[0]['code'],'sources':[m['source'] for m in alive]})
        items.sort(key=lambda m:(m['status'] in ('死亡','下落不明'),m['dob'] or '',m['source']))
        for index,m in enumerate(items):
            original=m['code']
            if index:m['code']=f'{original}（{m["strain"].removesuffix("品系")}历史 {m["dob"] or "日期未知"}）'
            if alive and m['status']=='死亡':m['notes']='同号历史记录，错误归属待确认。\n'+m['notes']
            if m['status']=='死亡' and m['dob'] and any(x['dob'] and x['dob']<m['dob'] for x in items):m['notes']='重复耳标打错：本条出生日期较晚，正确耳标未知。\n'+m['notes']
    display=defaultdict(list)
    for m in mice:display[m['code']].append(m)
    for code,items in display.items():
        if len(items)<2:continue
        live=[m for m in items if m['status'] not in ('死亡','下落不明')]
        if len(live)>1:blockers.append({'kind':'duplicate_display_code','tag':code,'count':len(items)});continue
        items.sort(key=lambda m:(m['status'] in ('死亡','下落不明'),m['dob'] or '',m['strain']))
        for m in items[1:]:m['code']=f'{code}（{m["strain"].removesuffix("品系")}历史 {m["dob"] or "日期未知"}）';m['notes']='原鼠号：'+code+'。跨品系同号历史档案，按来源品系区分。\n'+m['notes']
    for r in excluded:
        match=next((m for m in mice if m['code']==r['code'] and m['strain']==r['strain']),None)
        if match:
            match['sources'].append(r['source'])
            match['notes']+='\n历史同号死亡记录按既有裁决保留、不另建个体：'+f'出生 {r["dob"] or "未知"}，性别 {r["gender"]}；{r["parents"]}；'+ '；'.join(f'{gene}={value}' for gene,value in r['genes'].items())
    litters={}
    for r in raw['litter_rows']:
        if r['role']!='primary' or r['status_raw']!='live':continue
        k=(r['strain'],r['cage_code'],r['dob'])
        if not r['dob'] or not r['cage_code']:blockers.append({'kind':'unlocated_live_litter','source':r['source']});continue
        if k in litters and litters[k]['count']!=r['count']:
            if r['count'] is None:litters[k]['sources'].append(r['source'])
            elif litters[k]['count'] is None:
                r['sources']+=litters[k]['sources'];litters[k]=r
            else:blockers.append({'kind':'litter_count_conflict','source':r['source'],'previous':litters[k]['source']})
        else:litters[k]=r
    reconcile_confirmed_litter_splits(litters, raw['litter_rows'], spec, blockers)
    return {**raw,'mice':mice,'current_litters':list(litters.values()),'excluded_history':excluded,'ambiguous_supporting':ambiguous,'blockers':blockers,'config':spec.get('config',{})}


def reconcile_confirmed_litter_splits(litters, rows, spec, blockers):
    """Close only explicitly confirmed whole-litter moves, retaining birth history.

    A shared birthday or a 'from cage' note alone cannot prove a complete move.
    The private import specification must supply each destination's count and sex.
    """
    for split in spec.get('confirmed_litter_splits', []):
        key = (split['strain'], split['source_cage'], split['birth_date'])
        source = litters.get(key)
        destinations = split.get('destinations', [])
        seen = {key}
        total = 0
        sexes = {'M': 0, 'F': 0}
        valid = source is not None and bool(destinations)
        for target in destinations:
            target_key = (key[0], target['cage_code'], key[2])
            row = litters.get(target_key)
            count = target.get('count')
            sex = target.get('gender')
            if (target_key in seen or row is None or type(count) is not int or count <= 0
                    or sex not in sexes or row['count'] != count or row['gender'] != sex
                    or (source and row.get('parents') != source.get('parents'))):
                valid = False
            seen.add(target_key)
            if type(count) is int and count > 0 and sex in sexes:
                total += count
                sexes[sex] += count
        if source and source['count'] is not None and source['count'] != total:
            valid = False
        if not valid:
            blockers.append({'kind': 'confirmed_litter_split_mismatch', 'source': key})
            continue
        note = '已核对整窝分出：' + '；'.join(
            f'{t["cage_code"]} {t["count"]}只（{t["gender"]}）' for t in destinations
        ) + '。原笼仅保留出生历史，不重复计入待处理幼鼠；实际分笼日期未提供。'
        for row in rows:
            if (row['strain'], row['cage_code'], row['dob']) == key and row['role'] == 'primary' and row['status_raw'] == 'live':
                row['count'] = total
                row['male_count'], row['female_count'] = sexes['M'], sexes['F']
                row['notes'] = '\n'.join(filter(None, [row.get('notes', ''), note]))
        del litters[key]


def build_plan(spec):
    plan=merge_records(parse_workbooks(spec),spec)
    summary={}
    for s in spec['sources']:
        strain=s['strain'];mice=[m for m in plan['mice'] if m['strain']==strain];litters=[l for l in plan['current_litters'] if l['strain']==strain]
        summary[strain]={'individuals':len(mice),'statuses':dict(Counter(m['status'] for m in mice)),
                         'current_litters':len(litters),'known_pups':sum(l['count'] or 0 for l in litters),'unknown_litters':sum(l['count'] is None for l in litters)}
    plan['summary']=summary
    return plan


def rebuild_database(plan, destination):
    """Write a new database only; never overwrite a production or existing file.

    The caller must set DATA_DIR to its isolated staging directory before imports.
    Authentication is intentionally absent: deployment retains its current account DB.
    """
    import os
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import Session
    from backend.app.database import Base, get_business_tables
    from backend.app.models.models import Mouse, Cage, Room, Strain, GenotypeRecord
    from backend.app.models.qiwulab import (MouseProfile, CageProfile, Litter, SourceArchive,
                                          LabConfig, MouseStatusEvent, Rack)
    from backend.app.models.breeding import BreedingCycle, BreedingLitter, BreedingLitterLink
    from backend.app.services.genotype_service import has_genotype_result
    from backend.app.services.mouse_records import normalize_kind
    target=Path(destination).resolve()
    if target.exists():raise ValueError('目标数据库已存在；请使用新的暂存目录')
    if plan['blockers']:raise ValueError('来源有待裁决冲突，禁止重建切换')
    target.parent.mkdir(parents=True,exist_ok=True)
    if Path(os.environ.get('DATA_DIR','')).resolve()!=target.parent:
        raise ValueError('DATA_DIR 必须指向隔离暂存目录')
    engine=create_engine('sqlite:///'+str(target))
    Base.metadata.create_all(engine,tables=get_business_tables())
    source_to_mouse={};cages={};cycles={};history={};mouse_by_source={}
    with Session(engine) as db, db.begin():
        for key,value in plan['config'].items():db.add(LabConfig(key=key,value=value))
        db.add(LabConfig(key='status-events-from-source-v1',value={'complete':True}))
        for key in ('initialized','rack-layout-9x8-v1','audited-colony','unknown-litters-from-current-notes-v1'):
            db.add(LabConfig(key=key,value=True))
        db.add(Room(name='饲养区',description='重建暂存配置；正式切换保留现有房间与笼架'))
        db.add(Room(name='观察区'))
        db.add_all([Rack(room='饲养区',name=n,rows=9,columns=8) for n in ('A 架','B 架')])
        for strain in plan['summary']:db.add(Strain(name=strain))
        active=[m for m in plan['mice'] if m['status'] not in ('死亡','下落不明','出笼')]
        for row in active+plan['current_litters']:
            code=row['cage_code']
            if code in cages:continue
            residents=[m for m in active if m['cage_code']==code]
            breeding=any(m['status']=='繁育中' for m in residents)
            occupants = residents + [l for l in plan['current_litters'] if l['cage_code']==code]
            sexes={m['gender'] for m in occupants if m['gender'] in ('M','F')}
            gender=next(iter(sexes)) if len(sexes)==1 else '混合'
            dates=sorted({m['mating_date'] for m in residents if m['mating_date']})
            births=sorted({l['dob'] for l in plan['current_litters'] if l['cage_code']==code})
            notes='\n'.join(dict.fromkeys(m['notes'] for m in residents if m['notes']))
            # Planning notes such as “HFD准备” are not evidence of current feeding.
            highfat=any(re.search(r'HFD|高脂',m['treatment'],re.I) and not re.search(r'预备|准备|计划|停止|结束',m['treatment']) for m in residents)
            cage=Cage(cage_code=code,room='饲养区',strain=row['strain'],gender=gender,
                      mating_date=dates[-1] if dates else None,litter_birth_dates=births,
                      litter_birth_date=births[-1] if births else None,notes='')
            db.add(cage);db.flush();cages[code]=cage
            db.add(CageProfile(cage_id=cage.id,kind='繁育笼' if breeding else '同性笼',treatment='高脂喂养' if highfat else ''))
        for index,row in enumerate(plan['mice'],1):
            genes=row['genes'];names=plan['config'].get('settings',{}).get('strain_genes',{}).get(row['strain'],list(genes))
            gts=[genes.get(g,'') for g in names]+['','']
            mouse=Mouse(mouse_code=row['code'],strain=row['strain'],gender=row['gender'],dob=row['dob'],
                        parents=row['parents'],status=row['status'],notes=row['notes'],genotype_1=gts[0],genotype_2=gts[1],
                        cage_id=cages[row['cage_code']].id if row['status'] not in ('死亡','下落不明','出笼') else None,
                        source_room='饲养区')
            db.add(mouse);db.flush()
            team=plan['config'].get('strain-managers',{}).get(row['strain'],[])
            db.add(MouseProfile(mouse_id=mouse.id,responsible=team[0] if team else '',generation=row['generation'],gene_results=genes))
            for source in row['sources']:source_to_mouse[source]=mouse.id;mouse_by_source[source]=mouse
            if has_genotype_result(*(gts[:3])):
                db.add(GenotypeRecord(mouse_id=mouse.id,mouse_code=mouse.mouse_code,strain=mouse.strain,dob=mouse.dob,
                                     gender=mouse.gender,parents=mouse.parents,entry_order=index,genotype_1=gts[0],genotype_2=gts[1],
                                     genotype_3=gts[2] if len(gts)>2 else '',op_record='来源表格',
                                     notes=json.dumps({'genes':genes},ensure_ascii=False)))
        events=set()
        for row in plan['records']:
            mouse_id=source_to_mouse.get(row['source']);kind=normalize_kind(row['treatment'])
            key=(mouse_id,kind,row['treatment_at'])
            if mouse_id and kind and key not in events:
                events.add(key);db.add(MouseStatusEvent(mouse_id=mouse_id,kind=kind,on_date=row['treatment_at'],source='import',author='来源表格',note=''))
        for result in plan.get('reference_genotypes',[]):
            matches=[row for row in plan['mice'] if row['strain']==result['strain'] and tuple(row['key'])==ear_key(result['code'],result['strain'])]
            if len(matches)!=1:continue
            mouse=mouse_by_source[matches[0]['source']];source_to_mouse[result['source']]=mouse.id
            values=list(result['genes'].values())+['','','']
            db.add(GenotypeRecord(mouse_id=mouse.id,mouse_code=mouse.mouse_code,strain=mouse.strain,dob=mouse.dob,gender=mouse.gender,
                                 parents=mouse.parents,genotype_1=values[0],genotype_2=values[1],genotype_3=values[2],
                                 op_record='来源表格重新鉴定（主表优先）',notes=json.dumps({'genes':result['genes'],'previous_genes':result['previous_genes']},ensure_ascii=False)))
        for archive in plan['archives']:
            db.add(SourceArchive(**archive,mouse_id=source_to_mouse.get(archive['source_key'])))

        def get_cycle(strain,code,date,source=None):
            # Missing mating dates must not combine unrelated old breeding generations.
            key=(strain,code,date,source if date is None else None)
            if key not in cycles:
                cage=cages.get(code)
                cycle=BreedingCycle(strain=strain,cage_id=cage.id if cage else None,mating_date=date,parents=[],
                                    notes='' if cage else f'历史笼位：{code}',source_refs=[])
                db.add(cycle);db.flush();cycles[key]=cycle
            return cycles[key]

        for row in plan['records']:
            if not row['litters'] and not row['mating_date']:continue
            mouse=mouse_by_source.get(row['source'])
            if not mouse:continue
            cycle=get_cycle(row['strain'],row['cage_code'],row['mating_date'],str(mouse.id))
            if not any(p['mouse_id']==mouse.id for p in cycle.parents):
                cycle.parents=cycle.parents+[{'mouse_id':mouse.id,'mouse_code':mouse.mouse_code,
                                              'role':'father' if mouse.gender=='M' else 'mother' if mouse.gender=='F' else 'unknown'}]
            cycle.source_refs=list(dict.fromkeys(cycle.source_refs+[row['source']]))
            for value in row['litters']:
                key=(cycle.id,value['label'],value['birth_date'],value['raw_text'])
                if key in history:
                    existing=history[key];existing.source_refs=list(dict.fromkeys(existing.source_refs+[row['source']]))
                    continue
                litter=BreedingLitter(cycle_id=cycle.id,label=value['label'],birth_date=value['birth_date'],
                                     total_count=value['total_count'],male_count=value['male_count'],female_count=value['female_count'],
                                     raw_text=value['raw_text'],state=value['state'],notes=value['notes'],source_refs=[row['source']])
                db.add(litter);db.flush();history[key]=litter
        # Every historical untagged row remains a history record, never a pending task.
        current_sources={s for row in plan['current_litters'] for s in row['sources']}
        for row in plan['litter_rows']:
            if row['source'] in current_sources:continue
            cycle=get_cycle(row['strain'],row['cage_code'],None,'source:'+row['source'])
            db.add(BreedingLitter(cycle_id=cycle.id,label='',birth_date=row['dob'],total_count=row['count'],
                                 male_count=row.get('male_count'),female_count=row.get('female_count'),
                                 state='lost' if row['status_raw']=='dead' else 'historical',raw_text=row['code'],notes=row['notes'],source_refs=row['sources']))
        for row in plan['current_litters']:
            cage=cages[row['cage_code']]
            operational=Litter(cage_id=cage.id,birth_date=row['dob'],count=row['count'] or 0,quantity_unknown=row['count'] is None,
                               strain=row['strain'],parents=row['parents'],generation=row['generation'],notes=row['notes'])
            db.add(operational);db.flush()
            candidates=[c for c in cycles.values() if c.strain==row['strain'] and c.cage_id==cage.id and (not c.mating_date or c.mating_date<=row['dob'])]
            dated=[c for c in candidates if c.mating_date]
            cycle=max(dated,key=lambda c:c.mating_date) if dated else get_cycle(row['strain'],row['cage_code'],cage.mating_date,'current')
            if not cycle.parents:
                cycle.parents=[{'mouse_id':m.id,'mouse_code':m.mouse_code,'role':'father' if m.gender=='M' else 'mother' if m.gender=='F' else 'unknown'}
                               for m in db.query(Mouse).filter(Mouse.cage_id==cage.id,Mouse.status=='繁育中')]
            matches=[l for l in history.values() if l.cycle_id==cycle.id and l.birth_date==row['dob'] and l.state!='lost']
            litter=matches[0] if matches else BreedingLitter(cycle_id=cycle.id,label='',birth_date=row['dob'],raw_text=row['code'],notes=row['notes'],source_refs=row['sources'])
            litter.state='current';litter.total_count=row['count']
            if litter not in db:db.add(litter)
            db.flush();db.add(BreedingLitterLink(breeding_litter_id=litter.id,litter_id=operational.id))
    with engine.connect() as connection:
        integrity=connection.execute(text('PRAGMA integrity_check')).scalar()
        foreign_keys=connection.execute(text('PRAGMA foreign_key_check')).fetchall()
        if integrity!='ok' or foreign_keys:raise ValueError('重建完整性检查失败')
        counts={table.name:connection.execute(text(f'SELECT COUNT(*) FROM "{table.name}"')).scalar() for table in get_business_tables()}
        if counts['mice']!=len(plan['mice']) or counts['qiwulab_litters']!=len(plan['current_litters']):raise ValueError('重建对账失败')
    engine.dispose()
    manifest={'format':1,'database':target.name,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
              'sources':plan['sources'],'sheets':plan['sheet_summary'],'summary':plan['summary'],'counts':counts,
              'blockers':plan['blockers'],'warnings':plan['warnings'],'accounts':'preserve-existing-on-deployment'}
    (target.parent/'rebuild-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    return manifest
