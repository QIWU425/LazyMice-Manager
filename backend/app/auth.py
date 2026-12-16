import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from backend.app.auth_database import get_auth_db
from backend.app.database import DATA_DIR
from backend.app.models.models import User
from backend.app.secret_key import load_or_create_secret_key

# JWT Configuration
SECRET_KEY = load_or_create_secret_key(os.getenv("SECRET_KEY"), DATA_DIR)
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 30

pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS))
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def get_current_user(token: Optional[str] = Depends(oauth2_scheme), db: Session = Depends(get_auth_db)) -> Optional[User]:
    """Returns User if token is valid, otherwise None"""
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            return None
    except JWTError:
        return None
    
    user = db.query(User).filter(User.username == username, User.is_active == True).first()
    if user and (payload.get('tv', 0) != (user.token_version or 0)
                 or ('uid' in payload and payload['uid'] != user.id)):
        return None
    return user

def require_auth(user: Optional[User] = Depends(get_current_user)) -> User:
    """Dependency that enforces authentication for all data viewing (guest or admin)"""
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="系统数据受保护，请先登录账号后再查看",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user

def require_admin(user: User = Depends(require_auth)) -> User:
    """Dependency that enforces admin role"""
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="权限不足，仅管理员可执行该修改/管理操作",
        )
    return user

def init_default_admin(db: Session):
    """Bootstrap only an empty store. A retired administrator stays retired."""
    if db.query(User.id).first() is not None:
        return
    password = os.getenv("ADMIN_PASSWORD")
    if password is None and sys.stdin is not None and sys.stdin.isatty():
        from getpass import getpass
        password = getpass("首次使用，请设置管理员密码（8 至 128 位）: ").strip()
        if password != getpass("请再次输入管理员密码: ").strip():
            raise RuntimeError("两次密码不一致，请重新启动设置。")
    password = (password or "").strip()
    if not 8 <= len(password) <= 128 or password.lower() == "admin123":
        raise RuntimeError("首次启动请通过 ADMIN_PASSWORD 设置 8 至 128 位非默认管理员密码。已有账号无需设置。")
    from secrets import randbits
    db.add(User(username="admin", hashed_password=get_password_hash(password), role="admin",
                display_name="系统管理员", is_active=True, token_version=randbits(60) + 1))
    db.commit()
