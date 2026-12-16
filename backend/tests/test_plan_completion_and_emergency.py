import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from backend.app.database import Base, get_db
from backend.app.auth_database import get_auth_db
from backend.app.auth import create_access_token
from backend.app.models.models import User, Mouse, Cage
from backend.app.models.qiwulab import (LabConfig, CageProfile, Litter, MouseStatusEvent, ColonyNote, Rack,
                                      EarReservation, WorkPlan, MouseProfile)
from backend.app.models.breeding import BreedingCycle, BreedingLitter, BreedingLitterLink
from backend.app.routers import qiwulab, colony, workplans, home, emergency

TODAY = qiwulab.today().isoformat()


class Base_(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = create_engine(f'sqlite:///{Path(self.temp.name) / "t.db"}', connect_args={'check_same_thread': False})
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        with self.sessions() as db:
            db.add_all([User(username='mentor', role='researcher', is_active=True, hashed_password='x'),
                        User(username='other', role='researcher', is_active=True, hashed_password='x'),
                        User(username='reader', role='guest', is_active=True, hashed_password='x')])
            db.add_all([Cage(id=1, cage_code='309-1', room='饲养区', strain='309', gender='M/F'),
                        Cage(id=2, cage_code='309-2', room='饲养区', strain='309'),
                        Cage(id=3, cage_code='309-3', room='饲养区', strain='309'),
                        Cage(id=4, cage_code='OT-1', room='饲养区', strain='OT')])
            db.add_all([Mouse(id=1, mouse_code='I100', strain='309', cage_id=1, status='繁育中', gender='M', dob='2026-03-01'),
                        Mouse(id=2, mouse_code='I101', strain='309', cage_id=1, status='繁育中', gender='F', dob='2026-03-01'),
                        Mouse(id=3, mouse_code='I200', strain='309', cage_id=2, status='在笼', gender='F', dob='2026-08-01'),
                        Mouse(id=4, mouse_code='I201', strain='309', cage_id=2, status='在笼', gender='F', dob='2026-08-01'),
                        Mouse(id=5, mouse_code='T1', strain='OT', cage_id=4, status='在笼', gender='M', dob='2026-08-01')])
            db.commit()
            qiwulab.initialize_qiwulab(db)
            db.add(LabConfig(key='strain-managers', value={'309': ['mentor'], 'OT': ['other']}))
            db.get(CageProfile, 1).kind = '繁育笼'
            rack = db.query(Rack).filter_by(name='A 架').one()
            db.get(CageProfile, 1).rack_id, db.get(CageProfile, 1).position = rack.id, 0
            db.add_all([Litter(id=1, cage_id=1, birth_date='2026-10-20', strain='309', count=5),
                        Litter(id=2, cage_id=1, birth_date='2026-11-10', strain='309', count=0, quantity_unknown=True)])
            db.commit()
        app = FastAPI()
        for r in (qiwulab.router, colony.router, workplans.router, home.router, emergency.router):
            app.include_router(r)

        def session():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = session
        app.dependency_overrides[get_auth_db] = session
        self.patches = [patch.object(workplans, 'DATA_DIR', self.temp.name)]
        for p in self.patches: p.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        for p in self.patches: p.stop()
        self.engine.dispose(); self.temp.cleanup()

    def call(self, method, path, user='mentor', **kw):
        return getattr(self.client, method)('/api/qiwulab/' + path, headers={'Authorization': 'Bearer ' + create_access_token({'sub': user})}, **kw)

    def plan(self):
        r = self.call('post', 'work-plans', json={'scheduled_on': TODAY, 'strains': ['309']})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def add(self, plan, **item):
        r = self.call('post', f'work-plans/{plan["id"]}/items', json={'version': plan['version'], **{'cage_id': 1, **item}})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def complete(self, plan, kind, **data):
        # The feedback form sends the selected rows as they appeared when loaded.
        if kind == 'feedback':
            with self.sessions() as db:
                for row in [*data.get('moves', []), *data.get('deaths', [])]:
                    if 'expected' not in row and (mouse := db.get(Mouse, row['mouse_id'])):
                        row['expected'] = workplans.mouse_snapshot(mouse)
                for row in data.get('litter_counts', []):
                    if 'expected' not in row and (litter := db.get(Litter, row['litter_id'])):
                        row['expected'] = workplans.litter_snapshot(litter)
        key = next(i['key'] for i in plan['items'] if i['kind'] == kind)
        return self.call('post', f'work-plans/{plan["id"]}/items/{key}/complete',
                         json={'version': plan['version'], 'state': 'done', 'on_date': TODAY, **data})


class PlanCompletionTests(Base_):
    def test_litter_split_checks_sex_and_invalidates_other_plan(self):
        split = self.add(self.plan(), kind='split', litter_id=1, target_cage_id=2, gender='F')
        cull = self.add(self.plan(), kind='cull', litter_id=1)
        for sex, n, status in [('M', 1, 422), ('F', 6, 409), ('F', 2, 200)]:
            result = self.complete(split, 'split', parts=[{'gender': sex, 'count': n, 'target_cage_id': 2}])
            self.assertEqual(result.status_code, status, result.text)
        stale = self.complete(cull, 'cull', parts=[{'gender': 'F', 'count': 1}])
        self.assertEqual(stale.status_code, 409, stale.text)
        with self.sessions() as db:
            self.assertEqual(db.get(Litter, 1).count, 3)

    def test_feedback_duplicate_moves_and_stale_quantity_rollback(self):
        p = self.add(self.plan(), kind='feedback', text='反馈')
        move = {'mouse_id': 3, 'target_cage_id': 3}
        duplicate = self.complete(p, 'feedback', moves=[move, dict(move)])
        self.assertEqual(duplicate.status_code, 422, duplicate.text)
        with self.sessions() as db:
            litter = db.get(Litter, 1)
            expected = workplans.litter_snapshot(litter)
            litter.count = 4
            db.commit()
        stale = self.complete(p, 'feedback', moves=[move], deaths=[{'mouse_id': 4, 'reason': '死亡', 'on_date': TODAY}],
                              litter_counts=[{'litter_id': 1, 'remaining': 2, 'expected': expected}])
        self.assertEqual(stale.status_code, 409, stale.text)
        with self.sessions() as db:
            self.assertEqual(db.get(Mouse, 3).cage_id, 2)
            self.assertEqual(db.get(Mouse, 4).status, '在笼')
            self.assertEqual(db.get(Litter, 1).count, 4)

    def test_numbered_cull_rechecks_code_and_legacy_closure(self):
        p = self.add(self.plan(), kind='cull', cage_id=2, mouse_ids=[3])
        with self.sessions() as db:
            db.get(Mouse, 3).mouse_code = 'I555'
            db.commit()
        self.assertEqual(self.complete(p, 'cull').status_code, 409)
        with self.sessions() as db:
            db.get(Mouse, 3).mouse_code = 'I200'
            db.get(WorkPlan, p['id']).status_data = {'processing': {'at': TODAY}}
            db.commit()
        self.assertEqual(self.complete(p, 'cull').status_code, 409)
        with self.sessions() as db:
            self.assertEqual(db.get(Mouse, 3).status, '在笼')

    def test_repeated_birth_feedback_rejected_without_second_litter(self):
        birth = {'cage_id': 1, 'birth_date': TODAY, 'count': 3}
        p = self.add(self.plan(), kind='feedback', text='反馈')
        r = self.complete(p, 'feedback', births=[birth, birth])
        self.assertEqual(r.status_code, 409, r.text)
        with self.sessions() as db:
            self.assertEqual(db.query(Litter).filter_by(cage_id=1, birth_date=TODAY).count(), 0)

    def test_archived_open_tail_still_reserves_and_syncs(self):
        p = self.add(self.plan(), kind='tail', litter_id=1, prefix='I')
        result = self.call('post', f'work-plans/{p["id"]}/archive', json={'version': p['version']})
        self.assertEqual(result.status_code, 200, result.text)
        archived = result.json()
        other = self.plan()
        duplicate = self.call('post', f'work-plans/{other["id"]}/items', json={
            'version': other['version'], 'cage_id': 1, 'kind': 'tail', 'litter_id': 1, 'prefix': 'I'})
        self.assertEqual(duplicate.status_code, 409, duplicate.text)
        updated = self.call('put', 'litters/1/quantity', json={'count': 4, 'expected_count': 5, 'expected_tagged_count': 0})
        self.assertEqual(updated.status_code, 200, updated.text)
        refreshed = self.call('get', f'work-plans/{p["id"]}').json()
        self.assertGreater(refreshed['version'], archived['version'])
        self.assertEqual(refreshed['items'][0]['count'], 4)
        result = self.complete(refreshed, 'tail', parts=[{'gender': 'M', 'count': 1, 'codes': ['I600']}])
        self.assertEqual(result.status_code, 200, result.text)
        with self.sessions() as db:
            self.assertEqual(db.get(Litter, 1).count, 4)

    def test_completed_or_withdrawn_actions_are_not_exported_again(self):
        from backend.app.routers import duty
        self.client.app.include_router(duty.router)
        p = self.add(self.plan(), kind='cull', cage_id=2, mouse_ids=[3])
        p = self.add(p, kind='custom', cage_id=2, text='另外检查')
        self.assertIn('I200', p['markdown'])
        r = self.complete(p, 'cull')
        self.assertEqual(r.status_code, 200, r.text)
        p = r.json()
        self.assertEqual(p['progress']['recorded'], 1)
        self.assertNotIn('I200', p['markdown'])
        self.assertIn('另外检查', p['markdown'])
        r = self.call('get', f'duty/{TODAY}/plan')
        self.assertEqual(r.status_code, 200, r.text)
        md = r.json()['buildings'][0]['markdown']
        self.assertNotIn('I200', md)
        self.assertIn('另外检查', md)
        r = self.complete(p, 'custom', state='not_done', note='暂缓')
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn('另外检查', r.json()['markdown'])

    def test_backdated_birth_uses_previous_sire_and_cannot_be_registered_twice(self):
        with self.sessions() as db:
            old = db.get(Mouse, 1)
            old.cage_id, old.status = 2, '在笼'
            db.add(Mouse(id=6, mouse_code='I300', strain='309', cage_id=1, status='繁育中', gender='M', dob='2026-03-01'))
            mother = {'mouse_id': 2, 'mouse_code': 'I101', 'role': 'mother'}
            db.add(BreedingCycle(id=1, strain='309', cage_id=1, mating_date='2026-05-01', parents=[
                {'mouse_id': 1, 'mouse_code': 'I100', 'role': 'father', 'removed_on': '2026-08-01', 'removed_cage_id': 1}, mother]))
            db.add(BreedingCycle(id=2, strain='309', cage_id=1, mating_date='2026-08-05', parents=[
                {'mouse_id': 6, 'mouse_code': 'I300', 'role': 'father'}, mother]))
            db.add(LabConfig(key='breeding-cycle-meta:1', value={'closed_on': '2026-08-05'}))
            db.commit()
        birth = {'birth_date': '2026-07-10', 'cage_id': 1, 'count': 3}
        preview = self.call('get', 'cages/1/litter-defaults', params={'birth_date': birth['birth_date']}).json()
        self.assertEqual(preview['cycle_id'], 1)
        self.assertIn('I100', preview['parents'])
        with self.sessions() as db:
            db.get(BreedingCycle, 1).version += 1
            db.commit()
        stale = self.call('post', 'litters', json={**birth, 'strain': '309', 'expected_pair': preview['expected_pair']})
        self.assertEqual(stale.status_code, 409, stale.text)
        direct = self.call('post', 'litters', json={**birth, 'strain': '309'})
        self.assertEqual(direct.status_code, 200, direct.text)
        p = self.add(self.plan(), kind='feedback', text='新生')
        second = self.complete(p, 'feedback', births=[birth])
        self.assertEqual(second.status_code, 409, second.text)
        with self.sessions() as db:
            self.assertEqual(db.query(BreedingLitter).one().cycle_id, 1)
            self.assertEqual(db.query(Litter).filter_by(cage_id=1, birth_date=birth['birth_date']).count(), 1)

    def test_editing_history_after_partial_split_and_confirming_loss(self):
        from backend.app.routers import breeding
        self.client.app.include_router(breeding.router)
        with self.sessions() as db:
            db.add(BreedingCycle(id=1, strain='309', cage_id=1, mating_date='2026-07-01'))
            db.add(BreedingLitter(id=1, cycle_id=1, label='L1', state='current', total_count=5,
                                  birth_date='2026-10-20', male_count=1, female_count=1))
            db.add(BreedingLitterLink(breeding_litter_id=1, litter_id=1))
            db.commit()
        plan = self.add(self.plan(), kind='split', litter_id=1, target_cage_id=2)
        result = self.complete(plan, 'split', parts=[{'gender': 'F', 'count': 2, 'target_cage_id': 2}])
        self.assertEqual(result.status_code, 200, result.text)
        with self.sessions() as db:
            history = db.get(BreedingLitter, 1)
            self.assertEqual(history.total_count, 5)
            version = history.version
        payload = {'version': version, 'label': 'L1', 'state': 'current', 'total_count': 5, 'male_count': 1,
                   'female_count': 1, 'birth_date': '2026-10-20', 'notes': '补记历史'}
        saved = self.call('put', 'breeding/litters/1', json=payload)
        self.assertEqual(saved.status_code, 200, saved.text)
        with self.sessions() as db:
            self.assertEqual(db.get(Litter, 1).count, 3)
        payload.update(version=saved.json()['version'], state='lost')
        self.assertEqual(self.call('put', 'breeding/litters/1', json=payload).status_code, 409)
        lost = self.call('put', 'breeding/litters/1', json={**payload, 'confirm_loss': True})
        self.assertEqual(lost.status_code, 200, lost.text)
        with self.sessions() as db:
            self.assertEqual(db.get(Litter, 1).count, 0)
            self.assertEqual(db.get(BreedingLitter, 1).state, 'lost')

    def test_transferred_parent_leaves_breeding_but_keeps_diet_event(self):
        with self.sessions() as db:
            db.add(BreedingCycle(id=1, strain='309', cage_id=1, mating_date='2026-07-01', parents=[
                {'mouse_id': 1, 'mouse_code': 'I100', 'role': 'father'},
                {'mouse_id': 2, 'mouse_code': 'I101', 'role': 'mother'}]))
            db.add(MouseStatusEvent(mouse_id=1, kind='HFD', on_date=TODAY, source='manual', author='mentor'))
            db.commit()
            mouse = db.get(Mouse, 1)
            expected = {'1': {'cage_id': 1, 'updated_at': mouse.updated_at.isoformat() if mouse.updated_at else ''}}
        requested = self.call('post', 'strain-transfers', 'other', json={
            'source_strain': '309', 'target_strain': 'OT', 'mouse_ids': [1],
            'target_cage_id': 4, 'expected_sources': expected, 'reason': '接收亲本'})
        self.assertEqual(requested.status_code, 200, requested.text)
        r = self.call('post', f'strain-transfers/{requested.json()["id"]}/decision', json={'action': 'approve', 'note': '确认'})
        self.assertEqual(r.status_code, 200, r.text)
        with self.sessions() as db:
            self.assertEqual(db.get(Mouse, 1).status, '在笼')
            self.assertEqual(db.get(BreedingCycle, 1).parents[0]['removed_on'], TODAY)
            self.assertEqual(workplans.mouse_records.current_statuses(db, [1])[1].kind, 'HFD')

    def test_original_strain_can_annotate_transferred_parent_without_reassigning(self):
        from backend.app.routers import breeding
        self.client.app.include_router(breeding.router)
        father = {'mouse_id': 1, 'mouse_code': 'I100', 'role': 'father', 'removed_on': '2026-09-01', 'removal_note': '移交'}
        with self.sessions() as db:
            mouse = db.get(Mouse, 1)
            mouse.strain, mouse.status, mouse.cage_id = 'OT', '在笼', 4
            db.add(BreedingCycle(id=1, strain='309', cage_id=1, mating_date='2026-07-01', parents=[father]))
            db.commit()
        visible = self.call('get', 'breeding/cycles', 'other', params={'mouse_id': 1}).json()['items']
        self.assertEqual([row['id'] for row in visible], [1])
        body = {'strain': '309', 'cage_id': 1, 'mating_date': '2026-07-01', 'parents': [father], 'notes': '说明', 'version': 1}
        self.assertEqual(self.call('put', 'breeding/cycles/1', 'other', json=body).status_code, 403)
        updated = self.call('put', 'breeding/cycles/1', json=body)
        self.assertEqual(updated.status_code, 200, updated.text)
        body['version'] = updated.json()['version']
        father['mouse_code'] = 'I123'
        self.assertEqual(self.call('put', 'breeding/cycles/1', json=body).status_code, 422)

    def test_completion_rejects_historical_alias_and_numeric_duplicate_tags(self):
        with self.sessions() as db:
            db.add(Mouse(mouse_code='I00300（历史）',strain='OT',status='死亡'));db.commit()
        p=self.add(self.plan(),kind='tail',litter_id=1,prefix='I')
        result=self.complete(p,'tail',parts=[{'gender':'M','count':1,'codes':['I300']}])
        self.assertEqual(result.status_code,409,result.text)
        result=self.complete(p,'tail',parts=[{'gender':'M','count':2,'codes':['I999','I0999']}])
        self.assertEqual(result.status_code,422,result.text)
        with self.sessions() as db:self.assertEqual(db.get(Litter,1).tagged_count,0)

    def test_completion_warns_about_another_plans_suggestion_but_preserves_the_actual_tag(self):
        with self.sessions() as db:
            db.get(Litter,2).birth_date='2026-10-15';db.commit()
        first=self.add(self.plan(),kind='tail',litter_id=1,prefix='I')
        second=self.add(self.plan(),kind='tail',litter_id=2,prefix='I')
        with self.sessions() as db:
            reservation=db.query(EarReservation).filter_by(plan_id=second['id']).one()
            code=f'I{reservation.first}'
        result=self.complete(first,'tail',parts=[{'gender':'M','count':1,'codes':[code]}])
        self.assertEqual(result.status_code,200,result.text)
        self.assertIn(code,result.json()['items'][0]['result']['ear_tag_notice'])
        second=self.call('get',f'work-plans/{second["id"]}').json()
        duplicate=self.complete(second,'tail',parts=[{'gender':'M','count':1,'codes':[code]}])
        self.assertEqual(duplicate.status_code,409,duplicate.text)
        deleted=self.call('delete',f'work-plans/{first["id"]}',params={'version':result.json()['version']})
        self.assertEqual(deleted.status_code,200,deleted.text)
        self.assertEqual(deleted.json()['released_ear_ranges'],0)
        with self.sessions() as db:
            mouse=db.query(Mouse).filter_by(mouse_code=code).one()
            self.assertEqual(db.get(MouseProfile,mouse.id).tail_sampled_at,TODAY)
            self.assertEqual(db.query(MouseStatusEvent).filter_by(mouse_id=mouse.id,kind='剪尾').count(),1)

    def test_markdown_order_and_breeding_feedback_line(self):
        p = self.add(self.plan(), kind='cull', mouse_ids=[1], cull_mode='带出')
        p = self.add(p, kind='cull', mouse_ids=[2])
        md = p['markdown']
        headings = ['带出','剪尾','淘汰','分笼','自定义处理','反馈','常规检查','高脂补充']
        locations = [md.index(f'## {index}. {heading}') for index,heading in enumerate(headings,1)]
        self.assertEqual(locations, sorted(locations))
        self.assertIn('309：309-1（A 架 9A）', md)
        self.assertIn('**带出** I100', md[locations[0]:locations[1]])
        self.assertIn('淘汰 I101', md[locations[2]:locations[3]])
        self.assertEqual(p['breeding'][0]['strain'], '309')

    def test_early_tail_can_be_planned_and_creates_numbered_records_only_on_completion(self):
        on_date = dt.date.fromisoformat(TODAY)
        birth = (on_date-dt.timedelta(days=20)).isoformat()
        with self.sessions() as db:
            l=db.get(Litter,1);l.birth_date=birth;l.generation='F2';l.parents='合成亲本记录'
            db.get(Mouse,3).dob=(on_date-dt.timedelta(days=18)).isoformat()
            db.commit()
        listing = self.call('get','mice',params={'cage_id':2}).json()['items']
        early_mouse = next(m for m in listing if m['id']==3)
        self.assertTrue(early_mouse['tail_can_plan'])
        self.assertFalse(early_mouse['tail_pending'])
        early_litter = next(l for l in self.call('get','work-candidates').json()['litters'] if l['id']==1)
        self.assertFalse(early_litter['due_today'])
        p = self.add(self.plan(),kind='tail',litter_id=1,prefix='I')
        p = self.add(p,kind='tail',cage_id=2,mouse_ids=[3])
        key = p['items'][0]['key']
        payload = {'version':p['version'],'state':'done','on_date':(on_date-dt.timedelta(days=21)).isoformat(),
                   'parts':[{'gender':'F','count':2,'codes':['I800','I801']}],'remaining_count':3}
        endpoint = f'work-plans/{p["id"]}/items/{key}/complete'
        self.assertEqual(self.call('post',endpoint,json=payload).status_code,422)
        done = self.call('post',endpoint,json={**payload,'on_date':TODAY})
        self.assertEqual(done.status_code,200,done.text)
        with self.sessions() as db:
            l=db.get(Litter,1)
            self.assertEqual((l.count,l.tagged_count),(5,2))
            for code in ('I800','I801'):
                m=db.query(Mouse).filter_by(mouse_code=code).one()
                profile=db.get(MouseProfile,m.id)
                self.assertEqual((m.dob,m.parents,m.cage_id),(birth,'合成亲本记录',1))
                self.assertEqual((profile.generation,profile.tail_sampled_at),('F2',TODAY))
        rest = self.add(self.plan(),kind='tail',litter_id=1,prefix='I')
        self.assertEqual(rest['items'][0]['count'],3)

    def test_cull_completion_retires_mice_and_writes_dated_note(self):
        p = self.add(self.plan(), kind='cull', cage_id=2, mouse_ids=[3, 4])
        r = self.complete(p, 'cull', mouse_ids=[3], note='体重下降')
        self.assertEqual(r.status_code, 200, r.text)
        item = r.json()['items'][0]
        self.assertEqual(item['result']['state'], 'done')
        self.assertEqual(item['warnings'], [])
        with self.sessions() as db:
            self.assertEqual(db.get(Mouse, 3).status, '死亡')
            self.assertIsNone(db.get(Mouse, 3).cage_id)
            self.assertEqual(db.get(Mouse, 4).status, '在笼')  # not chosen
            self.assertEqual(db.query(MouseStatusEvent).filter_by(mouse_id=3, kind='安乐死').one().on_date, TODAY)
            self.assertIn('安乐死', db.query(ColonyNote).filter_by(mouse_id=3).one().text)
        # done items cannot be completed twice or removed
        p = r.json()
        self.assertEqual(self.complete(p, 'cull').status_code, 409)
        self.assertEqual(self.call('delete', f'work-plans/{p["id"]}/items/{p["items"][0]["key"]}', params={'version': p['version']}).status_code, 409)
        self.assertTrue(p['status_data']['processing']['at'])  # all items done → plan processed

    def test_tail_litter_completion_creates_tagged_mice_with_gaps(self):
        p = self.add(self.plan(), kind='tail', litter_id=1, prefix='I')
        bad = self.complete(p, 'tail', parts=[{'gender': 'M', 'count': 3, 'codes': []}])
        self.assertEqual(bad.status_code, 422)
        taken = self.complete(p, 'tail', parts=[{'gender': 'M', 'count': 1, 'codes': ['I100']}])
        self.assertEqual(taken.status_code, 409)
        r = self.complete(p, 'tail', remaining_count=0,
                          parts=[{'gender': 'M', 'count': 2, 'codes': ['i102', 'I104']}, {'gender': 'F', 'count': 1, 'codes': ['I105']}])
        self.assertEqual(r.status_code, 200, r.text)
        with self.sessions() as db:
            created = {m.mouse_code: m for m in db.query(Mouse).filter(Mouse.mouse_code.in_(['i102', 'I104', 'I105']))}
            self.assertEqual(set(created), {'i102', 'I104', 'I105'})
            self.assertEqual(created['I105'].gender, 'F')
            self.assertEqual(created['i102'].dob, '2026-10-20')
            self.assertEqual(created['i102'].cage_id, 1)
            litter = db.get(Litter, 1)
            self.assertEqual((litter.tagged_count, litter.count), (3, 3))  # two pups lost, none left
            r_ = db.query(EarReservation).one()
            self.assertTrue(r_.closed); self.assertEqual(r_.last, 206)  # reserved I202–I206 stay used
            self.assertEqual(db.query(MouseStatusEvent).filter_by(kind='剪尾').count(), 3)

    def test_split_litter_into_two_cages_and_numbered_mice(self):
        p = self.add(self.plan(), kind='split', litter_id=1, target_cage_id=2, gender='未知')
        p = self.add(p, kind='split', mouse_ids=[1], target_cage_id=3)
        key = next(i['key'] for i in p['items'] if i.get('litter_id'))
        r = self.call('post', f'work-plans/{p["id"]}/items/{key}/complete', json={
            'version': p['version'], 'state': 'done', 'on_date': TODAY,
            'parts': [{'gender': 'F', 'count': 2, 'target_cage_id': 2}, {'gender': 'M', 'count': 2, 'target_cage_id': 3}]})
        self.assertEqual(r.status_code, 200, r.text)
        p = r.json()
        key = next(i['key'] for i in p['items'] if i.get('mouse_ids'))
        r = self.call('post', f'work-plans/{p["id"]}/items/{key}/complete', json={'version': p['version'], 'state': 'done', 'on_date': TODAY})
        self.assertEqual(r.status_code, 200, r.text)
        with self.sessions() as db:
            self.assertEqual(db.get(Litter, 1).count, 1)  # 5 − 4 moved
            self.assertEqual([l.count for l in db.query(Litter).filter_by(cage_id=2)], [2])
            self.assertEqual(db.get(Mouse, 1).cage_id, 3)
        bad = self.call('post', f'work-plans/{p["id"]}/items/{key}/complete', json={'version': r.json()['version'], 'state': 'done', 'on_date': TODAY})
        self.assertEqual(bad.status_code, 409)

    def test_feedback_records_births_deaths_counts_and_moves(self):
        p = self.add(self.plan(), kind='feedback', text='小鼠数量和状况')
        r = self.complete(p, 'feedback', note='母鼠食仔',
                          births=[{'cage_id': 1, 'birth_date': TODAY, 'count': 7}],
                          deaths=[{'mouse_id': 4, 'on_date': TODAY, 'reason': '笼内发现死亡'}],
                          litter_counts=[{'litter_id': 2, 'remaining': 4}],
                          moves=[{'mouse_id': 3, 'target_cage_id': 3}])
        self.assertEqual(r.status_code, 200, r.text)
        with self.sessions() as db:
            self.assertEqual(db.query(Litter).filter_by(cage_id=1, birth_date=TODAY).one().count, 7)
            self.assertEqual(db.get(Mouse, 4).status, '死亡')
            self.assertEqual(db.query(MouseStatusEvent).filter_by(mouse_id=4).one().kind, '死亡')
            l2 = db.get(Litter, 2)
            self.assertEqual((l2.count, l2.quantity_unknown), (4, False))
            self.assertEqual(db.get(Mouse, 3).cage_id, 3)
        cross = self.add(self.plan(), kind='feedback', text='x')
        r = self.complete(cross, 'feedback', moves=[{'mouse_id': 3, 'target_cage_id': 4}])
        self.assertEqual(r.status_code, 422)  # other strain's cage

    def test_birth_preview_and_save_use_current_pair_after_sire_retirement(self):
        with self.sessions() as db:
            sire = db.get(Mouse, 1)
            sire.cage_id, sire.status = None, '死亡'
            for mid in (1, 2):
                db.get(MouseProfile, mid).generation = 'F3'
            old = BreedingCycle(id=1, strain='309', cage_id=1, mating_date='2026-07-01', parents=[
                {'mouse_id':3, 'mouse_code':'I200', 'role':'mother'},
            ])
            current = BreedingCycle(id=2, strain='309', cage_id=2, mating_date='2026-08-01', parents=[
                {'mouse_id':1, 'mouse_code':'I100', 'role':'father', 'removed_on':'2026-10-01', 'removed_cage_id':1},
                {'mouse_id':2, 'mouse_code':'I101', 'role':'mother'},
            ])
            db.add_all([old, current]);db.commit()
        path = 'cages/1/litter-defaults'
        self.assertEqual(self.call('get', path, 'other', params={'birth_date':TODAY}).status_code, 403)
        self.assertEqual(self.call('get', path, 'reader', params={'birth_date':TODAY}).status_code, 403)
        preview = self.call('get', path, params={'birth_date':TODAY}).json()
        self.assertEqual((preview['parents'],preview['generation'],preview['cycle_id']),('父本：I100；母本：I101','F4',2))
        early = self.call('get', path, params={'birth_date':'2026-07-15'}).json()
        self.assertEqual(early['parents'], '')
        self.assertEqual(early['generation'], '')
        r = self.call('post', 'litters', json={'cage_id':1,'birth_date':TODAY,'strain':'309','notes':'登记备注'})
        self.assertEqual(r.status_code, 200, r.text)
        with self.sessions() as db:
            newborn = db.get(Litter, r.json()['id'])
            self.assertEqual((newborn.parents,newborn.generation,newborn.notes),(preview['parents'],'F4','登记备注'))
            self.assertTrue(newborn.quantity_unknown)
            link = db.query(BreedingLitterLink).filter_by(litter_id=newborn.id).one()
            history = db.get(BreedingLitter, link.breeding_litter_id)
            self.assertEqual((history.cycle_id,history.label,history.total_count),(2,'L1',None))

    def test_feedback_birth_respects_manual_parent_generation_and_note(self):
        with self.sessions() as db:
            for mid, generation in ((1,'4'), (2,'5')):
                db.get(MouseProfile, mid).generation = generation
            db.commit()
        preview = self.call('get', 'cages/1/litter-defaults', params={'birth_date':TODAY}).json()
        self.assertEqual(preview['parents'],'父本：I100；母本：I101')
        self.assertEqual(preview['generation'],'')
        with self.sessions() as db:
            db.get(MouseProfile, 2).generation = '4'
            db.commit()
        self.assertEqual(self.call('get','cages/1/litter-defaults',params={'birth_date':TODAY}).json()['generation'],'5')
        plan = self.add(self.plan(), kind='feedback', text='现场新生')
        r = self.complete(plan,'feedback',births=[{'cage_id':1,'birth_date':TODAY,'count':5,
            'parents':'母本：I101','generation':'F7','notes':'测试现场备注'}])
        self.assertEqual(r.status_code, 200, r.text)
        with self.sessions() as db:
            newborn = db.query(Litter).filter_by(cage_id=1,birth_date=TODAY).one()
            self.assertEqual((newborn.parents,newborn.generation,newborn.count),('母本：I101','F7',5))
            self.assertIn('测试现场备注',newborn.notes)
        r = self.call('post','litters',json={'cage_id':1,'birth_date':TODAY,'strain':'309','count':2,'parents':''})
        self.assertEqual(r.status_code,200,r.text)
        with self.sessions() as db:
            newborn = db.get(Litter, r.json()['id'])
            self.assertEqual((newborn.parents,newborn.generation),('',''))

    def test_not_done_accepts_optional_reason_and_other_accounts_are_blocked(self):
        p = self.add(self.plan(), kind='cull', cage_id=2, mouse_ids=[3])
        key = p['items'][0]['key']
        body = {'version': p['version'], 'state': 'not_done', 'on_date': TODAY}
        self.assertEqual(self.call('post', f'work-plans/{p["id"]}/items/{key}/complete', user='other', json={**body, 'note': 'x'}).status_code, 403)
        r = self.call('post', f'work-plans/{p["id"]}/items/{key}/complete', json=body)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()['items'][0]['result']['state'], 'not_done')
        self.assertEqual(r.json()['items'][0]['result']['note'], '')
        with self.sessions() as db:
            self.assertEqual(db.get(Mouse, 3).status, '在笼')

    def test_home_summarises_my_strains_and_open_plans(self):
        self.add(self.plan(), kind='cull', cage_id=2, mouse_ids=[3])
        r = self.call('get', 'home')
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data['strains'], ['309'])
        self.assertEqual(data['totals']['live'], 4)
        self.assertEqual(data['totals']['breeding_cages'], 1)
        self.assertEqual(data['totals']['pups'], 5)
        self.assertEqual(len(data['plans']), 1)
        self.assertEqual(self.call('get', 'home', user='reader').status_code, 403)


    def test_mixed_sex_items_name_each_mouse_sex(self):
        p = self.add(self.plan(), kind='cull', cage_id=1, mouse_ids=[1, 2])
        self.assertIn('淘汰 I100（雄）、I101（雌）', p['items'][0]['action'])
        self.assertNotIn('待现场确认', p['items'][0]['action'])

    def test_new_target_cage_is_named_in_split_wording(self):
        p = self.add(self.plan(), kind='split', cage_id=2, mouse_ids=[3], target_cage_id=3, target_new=True)
        self.assertIn('分入新增笼位-【', p['items'][0]['action'])
        self.assertIn('分入**新增笼位** **【',p['markdown'])
        p = self.add(p, kind='split', cage_id=1, mouse_ids=[1], target_cage_id=2)
        self.assertNotIn('新增笼位', p['items'][1]['action'])
        bad = self.call('post', f'work-plans/{p["id"]}/items', json={'version': p['version'], 'kind': 'split', 'cage_id': 1, 'mouse_ids': [2], 'target_cage_id': 2, 'target_new': True})
        self.assertEqual(bad.status_code, 409)  # 309-2 already has mice

    def test_batch_adds_one_item_per_cage_atomically(self):
        def sources(*ids):
            with self.sessions() as db:
                return {m.id: {'cage_id': m.cage_id, 'updated_at': m.updated_at.isoformat()}
                        for m in db.query(Mouse).filter(Mouse.id.in_(ids))}

        p = self.plan()
        r = self.call('post', f'work-plans/{p["id"]}/items/batch', json={'version': p['version'], 'kind': 'cull', 'mouse_ids': [1, 3, 4], 'expected_sources': sources(1, 3, 4), 'cull_mode': '带出'})
        self.assertEqual(r.status_code, 200, r.text)
        items = r.json()['items']
        self.assertEqual(sorted(len(i['mouse_ids']) for i in items), [1, 2])
        self.assertTrue(all(i['action'].startswith('带出') for i in items))
        self.assertIn('确认性别为雌', next(i for i in items if i['cage_id'] == 2)['action'])  # both F
        self.assertIn('I100，确认性别为雄', next(i for i in items if i['cage_id'] == 1)['action'])
        p = r.json()
        bad = self.call('post', f'work-plans/{p["id"]}/items/batch', json={'version': p['version'], 'kind': 'split', 'mouse_ids': [3, 1], 'expected_sources': sources(3, 1), 'target_cage_id': 2})
        self.assertEqual(bad.status_code, 422)  # 309-2 → 309-2 is invalid, so nothing is added
        self.assertEqual(len(self.call('get', f'work-plans/{p["id"]}').json()['items']), 2)
        other = self.call('post', f'work-plans/{p["id"]}/items/batch', json={'version': p['version'], 'kind': 'cull', 'mouse_ids': [5], 'expected_sources': sources(5)})
        self.assertEqual(other.status_code, 403)

    def test_home_breeding_and_genotype_details(self):
        with self.sessions() as db:
            db.add(LabConfig(key='settings', value={'tail_age_days': 21, 'strain_genes': {'309': ['QwLuma']}})) if not db.get(LabConfig, 'settings') else None
            db.get(LabConfig, 'settings').value = {'tail_age_days': 21, 'strain_genes': {'309': ['QwLuma']}}
            from backend.app.models.qiwulab import MouseProfile
            for mid, v in ((1, 'HO'), (2, 'HE'), (3, 'HO')):
                prof = db.get(MouseProfile, mid); prof.gene_results = {'QwLuma': v}
            db.commit()
        b = self.call('get', 'home/breeding', params={'strain': '309'}).json()
        self.assertEqual([c['cage_code'] for c in b['cages']], ['309-1'])
        self.assertEqual([m['mouse_code'] for m in b['cages'][0]['parents']], ['I100', 'I101'])
        self.assertEqual(b['cages'][0]['litters'][0]['count'], 5)
        g = self.call('get', 'home/genotype', params={'strain': '309', 'gene': 'QwLuma', 'value': 'HO'}).json()
        self.assertEqual([m['mouse_code'] for m in g['mice']], ['I100', 'I200'])
        self.assertEqual(g['mice'][0]['genes'], {'QwLuma': 'HO'})
        u = self.call('get', 'home/genotype', params={'strain': '309', 'gene': 'QwLuma', 'value': '未鉴定'}).json()
        self.assertEqual([m['mouse_code'] for m in u['mice']], ['I201'])
        self.assertEqual(self.call('get', 'home/breeding', params={'strain': 'OT'}).status_code, 403)
        home_ = self.call('get', 'home').json()
        self.assertEqual(home_['rows'][0]['distribution']['QwLuma'], [{'value': 'HO', 'count': 2}, {'value': 'HE', 'count': 1}, {'value': '未鉴定', 'count': 1}])


    def test_marks_flag_mice_write_notes_and_filter(self):
        r = self.call('post', 'mice/marks', json={'mouse_ids': [3, 4], 'label': '备选繁殖', 'color': 'green', 'note': '基因型合适'})
        self.assertEqual(r.json(), {'added': 2, 'updated': 0, 'skipped': 0})
        self.assertEqual(self.call('post', 'mice/marks', user='other', json={'mouse_ids': [3], 'label': '备选繁殖'}).json()['skipped'], 1)
        self.assertEqual(self.call('post', 'mice/marks', user='reader', json={'mouse_ids': [3], 'label': 'x'}).status_code, 403)
        listed = self.call('get', 'mice', params={'scope': 'all', 'mark': '备选繁殖'}).json()
        self.assertEqual(sorted(m['mouse_code'] for m in listed['items']), ['I200', 'I201'])
        row = next(m for m in listed['items'] if m['id'] == 3)
        self.assertEqual((row['marks'][0]['label'], row['marks'][0]['color']), ('备选繁殖', 'green'))
        self.assertEqual('基因型合适', row['latest_note']['text'])
        self.assertIn('备选繁殖', self.call('get', 'options').json()['mark_labels'])
        mark_id = row['marks'][0]['id']
        self.assertEqual(self.call('delete', f'mice/marks/{mark_id}', user='other').status_code, 403)  # not author, not 309 manager
        self.assertEqual(self.call('delete', f'mice/marks/{mark_id}').status_code, 200)
        self.assertEqual(self.call('get', 'mice', params={'scope': 'all', 'mark': '__any__'}).json()['total'], 1)


