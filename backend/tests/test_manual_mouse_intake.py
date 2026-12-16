import datetime as dt
import json

from backend.app.models.breeding import BreedingCycle, BreedingLitter, BreedingLitterLink
from backend.app.models.models import Mouse, TransferLog
from backend.app.models.qiwulab import EarReservation, Litter, MouseProfile
from backend.app.routers import breeding
from backend.tests import test_plan_completion_and_emergency as fixture


class MouseIntakeTests(fixture.Base_):
    def setUp(self):
        super().setUp()
        self.birth = (dt.date.fromisoformat(fixture.TODAY) - dt.timedelta(days=20)).isoformat()
        self.sampled = (dt.date.fromisoformat(fixture.TODAY) - dt.timedelta(days=2)).isoformat()
        self.client.app.include_router(breeding.router)
        with self.sessions() as db:
            first = db.get(Litter, 1)
            first.birth_date, first.parents, first.generation = self.birth, 'I100 × I101', 'F4'
            db.add(BreedingCycle(id=1, strain=first.strain, cage_id=first.cage_id))
            db.add(BreedingLitter(id=1, cycle_id=1, birth_date=self.birth, total_count=5, state='current'))
            db.add(BreedingLitterLink(breeding_litter_id=1, litter_id=1))
            db.commit()

    def from_litter(self, user='mentor', **overrides):
        body = {'litter_id': 1, 'expected_count': 5, 'expected_tagged_count': 0, 'sampled_on': self.sampled,
                'mice': [{'code': 'Test01', 'gender': 'M'}, {'code': 'test01', 'gender': 'F'}]}
        return self.call('post', 'mouse-intake', user, json={**body, **overrides})

    def test_excluded_early_litter_can_be_partially_registered_and_restored(self):
        plan = self.add(self.plan(), kind='custom', text='补处理记录', litter_id=1)
        completed = self.complete(plan, 'custom')
        self.assertEqual(completed.status_code, 200, completed.text)
        with self.sessions() as db:
            self.assertFalse(db.get(Litter, 1).tail_excluded)

        pause = self.call('put', 'litters/1/tail-exclusion', json={'excluded': True})
        self.assertEqual(pause.status_code, 200, pause.text)
        queue = self.call('get', 'tail-queue', params={'include_upcoming': True})
        self.assertNotIn(1, [row['id'] for row in queue.json() if row['kind'] == 'litter'])
        self.assertEqual(self.from_litter('other').status_code, 403)
        result = self.from_litter()
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()['mouse_codes'], ['Test01', 'test01'])
        self.assertEqual(self.from_litter().status_code, 409)
        with self.sessions() as db:
            first, second = db.get(Litter, 1), db.get(Litter, 2)
            self.assertEqual((first.count, first.tagged_count, first.tail_excluded, second.tagged_count), (5, 2, True, 0))
            mice = [db.query(Mouse).filter_by(mouse_code=code).one() for code in result.json()['mouse_codes']]
            for mouse in mice:
                self.assertEqual((mouse.cage_id, mouse.dob, mouse.parents), (1, self.birth, 'I100 × I101'))
                profile = db.get(MouseProfile, mouse.id)
                self.assertEqual((profile.generation, profile.tail_sampled_at, profile.gene_results), ('F4', self.sampled, {}))
            log = db.query(TransferLog).filter_by(action_type='剪尾').one()
            self.assertEqual(json.loads(log.notes)['litter'], 1)

        restore = self.call('put', 'litters/1/tail-exclusion', json={'excluded': False})
        self.assertEqual(restore.status_code, 200, restore.text)
        queue = self.call('get', 'tail-queue', params={'include_upcoming': True}).json()
        self.assertEqual(next(row['count'] for row in queue if row['kind'] == 'litter' and row['id'] == 1), 3)
        final = self.from_litter(expected_tagged_count=2, mice=[{'code': f'Test{i}'} for i in range(2, 5)])
        self.assertEqual(final.status_code, 200, final.text)
        with self.sessions() as db:
            self.assertEqual(db.get(BreedingLitter, 1).state, 'resolved')

    def assert_recount(self, total, tagged, males, females):
        with self.sessions() as db:
            litter, history = db.get(Litter, 1), db.get(BreedingLitter, 1)
            self.assertEqual((litter.count, litter.tagged_count, litter.quantity_unknown), (total, tagged, False))
            self.assertEqual((history.total_count, history.male_count, history.female_count), (total, males, females))
            self.assertEqual(history.state, 'resolved' if total == tagged else 'current')
            self.assertEqual(db.query(Mouse).filter_by(cage_id=1, dob=self.birth).count(), tagged)

    def test_manual_more_tags_than_estimate_closes_and_recounts_history(self):
        mice = [{'code': f'K{n}', 'gender': 'M' if n == 27 else 'F'} for n in range(27, 38)]
        saved = self.from_litter(mice=mice, remaining_count=0)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()['litter_counts'], {
            'previous_untagged': 5, 'registered': 11, 'remaining': 0, 'total': 11, 'tagged': 11})
        self.assert_recount(11, 11, 1, 10)
        self.assertEqual(self.from_litter().status_code, 409)

    def test_plan_uses_real_codes_even_when_suggested_sex_counts_are_wrong(self):
        plan = self.add(self.plan(), kind='tail', litter_id=1, prefix='K')
        result = self.complete(plan, 'tail', remaining_count=0, parts=[
            {'gender': 'M', 'count': 0, 'codes': ['K27']},
            {'gender': 'F', 'count': 4, 'codes': [f'K{n}' for n in range(28, 38)]}])
        self.assertEqual(result.status_code, 200, result.text)
        item = result.json()['items'][0]
        self.assertEqual((item['count'], item['completed_count'], item['litter_counts']['registered']), (11, 11, 11))
        self.assertEqual(item['result']['state'], 'done')
        self.assertIn('本次已编号 11 只', item['action'])
        self.assertNotIn('开始打耳标', item['action'])
        self.assertIn('K37', item['result']['summary'][0])
        self.assert_recount(11, 11, 1, 10)

    def test_lower_count_and_partial_recount_keep_prior_tags(self):
        first = self.from_litter(remaining_count=1)
        self.assertEqual(first.status_code, 200, first.text)
        self.assert_recount(3, 2, 1, 1)
        self.assertEqual(self.from_litter(mice=[{'code': 'Z5'}], remaining_count=0).status_code, 409)
        plan = self.add(self.plan(), kind='tail', litter_id=1, prefix='Z')
        done = self.complete(plan, 'tail', remaining_count=2, parts=[{'gender': 'M', 'count': 1, 'codes': ['Z5', 'Z7']}])
        self.assertEqual(done.status_code, 200, done.text)
        self.assert_recount(6, 4, 3, 1)
        last = self.from_litter(expected_count=6, expected_tagged_count=4, remaining_count=0,
                                mice=[{'code': 'Z8', 'gender': 'F'}])
        self.assertEqual(last.status_code, 200, last.text)
        self.assert_recount(5, 5, 3, 2)

    def test_plan_recounts_unknown_litter_and_lists_every_actual_code(self):
        plan = self.add(self.plan(), kind='tail', litter_id=2, prefix='Z')
        saved = self.complete(plan, 'tail', remaining_count=1, parts=[{'codes': ['Z3', 'Z5']}])
        self.assertEqual(saved.status_code, 200, saved.text)
        item = saved.json()['items'][0]
        self.assertIn('Z3、Z5', item['result']['summary'][0])
        self.assertIn('剩余未编号 1 只', item['action'])
        with self.sessions() as db:
            litter = db.get(Litter, 2)
            self.assertEqual((litter.count, litter.tagged_count, litter.quantity_unknown), (3, 2, False))

    def test_unknown_count_and_more_than_one_box(self):
        result = self.from_litter(litter_id=2, expected_count=None, remaining_count=0)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIsNone(result.json()['litter_counts']['previous_untagged'])
        with self.sessions() as db:
            second = db.get(Litter, 2)
            self.assertEqual((second.count, second.tagged_count, second.quantity_unknown), (2, 2, False))
        larger = self.from_litter(remaining_count=0, mice=[{'code': f'L{i}', 'gender': 'M'} for i in range(1, 102)])
        self.assertEqual(larger.status_code, 200, larger.text)
        self.assert_recount(101, 101, 101, 0)

    def test_plan_allows_more_than_one_box_but_still_rejects_bad_codes(self):
        plan = self.add(self.plan(), kind='tail', litter_id=1, prefix='J')
        for invalid in (['J1', 'J01'], ['J1', ' '], ['J1', 'J 2']):
            bad = self.complete(plan, 'tail', parts=[{'count': 2, 'codes': invalid}], remaining_count=0)
            self.assertEqual(bad.status_code, 422, bad.text)
        codes = [f'J{i}' for i in range(1, 102)]
        saved = self.complete(plan, 'tail', parts=[{'gender': 'F', 'count': 101, 'codes': codes}], remaining_count=0)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assert_recount(101, 101, 0, 101)

    def test_real_duplicate_tags_keep_batch_atomic(self):
        self.assertEqual(self.from_litter(sampled_on='2020-01-01').status_code, 422)
        self.assertEqual(self.from_litter(mice=[{'code': 'Test1'}, {'code': 'Test01'}]).status_code, 422)
        self.assertEqual(self.from_litter(mice=[{'code': 'Test2'}, {'code': 'I0100'}]).status_code, 409)
        with self.sessions() as db:
            self.assertEqual(db.get(Litter, 1).tagged_count, 0)
            self.assertFalse(db.query(Mouse).filter_by(mouse_code='Test2').first())

    def test_existing_plan_suggestion_is_advisory_for_manual_litter_registration(self):
        plan = self.add(self.plan(), kind='tail', litter_id=1, prefix='Test')
        with self.sessions() as db:
            reserved = db.query(EarReservation).filter_by(plan_id=plan['id']).one()
            reserved_code = f'{reserved.prefix}{reserved.first}'
        result = self.from_litter(mice=[{'code': reserved_code}, {'code': 'Test999'}])
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIn(reserved_code, result.json()['ear_tag_notice'])
        plan = self.call('get', f'work-plans/{plan["id"]}').json()
        self.assertEqual(plan['items'][0]['count'], 3)
        self.assertFalse(plan['items'][0].get('result'))
        response = self.call('post', 'mouse-intake', json={'strain': '309', 'cage_id': 2, 'dob': self.birth,
            'mice': [{'code': 'Test998'}, {'code': reserved_code}]})
        self.assertEqual(response.status_code, 409, response.text)
        with self.sessions() as db:
            self.assertEqual(db.get(Litter, 1).tagged_count, 2)
            self.assertFalse(db.query(Mouse).filter_by(mouse_code='Test998').first())

    def test_suggestion_retained_on_deleted_plan_warns_without_blocking(self):
        plan = self.add(self.plan(), kind='tail', litter_id=1, prefix='Test')
        path = f'work-plans/{plan["id"]}'
        sent = self.call('post',path+'/status',json={'version':plan['version'],'kind':'email',
            'recorded_at':'2025-01-01T10:00:00','note':'Sent'})
        self.assertEqual(sent.status_code,200,sent.text)
        deleted = self.call('delete',path,params={'version':sent.json()['version']})
        self.assertEqual(deleted.status_code,200,deleted.text)
        self.assertEqual(deleted.json()['released_ear_ranges'],0)
        result = self.from_litter(mice=[{'code':'Test01'}])
        self.assertEqual(result.status_code,200,result.text)
        self.assertIn('Test01',result.json()['ear_tag_notice'])

    def test_strain_manager_can_enter_other_numbered_mice_in_bulk(self):
        body = {'strain': '309', 'cage_id': 2, 'dob': self.birth,
                'mice': [{'code': 'MANUAL-A'}, {'code': 'Manual2', 'gender': 'F'}]}
        self.assertEqual(self.call('post', 'mouse-intake', 'other', json=body).status_code, 403)
        self.assertEqual(self.call('post', 'mouse-intake', 'reader', json=body).status_code, 403)
        existing_litter = self.call('post', 'mouse-intake', json={**body, 'cage_id': 1})
        self.assertEqual(existing_litter.status_code, 409, existing_litter.text)
        saved = self.call('post', 'mouse-intake', json=body)
        self.assertEqual(saved.status_code, 200, saved.text)
        with self.sessions() as db:
            mouse = db.query(Mouse).filter_by(mouse_code='Manual2').one()
            self.assertEqual((mouse.cage_id, mouse.gender, mouse.status), (2, 'F', '在笼'))
            self.assertIsNone(db.get(MouseProfile, mouse.id).tail_sampled_at)

    def test_save_history_notes_preserves_reminder(self):
        with self.sessions() as db:
            db.get(BreedingLitter, 1).state = 'historical'
            db.commit()
        saved = self.call('put', 'breeding/litters/1', json={'label': 'L1', 'birth_date': self.birth,
            'total_count': 5, 'state': 'historical', 'notes': '补历史备注', 'version': 1})
        self.assertEqual(saved.status_code, 200, saved.text)
        with self.sessions() as db:
            self.assertFalse(db.get(Litter, 1).tail_excluded)
