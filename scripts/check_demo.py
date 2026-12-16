"""Local HTTP regression checks against a clean, temporary pair of databases.

Run from the project root with the project's Python environment.
This script intentionally never accepts a database path.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import os
from pathlib import Path
import secrets
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from launch import initialize
initialize()
from fastapi import HTTPException
from fastapi.testclient import TestClient
import openpyxl


def run(flow, folder):
    password = secrets.token_urlsafe(22)
    os.environ.update(DATA_DIR=str(folder), SECRET_KEY=secrets.token_urlsafe(36),
                      ADMIN_PASSWORD=password, QIWULAB_PROCESSING_BACKUP_DIR='',
                      QIWULAB_EPHEMERAL='1' if flow == 'local' else '0')
    from backend.app.main import app
    from backend.app.database import SessionLocal
    from backend.app.auth_database import AuthSessionLocal
    from backend.app.models.models import User, Mouse, Cage, GenotypeRecord, Claimer
    from backend.app.models.qiwulab import LabConfig, MouseProfile, Litter, WorkPlan, DutyDay
    from backend.app.models.breeding import BreedingCycle, BreedingLitterLink
    from backend.app.services.standard_book import BOOK_NAMES, TEMPLATE_DIR
    from backend.app.services.lab_time import lab_today
    from backend.app.services.ear_boxes import read_boxes
    from backend.app.services.standard_import import IMPORT_KEY

    prefix = '/api/import-export'
    demo_path = prefix + '/standard/demo'
    passwords = {'admin': password}
    if flow == 'local':
        app.state.demo_passwords = passwords
    raw = (TEMPLATE_DIR / BOOK_NAMES['demo']).read_bytes()
    blank = (TEMPLATE_DIR / BOOK_NAMES['blank']).read_bytes()

    def login(user, pw):
        result = client.post('/api/auth/login', json={'username':user,'password':pw})
        assert result.status_code == 200, (user, result.status_code)
        return {'Authorization': 'Bearer ' + result.json()['access_token']}

    def change(*changes, content=raw):
        wb = openpyxl.load_workbook(BytesIO(content))
        for name, cell, value in changes:
            wb[name][cell] = value
        out = BytesIO()
        wb.save(out)
        wb.close()
        return out.getvalue()

    def upload(payload):
        return client.post(prefix + '/upload', files={'files':('renamed.xlsx', payload)}, headers=admin)

    def clean():
        with SessionLocal() as db, AuthSessionLocal() as auth:
            for m in (Mouse,Cage,MouseProfile,GenotypeRecord,BreedingCycle,Litter,WorkPlan):
                assert db.query(m).count() == 0, m.__name__
            assert not db.get(LabConfig, IMPORT_KEY)
            assert db.query(Claimer).filter(Claimer.name != '安乐死').count() == 0
            assert auth.query(User).count() == 1

    with TestClient(app) as client:
        assert client.get('/api/health').json()['system'] == 'LazyMice-Manager'
        assert client.get('/api/settings/public').json().get('demo', False) == (flow == 'local')
        assert client.get('/').status_code == 200
        assert client.get(demo_path).status_code == 401
        admin = login('admin',password)
        assert client.get(demo_path,headers=admin).content == raw
        assert client.get(prefix + '/standard/blank',headers=admin).content == blank
        if flow == 'starter':
            clean()
            sample = (TEMPLATE_DIR / 'LazyMice-Manager-Starter.xlsx').read_bytes()
            assert upload(change(('小鼠', 'D4', None), content=sample)).status_code == 422
            clean()
            result = upload(sample)
            assert result.status_code == 200, result.text[:180]
            payload = result.json()
            assert payload['standard'] and not payload['demo']
            assert payload['details']['report']['summary']['added'] == 10
            assert payload['details']['genotypes_imported'] == 1
            assert upload(sample).status_code == 409
            with SessionLocal() as db:
                assert db.query(Mouse).count() == 4 and db.query(Cage).count() == 2
                assert db.query(Litter).one().count == 3
                assert read_boxes(db, 'QA')['boxes'][0]['first'] == 1
                tested = db.query(Mouse).filter_by(mouse_code='QA003').one()
                assert tested.strain == 'S01' and tested.owner_name == '林晓'
                assert db.query(MouseProfile).filter_by(mouse_id=tested.id).one().gene_results == {
                    'QwBlue': 'WT', 'QwGold': 'HE'}
                assert db.query(GenotypeRecord).one().mouse_id == tested.id
            with AuthSessionLocal() as auth:
                assert auth.query(User).filter_by(username='lin').one().role == 'researcher'
            assert client.get('/api/qiwulab/mice',headers=admin).json()['total'] == 4
            print('PASS', flow)
            return
        if flow == 'upload':
            clean()
            assert upload(blank).status_code == 422
            for sheet, addr, value in [
                ('小鼠','A3','QA1'), ('小鼠','F4','QA002'), ('小鼠','C2','F'),
                ('小鼠','D4','2099-01-01'), ('笼位','F3','A'), ('笼位','I3',1),
                ('成员','C3','管理员'), ('成员','A3','admin'), ('成员','D3','=1+2'),
                ('品系','B2','ghost'), ('耳标盒','B2',200), ('整窝','C2',0),
                ('小鼠','J2',''), ('笼位','A1','错误列名'), ('小鼠','B12','未登记'),
            ]:
                res = upload(change((sheet,addr,value)))
                assert res.status_code == 422, (sheet, addr, res.status_code, res.text[:110])
                clean()
            multi = client.post(prefix + '/upload', files=[('files',('a.xlsx',raw)),('files',('b.xlsx',raw))], headers=admin)
            assert multi.status_code == 422
            clean()
            with patch('backend.app.services.standard_import._demo_actions', side_effect=HTTPException(422,'test rollback')):
                assert upload(raw).status_code == 422
            clean()
            result = upload(raw)
            assert result.status_code == 200 and result.json()['details']['genotypes_imported'] == 30, result.text[:180]
        elif flow == 'button':
            result = client.post(demo_path,headers=admin)
            assert result.status_code == 200 and result.json()['demo']
        elif flow == 'race':
            with ThreadPoolExecutor(max_workers=2) as pool:
                results = list(pool.map(lambda _:client.post(demo_path,headers=admin),range(2)))
            assert sorted(r.status_code for r in results) == [200,409]
        elif flow == 'edited':
            result = upload(change(('品系','C2','MockZ'), ('笼位','C5','第三测试区')))
            assert result.status_code == 200 and not result.json()['demo'], result.text[:130]
        assert client.post(demo_path,headers=admin).status_code == 409
        assert upload(raw).status_code == 409
        users = client.get('/api/auth/admins',headers=admin).json()
        assert len(users) == 4
        assert {u['username']:u['role'] for u in users} == {
            'admin':'admin','jack':'researcher','Luccy':'researcher','Tank':'researcher'}
        stats = client.get('/api/stats/dashboard',headers=admin).json()
        assert [stats[k] for k in ('total_mice','total_cages','total_genotypes','claimed_mice')] == [36,12,30,12]
        assert sum(r['cages'] for r in stats['rooms'] if not r['is_pending']) == 12
        assert client.get('/api/qiwulab/mice',headers=admin).json()['total'] == 36
        if flow in ('local', 'button', 'race'):
            from datetime import timedelta
            with SessionLocal() as db:
                first = db.query(Mouse).filter_by(mouse_code='QA001').one()
                assert str(first.dob) == (lab_today() - timedelta(days=164)).isoformat()
        assert client.get('/api/qiwulab/tail-queue',headers=admin).status_code == 200
        assert client.get('/api/qiwulab/housing',headers=admin).status_code == 200
        with SessionLocal() as db:
            for m,n in [(Mouse,36),(Cage,12),(MouseProfile,36),(GenotypeRecord,30),(Litter,3),
                        (BreedingCycle,3),(BreedingLitterLink,3),(WorkPlan,0 if flow=='edited' else 3),
                        (DutyDay,0 if flow=='edited' else 1)]:
                assert db.query(m).count()==n, m.__name__
            assert db.connection().exec_driver_sql('PRAGMA foreign_key_check').all() == []
            assert db.connection().exec_driver_sql('PRAGMA integrity_check').scalar() == 'ok'
            assert sum(x.count for x in db.query(Litter)) == 15
            assert all('父本' in x.parents and '母本' in x.parents for x in db.query(Litter))
            assert db.get(LabConfig,'settings').value['strain_genes']['106'][0] == ('MockZ' if flow=='edited' else 'QwLuma')
            assert read_boxes(db,'QA')['boxes'][0]['first']==1
        for name, strain in [('jack','106'),('Luccy','309'),('Tank','410')]:
            account = next(u for u in users if u['username']==name)
            if flow != 'local':
                passwords[name] = secrets.token_urlsafe(18)
                response = client.put(f"/api/auth/admins/{account['id']}/password",
                                      json={'new_password':passwords[name]},headers=admin)
                assert response.status_code == 200
            h = login(name, passwords[name])
            assert client.get(demo_path,headers=h).status_code == 403
            assert client.post(demo_path,headers=h).status_code == 403
            assert client.get('/api/qiwulab/options',headers=h).json()['my_strains']==[strain]
            mine = client.get('/api/qiwulab/mice',headers=h).json()
            assert mine['total']==12 and {r['strain'] for r in mine['items']}=={strain}
            assert client.get('/api/qiwulab/home',headers=h).status_code==200
            excel = client.get(prefix+'/export/mice',headers=h)
            assert excel.status_code==200
            wb = openpyxl.load_workbook(BytesIO(excel.content),read_only=True)
            items = [r for ws in wb for r in ws.iter_rows(min_row=2,values_only=True) if r[0]]
            assert len(items)==12 and {str(r[1]) for r in items}=={strain}
            wb.close()
        if flow != 'edited':
            summary = client.get(f'/api/qiwulab/duty/{lab_today().isoformat()}/plan',headers=admin).json()
            assert '汇总 3 份清单' in summary['buildings'][0]['markdown']
    with TestClient(app) as client:
        admin = login('admin',password)
        assert client.get('/api/qiwulab/mice',headers=admin).json()['total']==36
        assert client.post(demo_path,headers=admin).status_code==409
        assert len(client.get('/api/auth/admins',headers=admin).json())==4
    print('PASS',flow)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('flow',choices=['upload','button','local','edited','race','starter'])
    with tempfile.TemporaryDirectory(prefix='check-',dir=ROOT/'work') as path:
        try:
            run(parser.parse_args().flow, Path(path))
        finally:
            # Close pooled SQLite files before Windows tries to remove the temporary directory.
            for module, name in (('backend.app.database', 'engine'), ('backend.app.auth_database', 'auth_engine')):
                connection_pool = getattr(sys.modules.get(module), name, None)
                if connection_pool is not None:
                    connection_pool.dispose()