class BatchStatusTests(Base_):
    def targets(self, *ids):
        listing = self.call('post', 'mice/table', json={'strain': '309'})
        self.assertEqual(listing.status_code, 200, listing.text)
        rows = {row['id']: row for row in listing.json()['items']}
        return [dict(id=i, mouse_code=rows[i]['mouse_code'], strain=rows[i]['strain'],
                     cage_id=rows[i]['cage_id'], status=rows[i]['status'], updated_at=rows[i]['updated_at'] or '',
                     current_event_id=(rows[i]['current_status'] or {}).get('id')) for i in ids]

    def set_batch(self, targets, kind='剪尾', **fields):
        return self.call('post', 'mice/batch-status', json={
            'targets': targets, 'kind': kind, 'on_date': TODAY, 'note': '现场登记', **fields})

    def test_tail_then_split_records_history_without_moves_or_tasks(self):
        original = self.targets(3, 4)
        result = self.set_batch(original)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json(), {'count': 2, 'kind': '剪尾', 'mouse_ids': [3, 4]})
        self.assertEqual(self.set_batch(original, '分笼').status_code, 409)
        current = self.targets(3, 4)
        self.assertTrue(all(t['current_event_id'] for t in current))
        done = self.set_batch(current, '分笼')
        self.assertEqual(done.status_code, 200, done.text)
        with self.sessions() as db:
            for mid in (3, 4):
                self.assertEqual(db.get(Mouse, mid).cage_id, 2)
                self.assertEqual(db.get(MouseProfile, mid).tail_sampled_at, TODAY)
                events = db.query(MouseStatusEvent).filter_by(mouse_id=mid).order_by(MouseStatusEvent.id).all()
                self.assertEqual([x.kind for x in events], ['剪尾', '分笼'])
                self.assertTrue(all((x.on_date, x.author, x.note) == (TODAY, 'mentor', '现场登记') for x in events))
            self.assertEqual(db.query(WorkPlan).count(), 0)
            self.assertEqual(db.query(MouseStatusEvent).count(), 4)

    def test_batch_validates_every_target_before_writing(self):
        a, b = self.targets(3, 4)
        self.assertEqual(self.set_batch([a, a]).status_code, 422)
        for attr, value in [('cage_id', 1), ('updated_at', 'old'), ('status', '繁育中'), ('mouse_code', 'I123'),
                            ('strain', 'OT'), ('current_event_id', 1234)]:
            self.assertEqual(self.set_batch([a, {**b, attr: value}]).status_code, 409, attr)
        self.assertEqual(self.set_batch([a, {**b, 'id': 98765}]).status_code, 404)
        self.assertEqual(self.set_batch([a, {**b, 'id': 5}]).status_code, 403)
        self.assertEqual(self.set_batch([a, b], on_date='2026-01-01').status_code, 422)
        self.assertEqual(self.call('post', 'mice/batch-status', 'reader',
                                  json={'targets': [a, b], 'kind': '分笼'}).status_code, 403)
        with self.sessions() as db:
            self.assertEqual(db.query(MouseStatusEvent).count(), 0)
            self.assertFalse(any(p.tail_sampled_at for p in db.query(MouseProfile)))
        self.assertEqual(self.targets(3, 4), [a, b])

    def test_one_pending_identity_blocks_the_whole_batch(self):
        targets = self.targets(3, 4)
        with self.sessions() as db:
            db.add(LabConfig(key='ear-identity-pending', value={'4': {'new_code': 'I202'}}))
            db.commit()
        response = self.set_batch(targets, '分笼')
        self.assertEqual(response.status_code, 409, response.text)
        with self.sessions() as db:
            self.assertEqual(db.query(MouseStatusEvent).count(), 0)

    def test_large_selection_is_one_batch_and_keeps_later_dates(self):
        with self.sessions() as db:
            db.add_all(Mouse(id=i, mouse_code=f'Test{i}', strain='309', cage_id=2, status='在笼',
                             gender='F', dob='2026-08-01') for i in range(10, 510))
            db.commit()
        rows = self.call('post', 'mice/table', json={'strain': '309', 'page_size': 500}).json()['items']
        targets = [dict(id=m['id'], mouse_code=m['mouse_code'], strain=m['strain'], cage_id=m['cage_id'],
                        status=m['status'], updated_at=m['updated_at'] or '',
                        current_event_id=(m['current_status'] or {}).get('id')) for m in rows]
        self.assertEqual(len(targets), 500)
        saved = self.set_batch(targets)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()['count'], 500)
        subset = self.targets(3, 4)
        older = self.set_batch(subset, on_date='2026-09-01')
        self.assertEqual(older.status_code, 200, older.text)
        with self.sessions() as db:
            self.assertEqual(db.query(MouseStatusEvent).count(), 502)
            self.assertEqual(db.query(MouseProfile).filter_by(tail_sampled_at=TODAY).count(), 500)

    def test_custom_single_and_batch_keep_typed_labels_and_history(self):
        original = self.targets(3, 4)
        one = self.call('post', 'mice/3/status', json={
            'kind': '  HCD-随访甲  ', 'on_date': TODAY, 'expected_status': '在笼',
            'expected_updated_at': original[0]['updated_at']})
        self.assertEqual(one.status_code, 200, one.text)
        self.assertEqual(one.json()['kind'], 'HCD-随访甲')
        self.assertEqual(one.json()['current_status']['kind'], 'HCD-随访甲')
        self.assertEqual(self.set_batch(original, '应拒绝').status_code, 409)
        saved = self.set_batch(self.targets(3, 4), '  特殊观察组  ')
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()['kind'], '特殊观察组')
        listed = self.call('post', 'mice/table', json={'strain': '309'}).json()['items']
        rows = {m['id']: (m['current_status']['kind'], m['cage_id'], m['status'])
                for m in listed if m['id'] in (3, 4)}
        self.assertEqual(rows, {i: ('特殊观察组', 2, '在笼') for i in (3, 4)})
        history = self.call('get', 'mice/3/archive').json()['statuses']
        self.assertEqual([v['kind'] for v in history], ['特殊观察组', 'HCD-随访甲'])
        self.assertEqual(self.call('get', 'options').json()['recent_status_kinds'], ['特殊观察组', 'HCD-随访甲'])
        with self.sessions() as db:
            self.assertEqual(db.query(WorkPlan).count(), 0)
            self.assertFalse(any(p.tail_sampled_at for p in db.query(MouseProfile)))

    def test_recent_custom_statuses_are_unique_and_limited_to_author_and_current_scope(self):
        for kind in [str(i) for i in range(10)] + ['1', '分笼']:
            result = self.set_batch(self.targets(3, 4), kind)
            self.assertEqual(result.status_code, 200, result.text)
        def recents(user='mentor'):
            return self.call('get', 'options', user).json()['recent_status_kinds']
        expected = ['1', '9', '8', '7', '6', '5', '4', '3']
        self.assertEqual(recents(), expected)
        self.assertEqual(recents('reader'), [])
        with self.sessions() as db:
            db.get(LabConfig, 'strain-managers').value = {'309': ['mentor', 'other']}
            db.add(MouseStatusEvent(mouse_id=3, kind='旧表记录', source='import', author='mentor'))
            db.commit()
        self.assertEqual(recents('other'), [])
        self.assertEqual(recents(), expected)
        with self.sessions() as db:
            db.get(LabConfig, 'strain-managers').value = {'309': ['other'], 'OT': ['mentor']}
            db.commit()
        self.assertEqual(recents(), [])

    def test_custom_status_validation_and_reserved_names(self):
        targets = self.targets(3, 4)
        for kind in [' ', '甲\n乙', '甲\0乙', '组' * 33, 'anlesi', ' 死亡 ']:
            self.assertEqual(self.set_batch(targets, kind).status_code, 422, kind)
            one = self.call('post', 'mice/3/status', json={'kind': kind, 'expected_status': '在笼'})
            self.assertEqual(one.status_code, 422, kind)
        self.assertEqual(self.targets(3, 4), targets)
        self.assertEqual(self.set_batch(targets, '组' * 32).json()['kind'], '组' * 32)

    def test_batch_departure_requires_reason_and_confirmation(self):
        targets = self.targets(3, 4)
        self.assertEqual(self.set_batch(targets, '带出').status_code, 422)
        self.assertEqual(self.set_batch(targets, '安乐死', note=' ', confirm_departure=True).status_code, 422)
        self.assertEqual(self.targets(3, 4), targets)
        done = self.set_batch(targets, '带出', confirm_departure=True)
        self.assertEqual(done.status_code, 200, done.text)
        with self.sessions() as db:
            self.assertEqual(db.query(Mouse).filter_by(cage_id=None, status='出笼').count(), 2)
            self.assertEqual(db.query(MouseStatusEvent).filter_by(kind='带出').count(), 2)


