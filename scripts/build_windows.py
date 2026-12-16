"""Build the offline Windows x64 distribution from a clean checkout and a fresh Vite build.

Run with Python 3.13+. Only the standard library is required on the build host.
Runtime inputs are fetched by exact hash. No dependency installer runs during packaging.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import stat
import sys
import tarfile
import time
import tomllib
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_source import BOOKS, OUT, ROOT, checked_file, checked_path, source_bytes


NAME = 'LazyMice-Manager-2.1.0-Windows-x64'
PYTHON = ('https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip',
          '9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38')
LIB = 'runtime/Lib/site-packages/'
# These two wheels omit the full licence. Copy it from the matching locked source.
SUPPLEMENTS = {'openpyxl': ('LICENCE.rst', 'AUTHORS.rst'),
               'et-xmlfile': ('LICENCE.rst', 'LICENCE.python', 'AUTHORS.txt')}


def rank(filename):
    if filename.endswith('-cp313-cp313-win_amd64.whl'):
        return 100
    match = re.search(r'-cp3(\d+)-abi3-win_amd64\.whl$', filename)
    if match and 2 <= int(match[1]) <= 13:
        return int(match[1])
    return int(filename.endswith(('-py3-none-any.whl', '-py2.py3-none-any.whl')))


def locked(item):
    path = item['url'].split('/packages/', 1)[-1]
    digest = item['hash'].removeprefix('sha256:')
    if not re.fullmatch(r'[a-zA-Z0-9._+/-]+', path) or '..' in path or not re.fullmatch('[0-9a-f]{64}', digest):
        raise ValueError('Unexpected lock entry')
    return 'https://files.pythonhosted.org/packages/' + path, digest


def inputs():
    result = {'python': PYTHON}
    lock = tomllib.loads(checked_file('backend/uv.lock').read_text('utf-8'))
    for package in lock['package']:
        name = package['name']
        if name in ('backend', 'uvloop'):  # Local project and the Unix-only event loop.
            continue
        wheels = package.get('wheels', [])
        best = max((rank(w['url']) for w in wheels), default=0)
        candidates = [w for w in wheels if best and rank(w['url']) == best]
        if len(candidates) != 1 or name in result:
            raise ValueError(f'Review Windows wheel selection for {name}')
        result[name] = locked(candidates[0])
        if name in SUPPLEMENTS:
            result[name + '-source'] = locked(package['sdist'])
    return result


def fetch(cache, spec, offline):
    url, digest = spec
    target = cache / url.rsplit('/', 1)[1]
    if target.is_symlink() or target.resolve() != target:
        raise ValueError('Unexpected cache path')
    if target.is_file() or offline:
        data = target.read_bytes()
    else:
        for attempt in range(3):
            try:
                with urlopen(url, timeout=90) as response:
                    if response.geturl() != url:
                        raise ValueError(f'Unexpected redirect for {target.name}')
                    data = response.read()
                break
            except OSError:
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
    if sha256(data).hexdigest() != digest:
        raise ValueError(f'SHA-256 mismatch for {target.name}')
    if not target.exists():
        with target.open('xb') as stream:
            stream.write(data)
    return data


def runtime(files):
    with ZipFile(BytesIO(files['python'])) as python:
        for path in python.namelist():
            if path == 'python313._pth':
                yield 'runtime/' + path, b'python313.zip\r\n.\r\nLib/site-packages\r\n'
            else:
                yield 'runtime/' + path, python.read(path)
    for key, data in files.items():
        if key == 'python' or key.endswith('-source'):
            continue
        found = False
        with ZipFile(BytesIO(data)) as wheel:
            for info in wheel.infolist():
                path = info.filename
                if info.is_dir():
                    continue
                if stat.S_ISLNK(info.external_attr >> 16):
                    raise ValueError(f'Symlink in {key}')
                if '.data/' in path:
                    if key == 'greenlet' and path.endswith('.data/headers/greenlet.h'):
                        continue  # C development header, unused at runtime.
                    raise ValueError(f'Review wheel layout for {key}')
                if '.dist-info/' in path and re.search(r'licen[cs]e|copying', path, re.I):
                    found = True
                yield LIB + path, wheel.read(info)
        if key in SUPPLEMENTS:
            with tarfile.open(fileobj=BytesIO(files[key + '-source']), mode='r:gz') as source:
                for doc in SUPPLEMENTS[key]:
                    member, = [i for i in source if i.isfile() and i.name.count('/') == 1
                               and i.name.endswith('/' + doc)]
                    yield 'runtime/notices/' + key + '/' + doc, source.extractfile(member).read()
                    found = True
        if not found:
            raise ValueError(f'Missing license for {key}')


def application():
    source = source_bytes()
    yield OUT, source
    with ZipFile(BytesIO(source)) as archive:
        for name in archive.namelist():
            if name in {'launch.py', 'LICENSE', 'NOTICE.md', 'README.md', 'README.en.md',
                        '启动正式版.cmd', '启动演示.cmd', *BOOKS} or name.startswith(('backend/app/', 'docs/')):
                data = archive.read(name)
                if name.endswith('.cmd'):
                    data = data.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
                yield name, data
    text = checked_file('scripts/windows-start.txt').read_text('utf-8')
    yield 'START-HERE.txt', text.replace('\n', '\r\n').encode('utf-8-sig')
    for name in ('index.html', 'favicon.svg', 'third-party-licenses.md'):
        path = 'frontend/dist/' + name
        yield path, checked_path(path).read_bytes()
    assets = ROOT / 'frontend/dist/assets'
    if assets.is_symlink() or assets.resolve() != assets or not assets.is_dir():
        raise ValueError('Build frontend/dist in a clean tree before packaging')
    for file in sorted(assets.iterdir()):
        if not re.fullmatch(r'[\w.-]+-[\w-]{8}\.(js|css)', file.name):
            raise ValueError(f'Review frontend asset {file.name}')
        path = file.relative_to(ROOT).as_posix()
        yield path, checked_path(path).read_bytes()


def build(cache, output, offline):
    specs = inputs()
    with ThreadPoolExecutor(5) as pool:
        files = dict(zip(specs, pool.map(lambda s: fetch(cache, s, offline), specs.values()), strict=True))
    print(f'Checked {len(files)} runtime inputs against pinned SHA-256 values.', flush=True)
    records = ''.join(f'{digest}  {url}\n' for url, digest in specs.values())
    buf = BytesIO()
    seen = set()
    with ZipFile(buf, 'w') as package:
        def write(name, data):
            path = PurePosixPath(name)
            if (name.casefold() in seen or path.is_absolute() or path.as_posix() != name
                    or '..' in path.parts or ':' in name or '\\' in name or
                    any(part.rstrip(' .') != part for part in path.parts)):
                raise ValueError(f'Unsafe or duplicate path {name}')
            seen.add(name.casefold())
            entry = ZipInfo(NAME + '/' + name, (2026, 12, 16, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            package.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=6)
        for name, data in application():
            write(name, data)
        for name, data in runtime(files):
            write(name, data)
        write('runtime/inputs.sha256', records.encode())
    asset = output / (NAME + '.zip')
    checksum = asset.with_suffix('.zip.sha256')
    if asset.exists() or checksum.exists():
        raise FileExistsError('Choose a fresh output directory')
    content = buf.getvalue()
    with asset.open('xb') as stream:
        stream.write(content)
    with checksum.open('x', encoding='ascii', newline='\n') as stream:
        stream.write(f'{sha256(content).hexdigest()}  {asset.name}\n')
    print(f'{len(seen)} files, {len(content)} bytes')
    print(checksum.read_text('ascii').strip())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=ROOT / 'work/windows-inputs')
    parser.add_argument('--output', type=Path, default=ROOT / 'work/windows-release')
    parser.add_argument('--offline', action='store_true', help='Require all inputs in the cache')
    args = parser.parse_args()
    for path in (args.cache, args.output):
        if path.absolute() != path.resolve() or path.is_symlink():
            raise ValueError('Use regular build directories')
        path.mkdir(parents=True, exist_ok=True)
    build(args.cache.resolve(), args.output.resolve(), args.offline)
