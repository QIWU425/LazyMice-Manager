"""Excel-style filter values for the QiWuLab mouse table."""
import re


SCALAR_COLUMNS = frozenset({'mouse_code','strain','gender','dob','age_days','age_weeks','generation',
                            'room','status','responsible','parents','purpose','mating_date'})
SPECIAL_COLUMNS = frozenset({'current_status','cage_code','breeding_litters','notes'})
OPTION_PAGE = 60


def valid_column(key):
    return key in SCALAR_COLUMNS or key in SPECIAL_COLUMNS or key.startswith('gene:') and 0 < len(key[5:]) <= 128


def gene_value(row, gene, configured):
    results = row.get('gene_results') or {}
    value = results.get(gene)
    if value not in (None,''):
        return value
    # Once explicit named gene_results exist (e.g. after a strain transfer), never borrow
    # positional legacy genotype_1/genotype_2 from another strain's gene order.
    if any(v not in (None,'') for v in results.values()):
        return None
    names = configured.get(row['strain']) or ['基因1','基因2']
    return next((row[f'genotype_{i}'] for i,name in enumerate(names[:2],1) if name == gene), None)


def gene_columns(rows, configured, strain):
    strains = [strain] if strain else dict.fromkeys(row['strain'] for row in rows)
    names = dict.fromkeys(name for s in strains for name in configured.get(s, ()))
    for row in rows:
        names.update(dict.fromkeys(row.get('gene_results') or {}))
        if not configured.get(row['strain']):
            for i in (1,2):
                if row[f'genotype_{i}']:
                    names[f'基因{i}'] = None
    return [name for name in names if name] or ['基因1','基因2']


def litter_text(litter):
    if litter['male_count'] is not None and litter['female_count'] is not None:
        count = f'{litter["male_count"]}M{litter["female_count"]}F'
    else:
        count = f'{litter["total_count"] if litter["total_count"] is not None else "若干"}只'
    return f'{litter["label"]} {litter["birth_date"] or ""} ({count})'.strip()


def note_texts(row):
    latest = (row.get('latest_note') or {}).get('text')
    events = row.get('parent_retirements') or []
    primary = next((event for event in events if event['label'] == '去雄'), events[0] if events else None)
    return [text for text in (latest, primary['summary'] if primary and row['cage_id'] else None) if text]


def column_values(row, key, configured):
    if key == 'current_status':
        values = [(row.get('current_status') or {}).get('kind')]
        if row['tail_pending']:
            values.append('待剪尾')
    elif key == 'cage_code':
        values = [row['cage_id']]
    elif key == 'gender':
        values = [row['gender'] if row['gender'] in ('M','F') else '未知']
    elif key == 'breeding_litters':
        values = [litter_text(litter) for litter in row['breeding_litters']]
    elif key == 'notes':
        values = note_texts(row)
    elif key.startswith('gene:'):
        values = [gene_value(row,key[5:],configured)]
    else:
        values = [row[key]]
    return dict.fromkeys(str(value) if value not in (None,'') else None for value in values or [None])


def filter_rows(rows, selected, configured):
    filters = [(key,set(values)) for key,values in selected.items() if values]
    return [row for row in rows if all(values.intersection(column_values(row,key,configured)) for key,values in filters)]


def option_label(row, key, value, people):
    if value is None:
        return {'current_status':'未设置状态','responsible':'未分配','cage_code':'未入笼'}.get(key,'（空白）')
    if key == 'cage_code':
        base = ' · '.join(part for part in (row['room'],row['cage_code']) if part)
        cage_type = row.get('cage_type_label') or ''
        return f'{base}（{cage_type}）' if base and cage_type else base
    if key == 'gender':
        return {'M':'雄鼠','F':'雌鼠'}.get(value,value)
    if key == 'responsible':
        return people.get(value,value)
    return value


def column_options(rows, key, configured, people, search, offset, selected, desc=False):
    found = {}
    for row in rows:
        for value in column_values(row,key,configured):
            if value not in found:
                found[value] = {'value':value,'label':option_label(row,key,value,people),'count':0}
            found[value]['count'] += 1
    term = search.strip().casefold()
    choices = [entry for entry in found.values() if term in entry['label'].casefold()]
    def order(entry):
        parts = re.split(r'([0-9]+)',entry['label'].casefold())
        for i in range(1,len(parts),2):
            digits = parts[i].lstrip('0')
            parts[i] = (len(digits),digits)
        return parts
    non_null = [e for e in choices if e['value'] is not None]
    nulls = [e for e in choices if e['value'] is None]
    non_null.sort(key=order, reverse=desc)
    choices = non_null + nulls
    return {'options':choices[offset:offset+OPTION_PAGE],
            'next_offset':offset+OPTION_PAGE if offset+OPTION_PAGE < len(choices) else None,
            'selected_options':[found[value] for value in selected if value in found] if not offset and not term else []}
