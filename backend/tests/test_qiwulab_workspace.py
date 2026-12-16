import base64
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.auth import require_auth
from backend.app.auth_database import get_auth_db
from backend.app.database import Base, get_db
from backend.app.models.models import Mouse, Cage, User, GenotypeRecord, TransferLog
from backend.app.models.qiwulab import MouseProfile, CageProfile, Litter, GenotypingBatch, MouseProcedure
from backend.app.routers import qiwulab


PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=')


class QiWuLabWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.engine = create_engine(f'sqlite:///{Path(self.temp.name)/"test.db"}', connect_args={'check_same_thread': False})
        Base.metadata.create_all(self.engine)
        self.sessions = sessionmaker(bind=self.engine)
        self.user = User(username='admin', role='admin', display_name='Admin', is_active=True)
        with self.sessions() as db:
            db.add(User(username='admin', role='admin', hashed_password='unused', is_active=True))
            cage = Cage(cage_code='A1', room='饲养区', strain='Test', gender='M/F')
            db.add(cage)
            db.flush()
            db.add(Mouse(mouse_code='T1', strain='Test', dob=(qiwulab.today()-dt.timedelta(days=21)).isoformat(), cage_id=cage.id, status='在笼', gender='F'))
            db.add(Mouse(mouse_code='T2', strain='Test', dob=(qiwulab.today()-dt.timedelta(days=20)).isoformat(), cage_id=cage.id, status='在笼'))
            db.add(Mouse(mouse_code='OLD', strain='Test', status='死亡'))
            db.commit()
            qiwulab.initialize_qiwulab(db)
        app = FastAPI()
        app.include_router(qiwulab.router)
        def get_session():
            with self.sessions() as db:
                yield db
        app.dependency_overrides[get_db] = get_session
        app.dependency_overrides[get_auth_db] = get_session
        app.dependency_overrides[require_auth] = lambda: self.user
        self.patch = patch.object(qiwulab, 'DATA_DIR', self.temp.name)
        self.patch.start()
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        self.patch.stop()
        self.engine.dispose()
        self.temp.cleanup()

    def draft(self, samples=None, pages=None):
        return {'title':'Test batch','strain':'Test','sampled_at':qiwulab.today().isoformat(),
                'pages': pages or [{'id':'gene-a','gene':'A','image_ids':[],'notes':''}],
                'samples': samples or [{'key':'s1','mouse_id':1,'mouse_code':'T1','gender':'F','results':{'gene-a':'HE'}}]}

    def profile_version(self, mouse_id=1):
        with self.sessions() as db:
            return db.get(Mouse, mouse_id).updated_at.isoformat()

    def test_alive_default_and_age_filters_are_applied_before_pagination(self):
        result = self.client.get('/api/qiwulab/mice', params={'page_size':1}).json()
        self.assertEqual(result['total'], 2)
        self.assertEqual(len(result['items']), 1)
        self.assertEqual(self.client.get('/api/qiwulab/mice', params={'min_days':21}).json()['total'],1)
        self.assertEqual(self.client.get('/api/qiwulab/mice', params={'lifecycle':'dead'}).json()['total'],1)

    def handoff_fixture(self):
        with self.sessions() as db:
            db.add_all([User(username='next', role='researcher', hashed_password='unused', is_active=True),
                        User(username='reader', role='guest', hashed_password='unused', is_active=True)])
            db.get(MouseProfile, 1).responsible = 'admin'
            db.get(MouseProfile, 3).responsible = 'admin'
            m = Mouse(mouse_code='OTHER', strain='Other', status='在笼')
            db.add(m); db.flush()
            db.add(MouseProfile(mouse_id=m.id, responsible='admin'))
            db.add(MouseProcedure(mouse_id=1, purpose='历史处理', operator='admin'))
            db.add(GenotypingBatch(title='已归档', strain='Test', owner='admin', data={'committed':True}, version=1))
            db.commit()
        draft = self.client.put('/api/qiwulab/batches/0', json=self.draft())
        self.assertEqual(draft.status_code, 200, draft.text)
        return draft.json(), {'source_username':'admin','target_username':'next','strains':['Test'],'include_drafts':True}

    def test_handoff_selected_records_and_drafts_preserves_history(self):
        draft, data = self.handoff_fixture()
        preview = self.client.post('/api/qiwulab/responsibility/preview', json=data)
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertEqual((preview.json()['mouse_count'], preview.json()['alive_count'], preview.json()['dead_count'], preview.json()['draft_count']), (2,1,1,1))
        result = self.client.post('/api/qiwulab/responsibility/transfer', json={**data,'preview_token':preview.json()['preview_token']})
        self.assertEqual(result.status_code, 200, result.text)
        with self.sessions() as db:
            self.assertEqual([db.get(MouseProfile,i).responsible for i in (1,2,3,4)], ['next','','next','admin'])
            self.assertEqual(db.query(MouseProcedure).one().operator, 'admin')
            self.assertEqual(db.get(GenotypingBatch,1).owner, 'admin')
            b = db.get(GenotypingBatch,draft['id'])
            self.assertEqual(b.owner, 'next')
            self.assertEqual(b.version, draft['version']+1)
            paths = b.data['data_files']
            snapshot = next(p for p in paths if p.endswith('.json'))
            saved = json.loads((Path(self.temp.name)/snapshot).read_text(encoding='utf-8'))
            self.assertEqual(saved['owner'], 'next')
            log = db.query(TransferLog).filter_by(action_type='负责人交接').one()
            self.assertEqual(log.operator,'admin')
            self.assertEqual(json.loads(log.notes)['mouse_ids'],[1,3])
        self.user.username = 'next'; self.user.role = 'researcher'
        self.assertEqual(self.client.put('/api/qiwulab/mice/1/profile',json={'expected_updated_at':self.profile_version(),'tail_excluded':True}).status_code,200)
        self.assertEqual(self.client.put('/api/qiwulab/mice/1/profile',json={'expected_updated_at':self.profile_version(),'generation':'F3'}).status_code,200)
        self.user.username = 'admin'
        self.assertEqual(self.client.put('/api/qiwulab/mice/1/profile',json={'expected_updated_at':self.profile_version(),'tail_excluded':False}).status_code,403)

    def test_initial_assignment_and_optional_drafts(self):
        draft, data = self.handoff_fixture()
        for source, count in [('',1),('admin',2)]:
            payload={**data,'source_username':source,'include_drafts':False}
            preview=self.client.post('/api/qiwulab/responsibility/preview',json=payload).json()
            self.assertEqual(preview['mouse_count'],count)
            self.assertEqual(preview['draft_count'],0)
            result=self.client.post('/api/qiwulab/responsibility/transfer',json={**payload,'preview_token':preview['preview_token']})
            self.assertEqual(result.status_code,200,result.text)
        with self.sessions() as db:
            self.assertEqual(db.get(GenotypingBatch,draft['id']).owner,'admin')

    def test_handoff_rejects_stale_preview_and_invalid_receiver(self):
        draft, data=self.handoff_fixture()
        for change in [{'target_username':'reader'},{'target_username':'admin'},{'source_username':'missing'},{'strains':[]},{'strains':['Test','Test']}]:
            self.assertEqual(self.client.post('/api/qiwulab/responsibility/preview',json={**data,**change}).status_code,422)
        preview=self.client.post('/api/qiwulab/responsibility/preview',json=data).json()
        with self.sessions() as db:
            db.get(MouseProfile,1).responsible='next'; db.commit()
        self.assertEqual(self.client.post('/api/qiwulab/responsibility/transfer',json={**data,'preview_token':preview['preview_token']}).status_code,409)
        preview=self.client.post('/api/qiwulab/responsibility/preview',json=data).json()
        with self.sessions() as db:
            db.get(GenotypingBatch,draft['id']).version+=1; db.commit()
        self.assertEqual(self.client.post('/api/qiwulab/responsibility/transfer',json={**data,'preview_token':preview['preview_token']}).status_code,409)
        preview=self.client.post('/api/qiwulab/responsibility/preview',json=data).json()
        with self.sessions() as db:
            db.query(User).filter_by(username='next').one().role='guest'; db.commit()
        self.assertEqual(self.client.post('/api/qiwulab/responsibility/transfer',json={**data,'preview_token':preview['preview_token']}).status_code,422)
        with self.sessions() as db:
            self.assertEqual(db.get(MouseProfile,3).responsible,'admin')
            self.assertEqual(db.query(TransferLog).filter_by(action_type='负责人交接').count(),0)

    def test_handoff_requires_admin_and_empty_selection_cannot_commit(self):
        _,data=self.handoff_fixture()
        empty={**data,'strains':['Unknown']}
        preview=self.client.post('/api/qiwulab/responsibility/preview',json=empty).json()
        self.assertEqual(self.client.post('/api/qiwulab/responsibility/transfer',json={**empty,'preview_token':preview['preview_token']}).status_code,422)
        for role in ['guest','researcher']:
            self.user.role=role
            self.assertEqual(self.client.post('/api/qiwulab/responsibility/preview',json=data).status_code,403)
            self.assertEqual(self.client.post('/api/qiwulab/responsibility/transfer',json={**data,'preview_token':'0'*64}).status_code,403)

    def set_team(self, managers, expected=None, strain='Test'):
        return self.client.put('/api/qiwulab/strain-managers',json={'strain':strain,'managers':managers,'expected_managers':expected or []})

    def test_multiple_managers_share_mice_and_batches_with_version_protection(self):
        draft, _ = self.handoff_fixture()
        self.assertEqual(self.set_team(['admin','next']).status_code,200)
        self.user.username='next';self.user.role='researcher'
        self.assertEqual(self.client.get('/api/qiwulab/mice',params={'responsible':'next','lifecycle':'all'}).json()['total'],3)
        self.assertEqual(self.client.put('/api/qiwulab/mice/1/profile',json={'expected_updated_at':self.profile_version(),'tail_excluded':True}).status_code,200)
        self.assertEqual(self.client.put('/api/qiwulab/mice/1/profile',json={'expected_updated_at':self.profile_version(),'generation':'F8'}).status_code,200)
        self.assertEqual(self.client.post('/api/qiwulab/mice/1/procedures',json={'purpose':'共同管理测试'}).status_code,200)
        self.assertEqual(self.client.put('/api/qiwulab/mice/4/profile',json={'generation':'F8'}).status_code,403)
        payload={**self.draft(),'version':draft['version']}
        saved=self.client.put(f'/api/qiwulab/batches/{draft["id"]}',json=payload)
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(saved.json()['owner'],'admin')
        self.assertEqual(self.client.put(f'/api/qiwulab/batches/{draft["id"]}',json=payload).status_code,409)
        self.assertEqual(self.client.put(f'/api/qiwulab/batches/{draft["id"]}',json={**payload,'version':saved.json()['version'],'strain':'Other'}).status_code,403)
        upload=self.client.post(f'/api/qiwulab/batches/{draft["id"]}/pages/gene-a/images',params={'version':saved.json()['version']},files={'file':('test.png',PNG,'image/png')})
        self.assertEqual(upload.status_code,200,upload.text)
        committed=self.client.post(f'/api/qiwulab/batches/{draft["id"]}/commit',json={'version':upload.json()['version']})
        self.assertEqual(committed.status_code,200,committed.text)
        with self.sessions() as db:
            self.assertEqual(db.query(GenotypeRecord).one().op_record,'next')
            for action in ['保存鉴定草稿','上传鉴定胶图','基因鉴定']:
                self.assertEqual(db.query(TransferLog).filter_by(action_type=action).order_by(TransferLog.id.desc()).first().operator,'next')

    def test_team_removal_revokes_shared_access_and_never_grants_guest_write(self):
        draft,_=self.handoff_fixture()
        self.assertEqual(self.set_team(['next']).status_code,200)
        self.user.username='next';self.user.role='guest'
        self.assertEqual(self.client.put('/api/qiwulab/mice/1/profile',json={'expected_updated_at':self.profile_version(),'generation':'F8'}).status_code,403)
        self.assertEqual(self.client.delete(f'/api/qiwulab/batches/{draft["id"]}',params={'version':draft['version']}).status_code,403)
        self.user.username='admin';self.user.role='admin'
        self.assertEqual(self.set_team([],['next']).status_code,200)
        self.user.username='next';self.user.role='researcher'
        self.assertEqual(self.client.put('/api/qiwulab/mice/1/profile',json={'expected_updated_at':self.profile_version(),'generation':'F8'}).status_code,403)
        self.assertEqual(self.client.delete(f'/api/qiwulab/batches/{draft["id"]}',params={'version':draft['version']}).status_code,403)

    def test_team_updates_validate_users_role_and_optimistic_concurrency(self):
        self.handoff_fixture()
        for names in [['reader'],['missing'],['next','next']]:
            self.assertEqual(self.set_team(names).status_code,422)
        self.assertEqual(self.set_team(['next']).status_code,200)
        self.assertEqual(self.set_team(['admin']).status_code,409)
        self.assertEqual(self.set_team(['next'],strain='Other').status_code,200)
        options=self.client.get('/api/qiwulab/options').json()
        self.assertEqual(options['strain_managers'],{'Test':['next'],'Other':['next']})
        self.user.username='next';self.user.role='researcher'
        self.assertEqual(self.set_team(['admin'],['next']).status_code,403)

    def test_handoff_replaces_graduate_in_team_preserving_other_managers(self):
        _,data=self.handoff_fixture()
        self.assertEqual(self.set_team(['admin','next']).status_code,200)
        preview=self.client.post('/api/qiwulab/responsibility/preview',json=data).json()
        self.assertEqual(preview['team_changes'][0]['after'],['next'])
        self.assertEqual(self.set_team(['admin'],['admin','next']).status_code,200)
        self.assertEqual(self.client.post('/api/qiwulab/responsibility/transfer',json={**data,'preview_token':preview['preview_token']}).status_code,409)
        preview=self.client.post('/api/qiwulab/responsibility/preview',json=data).json()
        result=self.client.post('/api/qiwulab/responsibility/transfer',json={**data,'preview_token':preview['preview_token']})
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(self.client.get('/api/qiwulab/options').json()['strain_managers']['Test'],['next'])

    def test_shared_manager_can_delete_draft_but_archived_remains_readonly(self):
        draft,_=self.handoff_fixture()
        self.assertEqual(self.set_team(['next']).status_code,200)
        self.user.username='next';self.user.role='researcher'
        self.assertEqual(self.client.delete(f'/api/qiwulab/batches/{draft["id"]}',params={'version':draft['version']}).status_code,200)
        self.assertEqual(self.client.delete('/api/qiwulab/batches/1',params={'version':1}).status_code,409)

    def test_tail_queue_boundary_and_manual_exclusion(self):
        items = self.client.get('/api/qiwulab/tail-queue').json()
        self.assertEqual([x['mouse_code'] for x in items], ['T1'])
        self.assertEqual(self.client.put('/api/qiwulab/mice/1/profile',json={'expected_updated_at':self.profile_version(),'tail_excluded':True}).status_code,200)
        self.assertEqual(self.client.get('/api/qiwulab/tail-queue').json(), [])

    def test_guest_cannot_mutate_and_researcher_cannot_edit_anothers_mouse(self):
        self.user.role='guest'
        self.assertEqual(self.client.put('/api/qiwulab/mice/1/profile',json={'expected_updated_at':self.profile_version(),'generation':'F2'}).status_code,403)
        self.user.role='researcher'
        self.user.username='other'
        with self.sessions() as db:
            db.get(MouseProfile,1).responsible='admin';db.commit()
        self.assertEqual(self.client.post('/api/qiwulab/mice/1/procedures',json={'purpose':'test'}).status_code,403)

    def test_procedure_records_removal_without_approval(self):
        self.assertEqual(self.set_team(['admin']).status_code,200)
        self.user.role='researcher'
        response=self.client.post('/api/qiwulab/mice/1/procedures',json={'purpose':'实验A','removed_at':'2026-01-01T09:30:00','notes':'实际带出'})
        self.assertEqual(response.status_code,200,response.text)
        with self.sessions() as db:
            self.assertIsNone(db.get(Mouse,1).cage_id)
            self.assertEqual(db.get(Mouse,1).status,'出笼')

    def test_shared_racks_have_9_by_8_positions_and_no_room_capacity_limit(self):
        housing=self.client.get('/api/qiwulab/housing').json()
        self.assertEqual([(r['rows'],r['columns']) for r in housing['racks']],[(9,8),(9,8)])
        self.assertEqual(housing['room_capacity'],{})
        r=self.client.put('/api/qiwulab/racks/1',json={'room':'饲养区','name':'A 架','rows':3,'columns':11})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.client.put('/api/qiwulab/cages/1/placement',json={'rack_id':1,'position':0}).status_code,200)
        r=self.client.put('/api/qiwulab/racks/1',json={'room':'饲养区','name':'A 架','rows':2,'columns':11})
        self.assertEqual(r.status_code,409)
        self.assertEqual(self.client.put('/api/qiwulab/racks/2',json={'room':'饲养区','name':'B 架','rows':9,'columns':8}).status_code,200)
        c=self.client.put('/api/qiwulab/cages/0',json={'room':'饲养区','cage_code':'A2'}).json()
        self.assertEqual(self.client.put(f'/api/qiwulab/cages/{c["id"]}/placement',json={'rack_id':1,'position':0}).status_code,409)
        self.assertEqual(self.client.put('/api/qiwulab/cages/1/placement',json={'rack_id':1,'position':99}).status_code,422)

    def test_multi_gene_draft_and_archive_are_separate_and_idempotent(self):
        pages=[{'id':f'g{i}','gene':f'Gene{i}','image_ids':[]} for i in range(5)]
        sample={'key':'s','mouse_id':1,'mouse_code':'T1','results':{f'g{i}':f'value{i}' for i in range(5)}}
        b=self.client.put('/api/qiwulab/batches/0',json=self.draft([sample],pages)).json()
        with self.sessions() as db:self.assertEqual(db.get(MouseProfile,1).gene_results,{})
        r=self.client.post(f'/api/qiwulab/batches/{b["id"]}/commit',json={'version':b['version']})
        self.assertEqual(r.status_code,200,r.text)
        with self.sessions() as db:
            self.assertEqual(len(db.get(MouseProfile,1).gene_results),5)
            self.assertEqual(db.query(GenotypeRecord).count(),1)
        self.assertEqual(self.client.post(f'/api/qiwulab/batches/{b["id"]}/commit',json={'version':r.json()['version']}).status_code,409)

    def test_conflicting_draft_version_rejected(self):
        data=self.draft()
        b=self.client.put('/api/qiwulab/batches/0',json=data).json()
        data['version']=b['version']
        self.assertEqual(self.client.put(f'/api/qiwulab/batches/{b["id"]}',json=data).status_code,200)
        self.assertEqual(self.client.put(f'/api/qiwulab/batches/{b["id"]}',json=data).status_code,409)

    def test_future_sampling_date_cannot_hide_a_due_mouse(self):
        tomorrow = (qiwulab.today()+dt.timedelta(days=1)).isoformat()
        response = self.client.put('/api/qiwulab/mice/1/profile',json={'expected_updated_at':self.profile_version(),'tail_sampled_at':tomorrow})
        self.assertEqual(response.status_code,422)
        self.assertEqual([m['mouse_code'] for m in self.client.get('/api/qiwulab/tail-queue').json()],['T1'])

    def test_additional_gene_does_not_create_empty_legacy_record(self):
        self.assertEqual(self.client.put('/api/qiwulab/settings',json={'tail_age_days':21,'strain_genes':{'Test':['A','B','C','D']}}).status_code,200)
        data=self.draft(pages=[{'id':'gene-a','gene':'D','image_ids':[]}])
        b=self.client.put('/api/qiwulab/batches/0',json=data).json()
        response=self.client.post(f'/api/qiwulab/batches/{b["id"]}/commit',json={'version':b['version']})
        self.assertEqual(response.status_code,200,response.text)
        with self.sessions() as db:
            self.assertEqual(db.get(MouseProfile,1).gene_results,{'D':'HE'})
            rec = db.query(GenotypeRecord).one()
            self.assertIn('"D": "HE"', rec.notes)

    def test_uploaded_image_keeps_its_strain_and_gene_identity(self):
        data=self.draft()
        b=self.client.put('/api/qiwulab/batches/0',json=data).json()
        uploaded=self.client.post(f'/api/qiwulab/batches/{b["id"]}/pages/gene-a/images',params={'version':b['version']},files={'file':('gel.png',PNG,'image/png')}).json()
        data['version']=uploaded['version']
        data['pages'][0]['image_ids']=[uploaded['images'][0]['id']]
        data['strain']='Another strain'
        self.assertEqual(self.client.put(f'/api/qiwulab/batches/{b["id"]}',json=data).status_code,409)
        data['strain']='Test'
        data['pages'][0]['gene']='Another gene'
        self.assertEqual(self.client.put(f'/api/qiwulab/batches/{b["id"]}',json=data).status_code,409)
        data['pages'][0]['gene']='A'
        self.assertEqual(self.client.put(f'/api/qiwulab/batches/{b["id"]}',json=data).status_code,200)

    def test_litter_numbering_updates_count_and_duplicate_tag_rolls_back(self):
        litter=self.client.post('/api/qiwulab/litters',json={'cage_id':1,'birth_date':'2026-01-01','count':2,'strain':'Test'}).json()
        samples=[{'key':str(i),'litter_id':litter['id'],'mouse_code':f'NEW{i}','gender':'M','dob':'2026-01-01','cage_id':1,'results':{'gene-a':'WT'}} for i in range(2)]
        b=self.client.put('/api/qiwulab/batches/0',json=self.draft(samples)).json()
        r=self.client.post(f'/api/qiwulab/batches/{b["id"]}/commit',json={'version':b['version']})
        self.assertEqual(r.status_code,200,r.text)
        with self.sessions() as db:self.assertEqual(db.get(Litter,litter['id']).tagged_count,2)
        samples=[{'key':'a','mouse_code':'ROLLBACK','dob':'2026-01-01','results':{'gene-a':'WT'}}, {'key':'b','mouse_code':'T1','dob':'2026-01-01','results':{'gene-a':'WT'}}]
        b=self.client.put('/api/qiwulab/batches/0',json=self.draft(samples)).json()
        self.assertEqual(self.client.post(f'/api/qiwulab/batches/{b["id"]}/commit',json={'version':b['version']}).status_code,409)
        with self.sessions() as db:self.assertIsNone(db.query(Mouse).filter_by(mouse_code='ROLLBACK').first())

    def test_image_upload_path_safety_and_persistence(self):
        data=self.draft(pages=[{'id':'gene-a','gene':'../CON:Gene','image_ids':[]}])
        data['strain']='../../miR/223'
        b=self.client.put('/api/qiwulab/batches/0',json=data).json()
        url=f'/api/qiwulab/batches/{b["id"]}/pages/gene-a/images?version={b["version"]}'
        self.assertEqual(self.client.post(url,files={'file':('x.svg',b'<svg/>','image/svg+xml')}).status_code,422)
        r=self.client.post(url,files={'file':('gel.png',PNG,'image/png')})
        self.assertEqual(r.status_code,200,r.text)
        image=r.json()['images'][0]
        self.assertTrue((Path(self.temp.name)/image['path']).resolve().is_relative_to(Path(self.temp.name).resolve()))
        self.assertEqual(self.client.get(f'/api/qiwulab/images/{image["id"]}').content,PNG)

    def test_partial_null_and_untested_genes_preserve_existing_results(self):
        with self.sessions() as db:
            db.get(MouseProfile,1).gene_results={'A':'HO','B':'WT'};db.commit()
        data=self.draft(pages=[{'id':'a','gene':'A'},{'id':'b','gene':'B'},{'id':'c','gene':'C'}])
        data['samples'][0]['results']={'a':None,'b':'未鉴定','c':'HE'}
        batch=self.client.put('/api/qiwulab/batches/0',json=data).json()
        response=self.client.post(f'/api/qiwulab/batches/{batch["id"]}/commit',json={'version':batch['version']})
        self.assertEqual(response.status_code,200,response.text)
        with self.sessions() as db:
            self.assertEqual(db.get(MouseProfile,1).gene_results,{'A':'HO','B':'WT','C':'HE'})
        saved=response.json()
        document=json.loads((Path(self.temp.name)/saved['data_files'][0]).read_text(encoding='utf-8'))
        self.assertTrue(document['committed'])
        self.assertIsNone(document['samples'][0]['results']['a'])
        self.assertEqual(document['samples'][0]['results']['b'],'未鉴定')

    def test_all_untested_samples_can_be_recorded_without_fabricating_results(self):
        data=self.draft();data['samples'][0]['results']={}
        batch=self.client.put('/api/qiwulab/batches/0',json=data).json()
        response=self.client.post(f'/api/qiwulab/batches/{batch["id"]}/commit',json={'version':batch['version']})
        self.assertEqual(response.status_code,200,response.text)
        with self.sessions() as db:
            self.assertEqual(db.get(MouseProfile,1).gene_results,{'A':''})
            self.assertEqual(db.query(GenotypeRecord).count(),0)
            self.assertIsNone(db.get(Mouse,1).test_date)

    def test_images_and_data_follow_recorded_date_and_date_changes(self):
        data=self.draft();data['recorded_on']='2026-01-02'
        batch=self.client.put('/api/qiwulab/batches/0',json=data).json()
        uploaded=self.client.post(f'/api/qiwulab/batches/{batch["id"]}/pages/gene-a/images',params={'version':batch['version']},files={'file':('gel.png',PNG,'image/png')}).json()
        self.assertEqual(uploaded['archive_directory'],'鼠尾鉴定/Test/2026-01-02')
        old_files=uploaded['data_files']+[uploaded['images'][0]['path']]
        for name in old_files:self.assertTrue((Path(self.temp.name)/name).is_file())
        data['version']=uploaded['version'];data['recorded_on']='2026-01-03'
        data['pages'][0]['image_ids']=[uploaded['images'][0]['id']]
        response=self.client.put(f'/api/qiwulab/batches/{batch["id"]}',json=data)
        self.assertEqual(response.status_code,200,response.text)
        changed=response.json()
        self.assertEqual(changed['archive_directory'],'鼠尾鉴定/Test/2026-01-03')
        for name in old_files:self.assertFalse((Path(self.temp.name)/name).exists())
        self.assertEqual(self.client.get(f'/api/qiwulab/images/{uploaded["images"][0]["id"]}').content,PNG)
        csv=(Path(self.temp.name)/changed['data_files'][1]).read_text(encoding='utf-8-sig')
        self.assertIn('T1',csv);self.assertIn('2026-01-03',csv)

    def test_draft_deletion_checks_owner_version_and_removes_only_its_files(self):
        b=self.client.put('/api/qiwulab/batches/0',json=self.draft()).json()
        uploaded=self.client.post(f'/api/qiwulab/batches/{b["id"]}/pages/gene-a/images',params={'version':b['version']},files={'file':('gel.png',PNG,'image/png')}).json()
        other=self.client.put('/api/qiwulab/batches/0',json=self.draft()).json()
        endpoint=f'/api/qiwulab/batches/{b["id"]}'
        self.user.role='guest'
        self.assertEqual(self.client.delete(endpoint,params={'version':uploaded['version']}).status_code,403)
        self.user.role='researcher';self.user.username='other'
        self.assertEqual(self.client.delete(endpoint,params={'version':uploaded['version']}).status_code,403)
        self.user.role='admin';self.user.username='admin'
        self.assertEqual(self.client.delete(endpoint,params={'version':b['version']}).status_code,409)
        response=self.client.delete(endpoint,params={'version':uploaded['version']})
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['file_cleanup_pending'],[])
        self.assertEqual(self.client.get(endpoint).status_code,404)
        self.assertEqual(self.client.get(f'/api/qiwulab/images/{uploaded["images"][0]["id"]}').status_code,404)
        for name in uploaded['data_files']+[uploaded['images'][0]['path']]:self.assertFalse((Path(self.temp.name)/name).exists())
        for name in other['data_files']:self.assertTrue((Path(self.temp.name)/name).is_file())
        with self.sessions() as db:
            self.assertEqual(db.get(MouseProfile,1).gene_results,{})
            self.assertEqual(db.query(Mouse).count(),3)
        committed=self.client.post(f'/api/qiwulab/batches/{other["id"]}/commit',json={'version':other['version']}).json()
        self.assertEqual(self.client.delete(f'/api/qiwulab/batches/{other["id"]}',params={'version':committed['version']}).status_code,409)
        new=self.client.put('/api/qiwulab/batches/0',json=self.draft()).json()
        self.assertGreater(new['id'],other['id'])


if __name__ == '__main__':
    unittest.main()
