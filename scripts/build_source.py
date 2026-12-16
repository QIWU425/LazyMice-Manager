"""Recreate the matching source archive from a clean, reviewed release tree.

Uses only Python's standard library. The running service never calls this script.
All inputs are exact, relative filenames. No globbing or traversal of a live site.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import stat
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'scripts/source-files.txt'
OUT = 'source/QiWuLab-Mice-source.zip'
BOOKS = {
    'templates/LazyMice-Manager-Starter.xlsx':
        '9165271124af99c0265f3bacd4a161a9074e197bc654a90a33dfcf53fd0d6052',
    'templates/QiWuLab-Mice-Demo.xlsx':
        '5857118b9ed867896b577ed47698eaee1cb7c0fce34c9e06f1425b78f74ffc4e',
    'templates/QiWuLab-Mice-Template.xlsx':
        '69a9b691f44b55d75d1d7bc5b915f417e96d9e29b432ae5d6684095e99283ab4',
}
ROOT_FILES = {
    'README.en.md', 'docs/guide.zh-CN.md', 'docs/guide.en.md',
    'docs/images/mice.png', 'docs/images/racks.png', 'docs/images/import.png',
    'docs/images/feedback.png', 'docs/images/polygon.png', 'docs/images/desk.png',
    'docs/images/grid.png', 'docs/images/reader.png', 'docs/images/mobile-import.png',
    'Dockerfile', 'docker-compose.yml', 'docker-entrypoint.sh', '.env.example',
    '.gitattributes', '.gitignore', '.dockerignore', 'README.md', 'NOTICE.md',
    'LICENSE', 'launch.py', '启动演示.cmd', '启动正式版.cmd',
    'backend/migration.py', 'backend/README.md', 'backend/pyproject.toml',
    'backend/tests/test_database_backup.py',
    'backend/tests/test_manual_mouse_intake.py', 'backend/tests/test_plan_completion_and_emergency.py',
    'backend/tests/test_gel_boards.py', 'backend/tests/test_qiwulab_workspace.py',
    'backend/uv.lock', 'backend/.python-version', 'frontend/package.json',
    'frontend/package-lock.json', 'frontend/vite.config.js', 'frontend/index.html',
    'frontend/public/favicon.svg', 'scripts/build_source.py', 'scripts/check_demo.py',
    'scripts/build_windows.py', 'scripts/check_windows.py', 'scripts/windows-start.txt',
    '.github/workflows/windows-portable.yml', 'scripts/windows-release.md',
    MANIFEST, *BOOKS,
}
PATHS = re.compile(
    r'(?:backend/app/(?:[a-zA-Z0-9_-]+/)*[\w-]+\.py|'
    r'frontend/(?:src|tests)/(?:[\w-]+/)*[\w.-]+\.(?:vue|m?js|css))'
)


def checked_file(name):
    if name not in ROOT_FILES and not PATHS.fullmatch(name):
        raise ValueError(f'未获审核的源文件路径 {name!r}')
    return checked_path(name)


def checked_path(name, creating=False):
    rel = PurePosixPath(name)
    if (rel.is_absolute() or rel.as_posix() != name or '..' in rel.parts or
            ':' in name or '\\' in name):
        raise ValueError('只允许规范的项目相对路径')
    path = ROOT
    for part in rel.parts:
        path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            if creating:
                continue
            raise
        if (stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) &
                stat.FILE_ATTRIBUTE_REPARSE_POINT or path.resolve() != path):
            raise ValueError(f'链接不可加入归档 {name}')
        if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
            raise ValueError(f'硬链接不可加入归档 {name}')
    if not creating and not path.is_file():
        raise ValueError(f'找不到源文件 {name}')
    return path


def source_bytes():
    names = checked_file(MANIFEST).read_text('utf-8').splitlines()
    if len(set(n.casefold() for n in names)) != len(names) or not ROOT_FILES.issubset(names):
        raise ValueError('源码清单有重复项或缺少必需文件')
    ignore_rules = [line for line in checked_file('.dockerignore').read_text('utf-8').splitlines()
                    if line and not line.startswith('#')]
    if ignore_rules != ['**', *('!' + name for name in names)]:
        raise ValueError('Docker 构建清单须与 scripts/source-files.txt 一致')
    buf = BytesIO()
    with ZipFile(buf, 'w') as archive:
        for name in sorted(names):
            data = checked_file(name).read_bytes()
            if name in BOOKS and sha256(data).hexdigest() != BOOKS[name]:
                raise ValueError('模板与已确认的演示文件不符，请重新审阅。')
            if name == '.env.example' and b'ADMIN_PASSWORD=\n' not in data.replace(b'\r\n', b'\n'):
                raise ValueError('环境模板中不得填写管理员密码')
            item = ZipInfo(name, (2026, 12, 16, 0, 0, 0))
            item.create_system = 3
            item.external_attr = (0o100755 if name.endswith('.sh') else 0o100644) << 16
            archive.writestr(item, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


def main():
    content = source_bytes()
    target = checked_path(OUT, creating=True)
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        if checked_path(OUT).read_bytes() != content:
            raise FileExistsError('已存在不同的归档。请使用全新构建目录，避免覆盖。')
    else:
        with target.open('xb') as stream:
            stream.write(content)
    print(sha256(content).hexdigest(), OUT)


if __name__ == '__main__':
    main()