class EmergencyTests(Base_):
    def incident(self):
        r = self.call('post', 'emergency/incidents', json={'title': '饲养区 螨虫', 'pathogen': '螨虫', 'discovered_on': TODAY, 'rooms': ['饲养区']})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_readers_can_view_but_not_change(self):
        inc = self.incident()
        self.assertEqual(self.call('get', f'emergency/incidents/{inc["id"]}', user='reader').status_code, 200)
        self.assertEqual(self.call('get', 'emergency/incidents', user='reader').status_code, 200)
        self.assertEqual(self.call('post', 'emergency/incidents', user='reader', json={'title': 'x', 'discovered_on': TODAY}).status_code, 403)

    def test_tests_mark_cages_and_preservation_warns(self):
        inc = self.incident()
        r = self.call('post', f'emergency/incidents/{inc["id"]}/tests', json={
            'version': inc['version'], 'cage_ids': [1], 'sampled_on': TODAY, 'sample_type': '粪便', 'method': 'PCR', 'result': '阳性'})
        self.assertEqual(r.status_code, 200, r.text)
        inc = r.json()
        r = self.call('post', f'emergency/incidents/{inc["id"]}/tests', json={
            'version': inc['version'], 'cage_ids': [2], 'sampled_on': TODAY, 'result': '阴性'})
        data = r.json()
        states = {c['cage_code']: c['state'] for c in data['cages']}
        self.assertEqual((states['309-1'], states['309-2']), ('阳性', '阴性'))
        row = next(x for x in data['preservation'] if x['strain'] == '309')
        self.assertEqual((row['safe_male'], row['safe_female']), (0, 2))
        self.assertIn('雄鼠', row['warning'])
        self.assertEqual(data['tests'][0]['target'], '螨虫')

    def expected(self, inc, cage_id):
        return {str(cage_id): next(c['custody'] for c in inc['cages'] if c['cage_id'] == cage_id)}

    def test_cull_rejects_changed_occupants_and_lists_unknown_litters(self):
        with self.sessions() as db:
            db.get(Litter, 2).cage_id = 3
            db.commit()
        inc = self.incident()
        self.assertEqual(next(c['unknown_litters'] for c in inc['cages'] if c['cage_id'] == 3), 1)
        with self.sessions() as db:
            db.get(Mouse, 4).cage_id = 3
            db.commit()
        r = self.call('post', f'emergency/incidents/{inc["id"]}/cull', json={
            'expected': self.expected(inc, 3), 'version': inc['version'], 'cage_ids': [3],
            'on_date': TODAY, 'reason': '阳性', 'confirm': '确认扑杀'})
        self.assertEqual(r.status_code, 409, r.text)
        with self.sessions() as db:
            self.assertTrue(db.get(Litter, 2).quantity_unknown)
            self.assertEqual(db.get(Mouse, 4).status, '在笼')

    def test_transfer_to_new_room_and_cull_with_kept_mice(self):
        inc = self.incident()
        r = self.call('post', f'emergency/incidents/{inc["id"]}/transfer', json={
            'expected': self.expected(inc, 2),
            'version': inc['version'], 'cage_ids': [2], 'room': '动物中心隔离间', 'on_date': TODAY})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn('动物中心隔离间', self.call('get', 'housing').json()['rooms'])
        inc = r.json()
        denied = self.call('post', f'emergency/incidents/{inc["id"]}/cull', user='other', json={
            'version': inc['version'], 'cage_ids': [1], 'on_date': TODAY, 'reason': '阳性', 'confirm': '确认扑杀'})
        self.assertEqual(denied.status_code, 403)
        unconfirmed = self.call('post', f'emergency/incidents/{inc["id"]}/cull', json={
            'version': inc['version'], 'cage_ids': [1], 'on_date': TODAY, 'reason': '阳性', 'confirm': ''})
        self.assertEqual(unconfirmed.status_code, 422)
        r = self.call('post', f'emergency/incidents/{inc["id"]}/cull', json={
            'expected': self.expected(inc, 1),
            'version': inc['version'], 'cage_ids': [1], 'keep_mouse_ids': [2], 'on_date': TODAY, 'reason': 'PCR 阳性', 'confirm': '确认扑杀'})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn('5 只', r.json()['message'])
        with self.sessions() as db:
            self.assertEqual(db.get(Cage, 2).room, '动物中心隔离间')
            self.assertIsNone(db.get(CageProfile, 2).rack_id)
            self.assertEqual(db.get(Mouse, 1).status, '死亡')
            self.assertEqual(db.get(Mouse, 2).status, '繁育中')
            self.assertEqual(db.get(Litter, 1).count, 0)
        state = {c['cage_code']: c['state'] for c in r.json()['cages']}
        self.assertEqual(state['309-1'], '保种')


if __name__ == '__main__':
    unittest.main()
