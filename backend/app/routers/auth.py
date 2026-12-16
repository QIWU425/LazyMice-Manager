from secrets import randbits
import threading
import time
import re
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List, Optional, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.auth_database import get_auth_db
from backend.app.models.models import User
from backend.app.schemas.schemas import (
    Token, UserCreate, UserLogin, UserResponse, UserUpdateDisplayName, UserUpdatePassword,
)
from backend.app.auth import verify_password, get_password_hash, create_access_token, get_current_user, require_admin, require_auth

from sqlalchemy import func

router = APIRouter(prefix="/api/auth", tags=["Auth"])

# Per-account throttle against password guessing (in-process; single worker).
LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW_SECONDS = 600
_login_failures: dict[str, list[float]] = {}
_login_lock = threading.Lock()


def _recent_failures(key: str, now: float) -> list[float]:
    recent = [t for t in _login_failures.get(key, []) if now - t < LOGIN_WINDOW_SECONDS]
    if recent:
        _login_failures[key] = recent
    else:
        _login_failures.pop(key, None)
    return recent


@router.post("/login", response_model=Token)
def login(form_data: UserLogin, db: Session = Depends(get_auth_db)):
    clean_username = form_data.username.strip() if form_data.username else ""
    clean_password = form_data.password.strip() if form_data.password else ""
    key, now = clean_username.lower(), time.monotonic()

    with _login_lock:
        recent = _recent_failures(key, now)
        if len(recent) >= LOGIN_MAX_FAILURES:
            wait = max(1, int((LOGIN_WINDOW_SECONDS - (now - recent[0])) // 60) + 1)
            raise HTTPException(status_code=429, detail=f"登录失败次数过多，请 {wait} 分钟后再试")

    # Case-insensitive username matching
    user = db.query(User).filter(func.lower(User.username) == clean_username.lower()).first()

    if not user or not verify_password(clean_password, user.hashed_password):
        with _login_lock:
            if len(_login_failures) > 5000:  # bound memory under username spraying
                for stale in list(_login_failures):
                    _recent_failures(stale, now)
            _login_failures.setdefault(key, []).append(now)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="该账号已被停用",
        )

    with _login_lock:
        _login_failures.pop(key, None)
    access_token = create_access_token(data={"sub": user.username, "uid": user.id, "role": user.role, "tv": user.token_version or 0})
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user
    }

@router.get("/me")
def get_me(user: Optional[User] = Depends(get_current_user)):
    if not user:
        return {
            "role": "guest",
            "username": "游客",
            "display_name": "访客模式 (只读)",
            "is_authenticated": False
        }
    return {
        "id": user.id,
        "role": user.role,
        "username": user.username,
        "display_name": user.display_name or user.username,
        "email": user.email or '',
        "phone": user.phone or '',
        "is_authenticated": True
    }


class PersonalProfileInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    display_name: str = Field(min_length=1, max_length=64)
    email: str = Field(default='', max_length=128)
    phone: str = Field(default='', max_length=64)

    @field_validator('display_name', 'email', 'phone')
    @classmethod
    def trim_text(cls, value):
        if any(ord(c)<32 for c in value): raise ValueError('资料不能包含控制字符')
        return value.strip()

    @field_validator('display_name')
    @classmethod
    def required_name(cls, value):
        if not value: raise ValueError('请填写显示名称')
        return value

    @field_validator('email')
    @classmethod
    def email_format(cls, value):
        if value and not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', value):
            raise ValueError('邮箱格式不正确')
        return value


class PersonalPasswordInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    old_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)
    confirm_password: str = Field(min_length=8, max_length=128)


def current_account_for_write(db, user):
    user_id, version = user.id, user.token_version or 0
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    db.expire_all()
    account = db.get(User, user_id)
    if not account or not account.is_active or (account.token_version or 0) != version:
        raise HTTPException(401, '登录状态已变化，请重新登录')
    return account


@router.patch('/me', response_model=UserResponse)
def update_my_profile(data: PersonalProfileInput, db: Session = Depends(get_auth_db), user=Depends(require_auth)):
    account = current_account_for_write(db, user)
    account.display_name, account.email, account.phone = data.display_name, data.email, data.phone
    db.commit()
    db.refresh(account)
    return account


@router.put('/me/password')
def update_my_password(data: PersonalPasswordInput, db: Session = Depends(get_auth_db), user=Depends(require_auth)):
    account = current_account_for_write(db, user)
    if not verify_password(data.old_password.strip(), account.hashed_password):
        raise HTTPException(400, '原密码不正确')
    if data.new_password != data.confirm_password:
        raise HTTPException(422, '两次输入的新密码不一致')
    clean = data.new_password.strip()
    if len(clean)<8: raise HTTPException(422, '新密码至少需要8个非首尾空格字符')
    account.hashed_password = get_password_hash(clean)
    account.token_version = (account.token_version or 0)+1
    db.commit()
    return {'message': '密码已修改，请使用新密码重新登录'}

