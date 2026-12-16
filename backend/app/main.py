import os
import atexit
from pathlib import Path
from backend.app.services.runtime_lock import DataDirectoryLock

# Lock before imports initialize credentials or migrate either database.
_data_lock = DataDirectoryLock(os.getenv('DATA_DIR', str(Path(__file__).resolve().parents[2] / 'data'))).acquire()
atexit.register(_data_lock.close)
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from backend.app.database import (
    SessionLocal, BASE_DIR, create_business_tables,
    migrate_room_category, migrate_todo_fields, migrate_transfer_request_fields,
    migrate_genotype_entry_order, migrate_mouse_genotyping_status,
    migrate_litter_quantity,
)
from backend.app.auth_database import AuthSessionLocal, initialize_auth_database
from backend.app.models.models import Mouse, User, SystemSetting, Claimer, Room
from backend.app.models.qiwulab import LabConfig
from backend.app.models import breeding as breeding_models
from backend.app.routers import breeding
from backend.app.services.v2_migrations import migrate_business_v2
from backend.app.database import engine
from backend.app.auth import init_default_admin
from backend.app.services.database_backup import DatabaseMaintenanceMiddleware
from backend.app.services.processing_backup import ProcessingBackupWorker
from backend.app.routers import (
    auth,
    home,
    emergency,
    duty,
    mice,
    cages,
    claimers,
    transfers,
    primers,
    stats,
    import_export,
    genotypes,
    strains,
    mouse_statuses,
    todos,
    settings,
    qiwulab,
    gel_boards,
    colony,
    workplans,
)
from backend.app.services.mouse_records import backfill_status_events
from backend.app.services.strain_service import sync_and_normalize_all_strains
from backend.app.services.mouse_status_service import sync_mouse_statuses
from backend.app.services.owner_service import sync_euthanasia_owner
from backend.app.services.settings_service import get_public_settings
from backend.app.services.genotype_service import sync_existing_genotyping_statuses

_processing_backup_worker = ProcessingBackupWorker()

# Create database tables
create_business_tables()
migrate_litter_quantity()
migrate_business_v2(engine)
initialize_auth_database(User.__table__, (SystemSetting.__table__,))
migrate_room_category()
migrate_todo_fields()
migrate_transfer_request_fields()
migrate_genotype_entry_order()
migrate_mouse_genotyping_status()

app = FastAPI(
    title="LazyMice-Manager",
    description="支持小鼠笼位、小鼠信息、领取人、基因型鉴定与转鼠需求联动管理",
    version="2.1.0",
)

# The SPA is served same-origin and the Vite dev server proxies /api, so
# cross-origin access is off unless explicitly listed (comma separated).
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
if CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# Enable automatic GZip response compression for JSON payloads and assets > 1KB
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(DatabaseMaintenanceMiddleware)

# Startup event: ensure the default admin without opening local spreadsheets
@app.on_event("startup")
def startup_event():
    _data_lock.acquire()
    auth_db = AuthSessionLocal()
    db = SessionLocal()
    try:
        init_default_admin(auth_db)
        qiwulab.initialize_qiwulab(db)
        workplans.backfill_unknown_litters(db)
        backfill_status_events(db)
        
        # Imported records are never purged or reloaded on service startup.
        # Merge case discrepancies for existing strains
        sync_and_normalize_all_strains(db)
        sync_mouse_statuses(db)
        sync_euthanasia_owner(db)
        sync_existing_genotyping_statuses(db)
        db.query(Room).filter(Room.category == "使用鼠房").update(
            {"category": "实验鼠房"}, synchronize_session=False
        )
        db.query(Claimer).filter(Claimer.role == "实验管家").update({"role": "管家"})
        db.commit()
        
        # The dedicated loopback launcher opts in with a fresh, isolated store.
        demo_passwords = getattr(app.state, 'demo_passwords', None)
        if demo_passwords is not None:
            from backend.app.services.standard_book import BOOK_NAMES, make_workbook
            from backend.app.services.standard_import import import_standard
            admin = auth_db.query(User).filter_by(username='admin').one()
            name = BOOK_NAMES['demo']
            import_standard(make_workbook(), name, admin, startup_passwords=demo_passwords)
            app.state.demo_passwords = None
        print("\n" + "=" * 60)
        print(f"{get_public_settings(auth_db)['system_name']}已准备就绪！")
        runtime_port = os.getenv('PORT', '8000')
        print(f"本机浏览器访问地址: http://localhost:{runtime_port}  (或 http://127.0.0.1:{runtime_port})")
        print("提示: Windows浏览器不支持访问 0.0.0.0，请勿在浏览器输入 http://0.0.0.0:8000")
        print("=" * 60 + "\n")
        _processing_backup_worker.start()
    finally:
        db.close()
        auth_db.close()


@app.on_event('shutdown')
def release_data_directory():
    _processing_backup_worker.stop()
    _data_lock.close()

# Register API Routers
app.include_router(auth.router)
app.include_router(settings.router)
app.include_router(qiwulab.router)
app.include_router(gel_boards.router)
app.include_router(breeding.router)
app.include_router(colony.router)
app.include_router(workplans.router)
app.include_router(home.router)
app.include_router(emergency.router)
app.include_router(duty.router)
app.include_router(mice.router)
app.include_router(strains.router)
app.include_router(mouse_statuses.router)
app.include_router(todos.router)
app.include_router(cages.router)
app.include_router(claimers.router, prefix="/api/members", tags=["Members"])
app.include_router(claimers.router, prefix="/api/claimers", tags=["Claimers"])
app.include_router(transfers.router)
app.include_router(genotypes.router)
app.include_router(primers.router)
app.include_router(stats.router)
app.include_router(import_export.router)

@app.get("/api/health")
def health_check():
    with AuthSessionLocal() as db:
        system_name = get_public_settings(db)["system_name"]
    return {"status": "ok", "system": system_name, "version": "2.1.0"}

@app.get('/api/about/source', include_in_schema=False)
def download_source():
    # Only a pre-built allowlisted archive. Never zip a running customer's directory.
    archive = Path(BASE_DIR) / 'source' / 'QiWuLab-Mice-source.zip'
    if not archive.is_file() or archive.is_symlink():
        raise HTTPException(404, '此部署未附带源码包，请联系部署管理员获取对应源码')
    return FileResponse(archive, filename=archive.name, media_type='application/zip')


@app.get('/api/about/license', include_in_schema=False)
def license_text():
    return FileResponse(Path(BASE_DIR) / 'LICENSE', media_type='text/plain')


# Mount frontend static distribution if built
FRONTEND_DIST = os.path.join(BASE_DIR, "frontend", "dist")
if os.path.exists(FRONTEND_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(FRONTEND_DIST, "assets")), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(request: Request, full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API 接口未找到")
        # Resolve and confine to the build folder: encoded "../" must never
        # reach the data directory (databases, accounts, signing key).
        dist_root = Path(FRONTEND_DIST).resolve()
        file_path = (dist_root / full_path).resolve()
        if file_path.is_relative_to(dist_root) and file_path.is_file():
            if full_path.startswith("assets/"):
                return FileResponse(
                    file_path,
                    headers={"Cache-Control": "public, max-age=31536000, immutable"}
                )
            return FileResponse(file_path)
        return FileResponse(
            os.path.join(FRONTEND_DIST, "index.html"),
            headers={"Cache-Control": "no-cache"}
        )
