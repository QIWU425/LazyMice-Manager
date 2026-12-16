"""Windows release smoke test. Run on a new, disposable copy of the built ZIP."""
from contextlib import redirect_stdout
from hashlib import sha256
from http.client import HTTPConnection
from pathlib import Path, PurePosixPath
from zipfile import ZipFile
import getpass
import io
import json
import os
import re
import runpy
import secrets
import socket
import subprocess
import sys
import threading
import time


def verify(archive):
    if os.name != 'nt' or not __debug__:
        raise RuntimeError('Run on Windows without -O')
    stem = 'LazyMice-Manager-2.1.0-Windows-x64'
    assert archive.name == stem + '.zip'
    checksum = archive.with_suffix('.zip.sha256').read_text('ascii').split()
    assert checksum == [sha256(archive.read_bytes()).hexdigest(), archive.name]
    out = archive.parent / ('验证 Windows ' + secrets.token_hex(4))
    out.mkdir()
    root = out / stem
    with ZipFile(archive) as package:
        for name in package.namelist():
            parts = PurePosixPath(name).parts
            assert parts[0] == stem and len(parts) >= 2 and '..' not in parts
            assert ':' not in name and '\\' not in name
            assert parts[1] not in {'data', 'work', '.git', '.env', 'node_modules'}
            assert not name.endswith(('.db', '.sqlite', '.sqlite3', '.env'))
        package.extractall(out)
    for file in ('START-HERE.txt', 'LICENSE', 'NOTICE.md', 'runtime/LICENSE.txt',
                 'runtime/inputs.sha256', 'runtime/python313._pth', 'frontend/dist/third-party-licenses.md',
                 'runtime/notices/et-xmlfile/LICENCE.rst', 'runtime/notices/openpyxl/LICENCE.rst'):
        assert (root / file).stat().st_size
    for name, mode in [('启动演示.cmd', 'demo'), ('启动正式版.cmd', 'live')]:
        raw = (root / name).read_bytes()
        line = f'"runtime\\python.exe" -I -S -B -X utf8 launch.py {mode} --open-browser'
        assert line in raw.decode('ascii') and b'\r\n' in raw
    exe = root / 'runtime/python.exe'
    password = secrets.token_urlsafe(22).encode('ascii')
    system = Path(os.environ['SystemRoot']) / 'System32'
    env = {k: v for k, v in os.environ.items()
           if k.upper() in {'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP', 'USERPROFILE', 'SYSTEMDRIVE'}}
    env.update(PATH=str(system), DATA_DIR=str(out / 'unused'), ADMIN_PASSWORD='ignored')
    for step in ('demo', 'first', 'restart', 'demo-after-live'):
        result = subprocess.run([exe, '-I', '-S', '-B', '-X', 'utf8', Path(__file__).resolve(),
                                 '--inside', step], input=password, env=env, cwd=root,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
        if result.returncode:
            # The app's output goes into a separate in-memory buffer. Never print credentials.
            print(result.stdout.replace(password, b'[hidden]').decode('utf8', 'replace')[-2000:])
            raise RuntimeError(f'Windows check failed at {step}')
        print('PASS', step, flush=True)
    assert not (out / 'unused').exists()
    print('Verified embedded runtime, loopback, browser handoff, login, demo cleanup and live persistence.')


def check(step):
    root = Path.cwd()
    assert Path(sys.executable).resolve() == root / 'runtime/python.exe'
    assert all(Path(entry).is_relative_to(root / 'runtime') for entry in sys.path)
    import uvicorn
    import pandas  # Exercise native dependencies with only System32 on PATH.
    assert pandas.__version__
    demo = step.startswith('demo')
    password = sys.stdin.read().strip()
    prompts, opened, errors, servers = [], [], [], []
    messages = io.StringIO()

    class Terminal(io.StringIO):
        def isatty(self):
            return True

    class Server(uvicorn.Server):
        def run(self, *args, **kwargs):
            servers.append(self)
            return super().run(*args, **kwargs)

    sys.stdin = Terminal()
    getpass.getpass = lambda prompt: prompts.append(prompt) or password
    uvicorn.Server = Server
    os.startfile = opened.append  # Intercept the shell handoff instead of opening a desktop browser.
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    sys.argv = [str(root / 'launch.py'), 'demo' if demo else 'live', '--port', str(port), '--open-browser']

    def serve():
        try:
            runpy.run_path(sys.argv[0], run_name='__main__')
        except BaseException as exc:
            errors.append(exc)

    def request(path, token=None, body=None, content_type='application/json'):
        conn = HTTPConnection('127.0.0.1', port, timeout=15)
        headers = {}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        if body:
            headers['Content-Type'] = content_type
        try:
            conn.request('POST' if body else 'GET', path, body, headers)
            res = conn.getresponse()
            assert res.status == 200, (path, res.status)
            return res.read()
        finally:
            conn.close()

    def count():
        return json.loads(request('/api/qiwulab/mice', token))['total']

    with redirect_stdout(messages):
        worker = threading.Thread(target=serve, daemon=True)
        worker.start()
        try:
            for _ in range(800):
                if errors:
                    raise errors[0]
                if opened:
                    break
                time.sleep(0.05)
            assert opened == [url] and len(servers) == 1 and servers[0].started
            assert servers[0].config.host == '127.0.0.1'
            data = Path(os.environ['DATA_DIR']).resolve()
            if demo:
                assert data.parent == root / 'work' and data.name.startswith('demo-')
                password = re.search(r'^  admin\s+(\S+)', messages.getvalue(), re.M)[1]
            else:
                assert data == root / 'data'
            assert len(prompts) == (2 if step == 'first' else 0)
            assert json.loads(request('/api/health')) == dict(status='ok', version='2.1.0', system='LazyMice-Manager')
            assert request('/') == (root / 'frontend/dist/index.html').read_bytes()
            assert request('/api/about/source') == (root / 'source/QiWuLab-Mice-source.zip').read_bytes()
            assert request('/api/about/license') == (root / 'LICENSE').read_bytes()
            body = json.dumps(dict(username='admin', password=password))
            token = json.loads(request('/api/auth/login', body=body))['access_token']
            assert count() == (36 if demo else 0 if step == 'first' else 4)
            if step == 'first':
                boundary = secrets.token_hex(16)
                book = (root / 'templates/LazyMice-Manager-Starter.xlsx').read_bytes()
                header = (f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="trial.xlsx"\r\n'
                          'Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n')
                payload = header.encode() + book + f'\r\n--{boundary}--\r\n'.encode()
                result = json.loads(request('/api/import-export/upload', token, payload,
                                            'multipart/form-data; boundary=' + boundary))
                assert result['details']['mice_imported'] == 4 and count() == 4
        finally:
            for server in servers:
                server.should_exit = True
            worker.join(15)
    assert not worker.is_alive() and not errors
    if demo:
        assert not data.exists()
        assert (root / 'data').exists() == (step == 'demo-after-live')
    else:
        assert all((data / n).is_file() for n in ('accounts.db', 'mouse-manager.db', '.secret_key'))


if __name__ == '__main__':
    if len(sys.argv) == 2:
        verify(Path(sys.argv[1]).resolve(strict=True))
    elif len(sys.argv) == 3 and sys.argv[1] == '--inside':
        check(sys.argv[2])
    else:
        raise SystemExit('Usage: python scripts/check_windows.py path/to/Windows-x64.zip')
