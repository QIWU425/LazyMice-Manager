import base64
import copy
import hashlib
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import HTTPException

from backend.tests import test_qiwulab_workspace as fixtures
from backend.app.models.models import Mouse, GenotypeRecord
from backend.app.models.qiwulab import GenotypingBatch, GenotypingImage, MouseProfile, WorkPlan, LabConfig, GelBoard
from backend.app.routers import gel_boards

URL = '/api/qiwulab/gel-boards'
PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII=')


class GelBoardTests(unittest.TestCase):
    def setUp(self):
        fixtures.QiWuLabWorkspaceTests.setUp(self)
        self.client.app.include_router(gel_boards.router)
        with self.sessions() as db:
            db.add(Mouse(mouse_code='B4', strain='Beta', status='在笼', gender='M'))
            db.get(MouseProfile,1).gene_results = {'G':'HE','Keep':'WT'}
            db.add(LabConfig(key='strain-managers', value={'Test':['owner'],'Beta':['owner']}))
            db.commit()
        self.selection = [dict(id=1,mouse_code='T1',strain='Test'), dict(id=2,mouse_code='T2',strain='Test'),
                          dict(id=4,mouse_code='B4',strain='Beta')]

    def tearDown(self):
        fixtures.QiWuLabWorkspaceTests.tearDown(self)

    def start(self):
        response = self.client.post(URL,json={'samples':self.selection})
        self.assertEqual(response.status_code,200,response.text)
        self.url = URL+'/'+response.json()['id']
        response = self.client.post(self.url+'/sources?version=1',files={'file':('gel.png',PNG)})
        self.assertEqual(response.status_code,200,response.text)
        self.board=response.json()
        self.doc=self.board['document']
        self.doc['order']=[2,1,4]
        self.assertEqual(self.doc['targets'], [])
        self.doc['targets']=[dict(strain='Test',gene='G'),dict(strain='Beta',gene='Q')]
        a=self.doc['pieces'][0]
        a.update(strain='Test',gene='G',locked=True,
                 bands=[dict(label='WT',size='500'),dict(label='HE',size='500+300'),dict(label='KO',size='300')],
                 lanes=[
            dict(id='m',role='Marker',x=.1,width=.1),
            dict(id='second',mouse_id=2,x=.4,width=.2,result='HE'),
            dict(id='first',mouse_id=1,x=.7,width=.2,result='KO')])
        b=copy.deepcopy(a)
        b.update(id='other',strain='Beta',gene='Q',lanes=[dict(id='a',mouse_id=4,x=.5,width=.2,result='WT')])
        self.doc['pieces'].append(b)

    def save(self,version=2,images=True):
        files=[('slices',(p['id']+'.png',PNG)) for p in self.doc['pieces']] if images else None
        return self.client.put(self.url,params={'version':version},data={'document':json.dumps(self.doc)},files=files)

    def archive(self,overwrite=True):
        return self.client.post(self.url+'/archive',params={'version':3,'overwrite':overwrite},
                                files={'sheet':('sheet.png',PNG)})

    def test_round_trip_and_archive_two_strains(self):
        self.start()
        res=self.save()
        self.assertEqual(res.status_code,200,res.text)
        self.assertEqual(self.save().status_code,409)
        self.assertEqual(self.client.get(self.url).json()['document']['order'],[2,1,4])
        self.assertEqual(self.client.get(self.url+'/images/'+self.board['sources'][0]['id']).content,PNG)
        self.assertEqual(self.archive(False).status_code,409)
        with self.sessions() as db:
            self.assertEqual(db.query(GenotypingBatch).count(),0)
            self.assertEqual(db.get(MouseProfile,1).gene_results,{'G':'HE','Keep':'WT'})
        result=self.archive()
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(self.archive().status_code,409)
        self.assertEqual(self.client.get(self.url+'/images/sheet').content,PNG)
        root = Path(self.temp.name)
        manifest = json.loads(next(root.rglob('来源索引.json')).read_text('utf-8'))
        self.assertEqual(manifest['archive']['sheet_sha256'],hashlib.sha256(PNG).hexdigest())
        self.assertEqual(len(manifest['slices']),2)
        for image in [*manifest['sources'],*manifest['slices'].values()]:
            self.assertEqual(hashlib.sha256((root/image['path']).read_bytes()).hexdigest(),image['sha256'])
        with self.sessions() as db:
            self.assertEqual(db.query(WorkPlan).count(),0)
            self.assertEqual(db.query(GenotypingBatch).count(),2)
            self.assertEqual(db.query(GenotypingImage).count(),2)
            self.assertEqual(db.query(GenotypeRecord).count(),3)
            self.assertEqual(db.get(MouseProfile,1).gene_results,{'G':'KO','Keep':'WT'})
            self.assertEqual(db.get(MouseProfile,4).gene_results,{'Q':'WT'})
            self.assertIsNone(db.get(MouseProfile,2).tail_sampled_at)
            a=db.query(GenotypingBatch).filter_by(strain='Test').one()
            self.assertTrue(a.data['committed'])
            self.assertEqual([s['mouse_id'] for s in a.data['samples']],[2,1])
            self.assertEqual(a.data['gel_slices'][0]['lanes'][0]['role'],'Marker')
            self.assertEqual(a.data['gel_slices'][0]['bands'][1]['size'],'500+300')
            self.assertIn('HE 500+300 bp',a.data['pages'][0]['notes'])
            for path in a.data['_files']:
                self.assertTrue((Path(self.temp.name)/path).is_file())

    def test_select_two_of_four_targets_and_keep_other_results(self):
        with self.sessions() as db:
            db.get(LabConfig,'settings').value = {
                'strain_genes': {'Test':['Keep','G','NotSelected','Fourth']},'tail_age_days':21}
            db.get(MouseProfile,1).gene_results={'Keep':'WT','G':'HE','NotSelected':'HE'}
            db.commit()
        self.start()
        self.assertEqual(self.board['samples'][0]['genes'],['Keep','G','NotSelected','Fourth'])
        # The same mice can be read on another target. Page order follows
        # the explicit selection even when the images arrived in reverse.
        fourth=copy.deepcopy(self.doc['pieces'][0])
        fourth.update(id='fourth',gene='Fourth')
        fourth['lanes'][2]['result']='WT'
        self.doc['pieces'].append(fourth)
        self.doc['targets'].insert(0,dict(strain='Test',gene='Fourth'))
        self.assertEqual(self.save().status_code,200)
        self.assertEqual(self.client.get(self.url).json()['document']['targets'],self.doc['targets'])
        archived=self.archive()
        self.assertEqual(archived.status_code,200,archived.text)
        with self.sessions() as db:
            batch=db.query(GenotypingBatch).filter_by(strain='Test').one()
            self.assertEqual([p['gene'] for p in batch.data['pages']],['Fourth','G'])
            self.assertEqual(db.get(MouseProfile,1).gene_results,
                             {'Keep':'WT','G':'KO','NotSelected':'HE','Fourth':'WT'})
            self.assertEqual(db.get(MouseProfile,2).gene_results['Fourth'],'HE')
            self.assertEqual(db.query(WorkPlan).count(),0)
        index=json.loads(next(Path(self.temp.name).rglob('来源索引.json')).read_text('utf-8'))
        self.assertEqual(index['document']['targets'],self.doc['targets'])

    def test_custom_gene_must_not_take_an_unselected_positional_column(self):
        with self.sessions() as db:
            db.get(LabConfig,'settings').value={'strain_genes':{},'tail_age_days':21}
            mouse=db.get(Mouse,4)
            mouse.genotype_1,mouse.genotype_2='KO','HE'
            db.commit()
        self.start()
        self.assertEqual(self.board['samples'][2]['results'],{'基因1':'KO','基因2':'HE'})
        self.assertEqual(self.save().status_code,200)
        archived=self.archive()
        self.assertEqual(archived.status_code,200,archived.text)
        with self.sessions() as db:
            mouse=db.get(Mouse,4)
            self.assertEqual((mouse.genotype_1,mouse.genotype_2),('KO','HE'))
            self.assertEqual(db.get(MouseProfile,4).gene_results,{'基因1':'KO','基因2':'HE','Q':'WT'})

    def test_legacy_second_target_only_updates_second_column_and_its_bound_mouse(self):
        with self.sessions() as db:
            db.get(LabConfig,'settings').value={'strain_genes':{},'tail_age_days':21}
            mouse=db.get(Mouse,2)
            mouse.genotype_1,mouse.genotype_2='KO','HE'
            db.commit()
        self.start()
        other=copy.deepcopy(self.doc['pieces'][0])
        other.update(id='secondOnly',gene='基因2',
                     lanes=[dict(id='oneCall',mouse_id=2,x=.5,width=.2,result='WT')])
        self.doc['pieces'][0]['lanes'][1]['result']=''
        self.doc['pieces'].append(other)
        self.doc['targets'].insert(0,dict(strain='Test',gene='基因2'))
        self.assertEqual(self.save().status_code,200)
        archived=self.archive()
        self.assertEqual(archived.status_code,200,archived.text)
        with self.sessions() as db:
            mouse=db.get(Mouse,2)
            self.assertEqual((mouse.genotype_1,mouse.genotype_2),('KO','WT'))
            self.assertEqual(db.get(MouseProfile,2).gene_results,{'基因1':'KO','基因2':'WT'})
            self.assertEqual(db.get(MouseProfile,1).gene_results,{'G':'KO','Keep':'WT'})

    def test_targets_without_images_survive_upload_and_append(self):
        data=self.client.post(URL,json={'samples':self.selection[:1]}).json()
        url=URL+'/'+data['id']
        doc=data['document']
        doc['targets']=[dict(strain='Test',gene=g) for g in ['G','Other']]
        self.assertEqual(self.client.put(url+'?version=1',data={'document':json.dumps(doc)}).status_code,200)
        appended=self.client.post(url+'/samples?version=2',json={'samples':self.selection[1:]})
        self.assertEqual(appended.json()['document']['targets'],doc['targets'])
        uploaded=self.client.post(url+'/sources?version=3',files={'file':('gel.png',PNG)})
        self.assertEqual(uploaded.json()['document']['targets'],doc['targets'])
        self.assertEqual(uploaded.json()['document']['pieces'][0]['gene'],'')

    def test_unselected_mismatched_and_incomplete_targets_are_rejected(self):
        self.start()
        original=self.doc['targets']
        for bad in [[],original[1:],original+[original[0]],
                    original+[dict(strain='unknown',gene='C')],
                    original+[dict(strain='Test',gene='  ')],
                    original+[dict(strain='Test',gene=str(n)) for n in range(20)]]:
            self.doc['targets']=bad
            self.assertEqual(self.save().status_code,422,bad)
        self.doc['targets']=original+[dict(strain='Test',gene='Missing')]
        self.assertEqual(self.save().status_code,200)
        failed=self.archive()
        self.assertEqual(failed.status_code,422)
        self.assertIn('Missing',failed.json()['detail'])
        with self.sessions() as db:
            self.assertEqual(db.query(GenotypingBatch).count(),0)
            self.assertEqual(db.get(MouseProfile,1).gene_results['G'],'HE')
        self.doc['targets']=original
        self.assertEqual(self.save(3,False).status_code,200)

    def test_cross_strain_and_duplicate_and_control_rejected(self):
        self.start()
        lane=self.doc['pieces'][0]['lanes'][2]
        for change in (dict(mouse_id=4),dict(mouse_id=2),dict(mouse_id=1,role='PC'),
                       dict(role='mouse',x=.4),dict(x=.7,mouse_id=None)):
            lane.update(change)
            self.assertEqual(self.save().status_code,422)
        self.assertEqual(self.client.get(self.url).json()['version'],2)

    def test_attachment_and_permissions(self):
        self.user.role='researcher'
        self.user.username='owner'
        self.start()
        self.assertEqual(self.save(images=False).status_code,422)
        self.assertEqual(self.save().status_code,200)
        self.doc['pieces'][0]['rotation']=4
        self.assertEqual(self.save(3,False).status_code,422)
        self.doc['pieces'][0]['rotation']=0
        self.assertEqual(self.save(3,False).status_code,200)
        with self.sessions() as db:
            db.get(LabConfig,'strain-managers').value={'Test':['owner']}
            db.commit()
        self.assertEqual(self.client.get(self.url).status_code,404)
        self.assertEqual(self.client.get(self.url+'/images/'+self.board['sources'][0]['id']).status_code,404)
        self.assertEqual(self.client.get(URL).json(),[])

    def test_concurrent_result_change_never_overwritten(self):
        self.start()
        self.assertEqual(self.save().status_code,200)
        with self.sessions() as db:
            db.get(MouseProfile,1).gene_results={'G':'WT'}
            db.commit()
        self.assertEqual(self.archive().status_code,409)

    def test_second_strain_failure_rolls_back_first(self):
        self.start()
        self.assertEqual(self.save().status_code,200)
        real=gel_boards.build_batch
        def build(*args):
            if args[3]=='Beta':
                raise HTTPException(409,'simulated write conflict')
            return real(*args)
        with patch.object(gel_boards,'build_batch',side_effect=build):
            self.assertEqual(self.archive().status_code,409)
        with self.sessions() as db:
            self.assertEqual(db.query(GenotypingBatch).count(),0)
            self.assertIsNone(db.query(GelBoard).one().archive)
            self.assertEqual(db.get(MouseProfile,1).gene_results['G'],'HE')
        self.assertFalse(list(Path(self.temp.name).rglob('鉴定批次_*')))
        self.assertEqual(self.archive().status_code,200)

    def test_bad_image_keeps_the_current_draft(self):
        self.start()
        for raw in [PNG[:30], PNG[:45]+b'bad'+PNG[48:], b'\xff\xd8\xff'+bytes(30),
                    b'RIFF'+bytes(4)+b'WEBP'+bytes(30), PNG[:16]+(20000).to_bytes(4)+PNG[20:]]:
            response = self.client.post(self.url+'/sources?version=2',files={'file':('gel.png',raw)})
            self.assertEqual(response.status_code,422)
        self.assertEqual(self.client.get(self.url).json()['source_count'],1)
        self.assertEqual(self.save().status_code,200)

    def test_changed_image_rejects_whole_archive(self):
        self.start()
        self.assertEqual(self.save().status_code,200)
        for glob in ['原胶_*.png','切片_*.png']:
            path = next(Path(self.temp.name).rglob(glob))
            original = path.read_bytes()
            path.write_bytes(original+b'changed')
            self.assertEqual(self.archive().status_code,409)
            path.write_bytes(original)
        with self.sessions() as db:
            self.assertEqual(db.query(GenotypingBatch).count(),0)
            self.assertEqual(db.query(GenotypeRecord).count(),0)
            self.assertEqual(db.get(MouseProfile,1).gene_results['G'],'HE')
        self.assertEqual(self.archive().status_code,200)

    def test_rotated_frames_validate_and_preserve_manual_calls(self):
        self.start()
        left, right = self.doc['pieces']
        # A beta 1 piece has the old fixed-bounds rotation and no step list.
        right.pop('steps', None)
        right.pop('expanded', None)
        right['rotation'] = 4
        left.update(rotation=90, expanded=True, steps=[
            dict(rotation=-3.1, expanded=True, crop=[.08, .2, .82, .6])
        ])
        left['bands'] = [dict(label='Y/+',size='123'), dict(label='Y/-',size='456')]
        left['lanes'][1]['result'] = 'Y/+'
        left['lanes'][2]['result'] = 'Y/-'
        for value in (181, -181):
            left['rotation'] = value
            self.assertEqual(self.save().status_code,422)
        left['rotation'] = 90
        left['steps'][0]['crop'][0] = .6
        self.assertEqual(self.save().status_code,422)
        left['steps'][0]['crop'][0] = .08
        self.assertEqual(self.save().status_code,200)
        current = self.client.get(self.url).json()['document']['pieces']
        self.assertTrue(current[0]['expanded'])
        self.assertEqual(current[0]['rotation'],90)
        self.assertEqual(current[0]['steps'],left['steps'])
        self.assertFalse(current[1]['expanded'])
        self.assertEqual(current[1]['steps'],[])
        left['steps'][0]['rotation'] = 1
        self.assertEqual(self.save(3,False).status_code,422)
        self.assertEqual(self.archive().status_code,200)
        with self.sessions() as db:
            self.assertEqual(db.get(MouseProfile,1).gene_results['G'],'Y/-')
            self.assertEqual(db.get(MouseProfile,2).gene_results['G'],'Y/+')
            batch=db.query(GenotypingBatch).filter_by(strain='Test').one()
            self.assertEqual(batch.data['gel_slices'][0]['rotation'],90)
            self.assertEqual(batch.data['gel_slices'][0]['steps'],current[0]['steps'])

    def test_band_template_scope_revision_and_archive_snapshot(self):
        self.start()
        path=self.url+'/band-template'
        scope=dict(strain='Test',gene='G')
        first=self.doc['pieces'][0]['bands']
        self.assertEqual(self.client.get(path,params=scope).json(),dict(bands=[],revision=0))
        params=dict(**scope,revision=0,bands=first)
        saved=self.client.put(path,json=params)
        self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(self.client.put(path,json=params).status_code,409)
        again=self.client.post(URL,json={'samples':self.selection}).json()
        other=URL+'/'+again['id']+'/band-template'
        self.assertEqual(self.client.get(other,params=scope).json(),dict(bands=first,revision=1))
        for different in [dict(strain='Beta',gene='G'),dict(strain='Test',gene='Q')]:
            self.assertEqual(self.client.get(other,params=different).json()['bands'],[])
        self.assertEqual(self.client.get(other,params=dict(strain='Unknown',gene='G')).status_code,422)
        self.user.username='other'
        self.assertEqual(self.client.get(other,params=scope).json()['bands'],[])
        self.user.username='admin'
        self.assertEqual(self.save().status_code,200)
        self.assertEqual(self.archive().status_code,200)
        self.assertEqual(self.client.put(path,json=dict(params,revision=1)).status_code,409)
        self.assertEqual(self.client.put(other,json=dict(params,revision=1,bands=[first[0]])).status_code,200)
        self.assertEqual(self.client.get(self.url).json()['document']['pieces'][0]['bands'],first)

    def test_required_band_sizes_and_missing_call_are_checked(self):
        self.start()
        p=self.doc['pieces'][0]
        good=p['bands']
        for invalid in [[],[good[0]],[good[0],dict(label='wt',size='1')],
                        *[[dict(label='HE',size=n)] for n in ('','0','-1','1++2','1+','?','12bp')]]:
            p['bands']=invalid
            self.assertEqual(self.save().status_code,422,invalid)
            if invalid!=[good[0]]:
                result=self.client.put(self.url+'/band-template',json=dict(
                    strain='Test',gene='G',bands=invalid,revision=0))
                self.assertEqual(result.status_code,422,invalid)
        p['bands']=good
        self.assertEqual(self.save().status_code,200)
        p['bands'][0]['size']='123'
        self.assertEqual(self.save(3,False).status_code,200)

    def test_legacy_draft_can_be_read_but_needs_references_before_archive(self):
        self.start()
        self.assertEqual(self.save().status_code,200)
        with self.sessions() as db:
            row=db.get(GelBoard,self.board['id'])
            doc=copy.deepcopy(row.document)
            doc.pop('targets', None)
            for piece in doc['pieces']:
                for field in ('bands','expanded','steps'):
                    piece.pop(field,None)
                piece['reference']='old text'
            row.document=doc
            db.commit()
        self.assertEqual(self.client.get(self.url).json()['document']['pieces'][0]['reference'],'old text')
        self.assertEqual(self.client.get(self.url).json()['document']['targets'], self.doc['targets'])
        self.assertEqual(self.archive().status_code,422)
        self.assertEqual(self.save(3,False).status_code,200)

    def test_stale_or_ineligible_selection(self):
        for row in [dict(id=1,mouse_code='T0',strain='Test'),dict(id=3,mouse_code='OLD',strain='Test')]:
            self.assertEqual(self.client.post(URL,json={'samples':[row]}).status_code,409)
        self.assertEqual(self.client.post(URL,json={'samples':self.selection*2}).status_code,422)
