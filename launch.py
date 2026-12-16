"""LazyMice-Manager | single-process, loopback-only launcher for local use."""
import argparse
import getpass
import os
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import threading
import time


ROOT = Path(__file__).resolve().parent
WORK = ROOT / 'work'


def local_directory(path):
    if not path.is_relative_to(ROOT):
        raise RuntimeError('目录不在项目内')
    parent = ROOT
    for part in path.relative_to(ROOT).parts:
        parent /= part
        if parent.is_symlink() or parent.is_junction() or parent.resolve() != parent:
            raise RuntimeError('本地目录含链接，请改用独立项目目录')
        parent.mkdir(exist_ok=True)
    return path


def initialize():
    local_directory(WORK)
    for name in ('TEMP', 'TMP', 'TMPDIR'):
        os.environ[name] = str(WORK)
    tempfile.tempdir = str(WORK)
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    # Optional private cache on the developer machine. Release builds rely
    # only on their own virtual environment and never read a sibling project.
    cached = WORK / 'python-libs'
    if sys.prefix == sys.base_prefix and not (ROOT / 'runtime').exists() and cached.is_dir():
        local_directory(cached)
        sys.path.insert(1, str(cached))
    try:
        import uvicorn
        import sqlalchemy
        import fastapi
        import openpyxl
    except ModuleNotFoundError as e:
        raise SystemExit('缺少依赖 ' + str(e.name) + '，请按 README 创建本项目专用 Python 3.13 环境。') from e
    if not (ROOT / 'frontend/dist/index.html').is_file():
        raise SystemExit('前端尚未构建，请按 README 构建或使用完整交付包。')
    return uvicorn


def run(demo, port, open_browser=False):
    uvicorn = initialize()
    for name in ('SECRET_KEY', 'ADMIN_PASSWORD', 'DATA_DIR', 'QIWULAB_PROCESSING_BACKUP_DIR', 'CORS_ORIGINS'):
        os.environ.pop(name, None)
    passwords = {}
    if demo:
        # A demo has no route to the permanent data directory. Each run starts
        # from the same generated workbook with independent random credentials.
        folder = tempfile.TemporaryDirectory(prefix='demo-', dir=WORK, ignore_cleanup_errors=True)
        path = Path(folder.name)
        passwords['admin'] = secrets.token_urlsafe(15)
        os.environ['ADMIN_PASSWORD'] = passwords['admin']
    else:
        path = local_directory(ROOT / 'data')
        if not (path / 'accounts.db').exists():
            if not sys.stdin.isatty():
                raise SystemExit('首次正式启动请在本机终端中设置管理员密码。')
            print('首次使用正式版，登录账号是 admin。请设置自己的密码，不能用 admin123。')
            print('输入时不会显示字符。输完按回车，再输入一次并回车，等待启动完成。', flush=True)
    os.environ.update(DATA_DIR=str(path), PORT=str(port), QIWULAB_EPHEMERAL='1' if demo else '0')
    url = f'http://127.0.0.1:{port}'
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(('127.0.0.1', port))
        except OSError:
            raise SystemExit(f'端口 {port} 已被占用，请检查是否已经启动该版本。')
        from backend.app.main import app
        from backend.app.auth_database import auth_engine
        from backend.app.database import engine
        if demo:
            app.state.demo_passwords = passwords
        service = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port,
                                                 log_level='warning', access_log=False))

        def ready():
            while not service.started and not service.should_exit:
                time.sleep(.08)
            if not service.started:
                return
            print('\nLazyMice-Manager 2.1.0   |   ' + ('临时演示' if demo else '正式运行'))
            print('浏览器打开  ' + url)
            if demo:
                print('以下为虚构演示账号。本次结束后会清空演示修改，下次启动将生成新密码。')
                for username, password in passwords.items():
                    print(f'  {username:<12} {password}')
                passwords.clear()
            else:
                print(f'管理员账号  admin    数据目录  {path}')
            print('请保留此窗口，按 Ctrl+C 正常停止。', flush=True)
            if open_browser and os.name == 'nt' and os.getenv('LAZYMICE_NO_BROWSER') != '1':
                try:
                    os.startfile(url)
                except OSError:
                    print('未能启动默认浏览器，请手动打开上方网址。', flush=True)

        threading.Thread(target=ready, daemon=True).start()
        try:
            service.run(sockets=[sock])
        except KeyboardInterrupt:
            pass
        finally:
            engine.dispose()
            auth_engine.dispose()
            if demo:
                folder.cleanup()
        if not service.started:
            raise SystemExit('启动未完成，请检查上方提示。')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['demo', 'live'])
    parser.add_argument('--port', type=int)
    parser.add_argument('--open-browser', action='store_true',
                        help='Windows 启动成功后用默认浏览器打开本机登录页')
    args = parser.parse_args()
    run(args.mode == 'demo', args.port or (18761 if args.mode == 'demo' else 18762),
        open_browser=args.open_browser)
