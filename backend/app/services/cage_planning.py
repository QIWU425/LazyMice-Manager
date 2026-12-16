"""Read-only housing hints derived from the day's outstanding instructions."""
from collections import defaultdict

from backend.app.models.models import Cage, Mouse
from backend.app.models.qiwulab import Litter, WorkPlan

SECTION_ORDER = {'takeout': 0, 'tail': 1, 'cull': 2, 'split': 3, 'custom': 4, 'feedback': 5}


def _item_section(item):
    if item['kind'] == 'cull' and item.get('cull_mode') == '带出':
        return 'takeout'
    return item['kind']


def _item_group_key(item):
    """Match work_display_groups grouping so merged items share the final clearance hint."""
    if item.get('mouse_codes') and not item.get('litter_id'):
        kind = item['kind']
        op = {'cull': item.get('cull_mode', '淘汰'), 'split': item.get('target_cage_id')}.get(kind)
        return (item.get('cage_id'), item.get('strain'), kind, op)
    return (item['key'],)


def add_clearance_hints(db, plan, views):
    # Use cage identities, never reusable labels. Execution order follows the rendered
    # sections: takeout -> tail -> cull -> split -> custom -> feedback.
    scopes = {v['strain'] for v in views}
    entries = []
    for plan_idx, other in enumerate(
        db.query(WorkPlan).filter_by(scheduled_on=plan.scheduled_on).order_by(WorkPlan.id)
    ):
        status = other.status_data or {}
        if status.get('deleted_at') or status.get('execution_closed'):
            continue
        if not status.get('execution_review') and (status.get('processing') or {}).get('at'):
            continue
        for item_idx, item in enumerate(other.items):
            if item.get('strain') in scopes and not item.get('result'):
                entries.append((plan_idx, item_idx, item))

    # Track all departure instructions per source cage (takeout, cull, split out).
    departures = defaultdict(list)
    arrivals = defaultdict(list)
    first_group = {}
    plan_idx_for_key = {i['key']: p for p, _, i in entries}
    for plan_idx, item_idx, item in entries:
        if item['kind'] == 'split':
            # Numbered rows merge at the first occurrence in rendered instructions.
            pos = first_group.setdefault((plan_idx, _item_group_key(item)), item_idx)
            arrivals[item.get('target_cage_id')].append((plan_idx, pos))
    cull_mouse_ids = defaultdict(set)
    split_mouse_ids = defaultdict(set)
    for plan_idx, item_idx, item in entries:
        cage_id = item.get('cage_id')
        if not cage_id:
            continue
        if item['kind'] == 'cull':
            departures[cage_id].append((plan_idx, item_idx, item))
            cull_mouse_ids[cage_id].update(item.get('mouse_ids', []))
        elif item['kind'] == 'split':
            departures[cage_id].append((plan_idx, item_idx, item))
            split_mouse_ids[cage_id].update(item.get('mouse_ids', []))

    cleared = {}
    for cage_id, raw_items in departures.items():
        cage = db.get(Cage, cage_id)
        if not cage or cage.strain not in scopes:
            continue
        occupants = {
            m.id for m in db.query(Mouse).filter_by(cage_id=cage_id)
            if m.status not in ('死亡', '下落不明', '出笼')
        }
        # Even an excluded-from-tail litter occupies the cage. Unknown quantities
        # cannot establish clearance; sex-specific litter actions may leave pups.
        litters = [
            l for l in db.query(Litter).filter_by(cage_id=cage_id)
            if l.quantity_unknown or l.count > l.tagged_count
        ]
        if not occupants and not litters:
            continue

        # If the exact same mouse is scheduled for both cull/takeout and split, its outcome is ambiguous.
        conflicted_mice = cull_mouse_ids[cage_id] & split_mouse_ids[cage_id]

        # Sort by rendered section order so we know which cause is the LAST one that empties the cage.
        ordered = sorted(
            raw_items,
            key=lambda entry: (SECTION_ORDER.get(_item_section(entry[2]), 99), entry[0], entry[1]),
        )

        removed = set()
        removed_litters = set()
        contributors = []
        for _, _, item in ordered:
            ids = set(item.get('mouse_ids', []))
            if item.get('strain') != cage.strain or not ids <= occupants or ids & conflicted_mice:
                continue
            litter_id = item.get('litter_id')
            if litter_id:
                litter = next((l for l in litters if l.id == litter_id), None)
                if not litter or litter.quantity_unknown or item.get('gender') != '未知':
                    continue
                removed_litters.add(litter_id)
            if ids or litter_id:
                removed.update(ids)
                contributors.append(item)

        if contributors and occupants <= removed and all(l.id in removed_litters for l in litters):
            # Cull/takeout always precede splits. Within the split section, an
            # earlier arrival (or indeterminate order across plans) prevents clearance.
            outgoing = [(p, first_group[(p, _item_group_key(i))]) for p, _, i in raw_items
                        if i['kind'] == 'split' and i in contributors]
            if outgoing and arrivals[cage_id] and any(
                pi != po or ai <= ao for pi, ai in arrivals[cage_id] for po, ao in outgoing
            ):
                continue
            if outgoing:
                contributors.sort(key=lambda i: first_group.get(
                    (plan_idx_for_key[i['key']], _item_group_key(i)), -1))
            last_item = contributors[-1]
            last_group = _item_group_key(last_item)
            last_keys = {it['key'] for it in contributors if _item_group_key(it) == last_group}
            sections_used = {_item_section(it) for it in contributors}
            cleared[cage_id] = {
                'code': cage.cage_code,
                'last_keys': last_keys,
                'total_contributors': len(contributors),
                'sections': sections_used,
                'last_section': _item_section(last_item),
            }

    section_label = {'takeout': '带出', 'cull': '淘汰', 'split': '分笼'}
    for view in views:
        if view.get('result'):
            continue
        hints = []
        cid = view.get('cage_id')
        if view['kind'] in ('cull', 'split') and cid in cleared:
            info = cleared[cid]
            if view['key'] in info['last_keys']:
                if info['total_contributors'] > 1 and len(info['sections']) == 1 and info['last_section'] == 'cull':
                    prefix = '完成本笼全部淘汰项目后'
                elif info['total_contributors'] > 1:
                    prefix = '完成本笼全部清空项目后'
                else:
                    prefix = f"{section_label.get(info['last_section'], '处理')}后"
                hints.append(f"{prefix}，{info['code']} 本笼清空（预计，请现场核对）")
        if view['kind'] == 'split' and view.get('target_cage_id') in cleared:
            info = cleared[view['target_cage_id']]
            cause = '淘汰' if info['sections'] == {'cull'} else '清空'
            hints.append(f"{info['code']} 本笼经前述{cause}步骤清空后，可放入本笼，开始新一轮使用；请先完成前置步骤并现场确认清空")
        if hints:
            hint = '；'.join(hints)
            view['clearance_hint'] = hint
            view['action'] += '；' + hint
            view['instruction'] = f'【{view["location"]}】' + view['action'] + ''.join('；' + n for n in view['notes'])