@router.get("/admins", response_model=List[UserResponse])
def list_admins(db: Session = Depends(get_auth_db), current_user: User = Depends(require_admin)):
    return db.query(User).all()

@router.post("/admins", response_model=UserResponse)
def create_admin(data: UserCreate, db: Session = Depends(get_auth_db), current_user: User = Depends(require_admin)):
    username = data.username.strip()
    password = data.password.strip()
    if not username or not password:
        raise HTTPException(status_code=400, detail="账号和密码不能为空")
    if data.role not in ("admin", "researcher", "guest"):
        raise HTTPException(status_code=400, detail="请选择管理员、品系负责人或只读用户角色")
    begin_admin_write(db, current_user)
    existing = db.query(User).filter(func.lower(User.username) == username.lower()).first()
    if existing:
        raise HTTPException(status_code=400, detail="该用户名已使用或已停用，请填写其他用户名")
    
    new_user = User(
        username=username,
        hashed_password=get_password_hash(password),
        role=data.role,
        display_name=data.display_name or username,
        is_active=True,
        token_version=randbits(60) + 1,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user

class UserRoleUpdate(BaseModel):
    model_config = ConfigDict(extra='forbid')
    role: Literal['admin', 'researcher', 'guest']
    expected_role: Literal['admin', 'researcher', 'guest']


def begin_admin_write(db, current_user):
    actor_id, version = current_user.id, current_user.token_version or 0
    db.rollback()
    db.connection().exec_driver_sql('BEGIN IMMEDIATE')
    db.expire_all()
    actor = db.get(User, actor_id)
    if not actor or not actor.is_active or actor.role != 'admin' or (actor.token_version or 0) != version:
        raise HTTPException(403, '当前账号已无管理员权限')
    return actor


@router.put('/admins/{admin_id}/role', response_model=UserResponse)
def update_user_role(admin_id: int, data: UserRoleUpdate, db: Session = Depends(get_auth_db), current_user: User = Depends(require_admin)):
    begin_admin_write(db, current_user)
    target = db.get(User, admin_id)
    if not target: raise HTTPException(404, '用户未找到')
    if target.role != data.expected_role: raise HTTPException(409, '该账号角色已被修改，请刷新后重试')
    if target.role == 'admin' and target.is_active and data.role != 'admin':
        active_admins = db.query(User).filter(User.role == 'admin', User.is_active == True).count()
        if active_admins <= 1: raise HTTPException(400, '系统必须保留至少一个启用的管理员账号')
    target.role = data.role
    db.commit()
    db.refresh(target)
    return target


@router.put("/admins/{admin_id}/password")
def update_admin_password(admin_id: int, data: UserUpdatePassword, db: Session = Depends(get_auth_db), current_user: User = Depends(require_admin)):
    begin_admin_write(db, current_user)
    target_user = db.query(User).filter(User.id == admin_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="用户未找到")
    
    if data.old_password and not verify_password(data.old_password, target_user.hashed_password):
        raise HTTPException(status_code=400, detail="原密码不正确")

    clean = data.new_password.strip()
    if not clean or len(clean)>128: raise HTTPException(422, '请填写1至128字的新密码')
    target_user.hashed_password = get_password_hash(clean)
    target_user.token_version = (target_user.token_version or 0)+1
    db.commit()
    return {"message": "密码修改成功"}

@router.put("/admins/{admin_id}/display-name", response_model=UserResponse)
def update_user_display_name(
    admin_id: int,
    data: UserUpdateDisplayName,
    db: Session = Depends(get_auth_db),
    current_user: User = Depends(require_admin),
):
    target_user = db.query(User).filter(User.id == admin_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="用户未找到")

    display_name = data.display_name.strip()
    if not display_name:
        raise HTTPException(status_code=400, detail="用户名称不能为空")
    if len(display_name) > 64:
        raise HTTPException(status_code=400, detail="用户名称不能超过64个字符")

    target_user.display_name = display_name
    db.commit()
    db.refresh(target_user)
    return target_user

@router.delete("/admins/{admin_id}")
def delete_admin(admin_id: int, db: Session = Depends(get_auth_db), current_user: User = Depends(require_admin)):
    current_user = begin_admin_write(db, current_user)
    target_user = db.query(User).filter(User.id == admin_id).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="用户未找到")
    if target_user.role == "admin" and target_user.is_active and db.query(User).filter(User.role == "admin", User.is_active == True).count() <= 1:
        raise HTTPException(status_code=400, detail="系统必须保留至少一个管理员账号")
    
    if target_user.id == current_user.id:
        raise HTTPException(status_code=400, detail="不能删除当前正在登录的管理员账号")

    # Usernames identify historical ownership and approvals. Never recycle them.
    target_user.is_active = False
    target_user.token_version = (target_user.token_version or 0) + 1
    db.commit()
    return {"message": "账号已停用，历史归属保留"}
