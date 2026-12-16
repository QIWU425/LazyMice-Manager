from fastapi import HTTPException
from backend.app.models.qiwulab import LabConfig


def strain_teams(db):
    config = db.get(LabConfig, 'strain-managers')
    return config.value if config else {}


def can_manage_strain(db, strain, user):
    return user.role == 'admin' or (user.role == 'researcher' and user.username in strain_teams(db).get(strain, []))


def require_strain_manager(db, strain, user):
    if not can_manage_strain(db, strain, user):
        raise HTTPException(403, '只能处理自己负责品系的小鼠；其他品系可追加请求备注或申请移交')


def owned_strains(db, user):
    if user.role not in ('admin', 'researcher') or user.is_active is False:
        return []
    return [strain for strain, members in strain_teams(db).items() if user.username in members]


def download_strains(db, user):
    """Strains a user may download: None means everything (administrators)."""
    if user.role == 'admin':
        return None
    strains = owned_strains(db, user) if user.role == 'researcher' else []
    if not strains:
        raise HTTPException(403, '当前账号没有负责的品系，无法下载数据；如需下载请联系管理员分配品系')
    return strains


def require_download_strain(db, strain, user):
    strains = download_strains(db, user)
    if strains is not None and strain not in strains:
        raise HTTPException(403, '只能下载自己负责品系的数据')
