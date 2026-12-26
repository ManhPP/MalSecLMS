from datetime import datetime, timedelta
from typing import Optional
from jose import jwt, JWTError
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from app.config import settings
from app.database import get_db
from app.models import User
from app.schemas import TokenData

# Cấu hình mã hóa mật khẩu sử dụng bcrypt
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Cấu hình OAuth2
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/auth/login")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Kiểm tra mật khẩu khớp với mã băm"""
    try:
        return pwd_context.verify(plain_password, hashed_password)
    except Exception:
        return False

def get_password_hash(password: str) -> str:
    """Băm mật khẩu sử dụng bcrypt"""
    return pwd_context.hash(password)

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Tạo JWT Token"""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return encoded_jwt

def create_media_token(username: str, role: str, expires_minutes: int = 10) -> str:
    """Create a short-lived JWT scoped strictly to media preview and file download endpoints."""
    expire = datetime.utcnow() + timedelta(minutes=expires_minutes)
    payload = {"sub": username, "role": role, "scope": "media", "exp": expire}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)

def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    """Dependency lấy thông tin User hiện tại từ JWT Token"""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        if payload.get("scope") == "media":
            raise credentials_exception
        username: str = payload.get("sub")
        role: str = payload.get("role")
        if username is None or role is None:
            raise credentials_exception
        token_data = TokenData(username=username, role=role)
    except JWTError:
        raise credentials_exception

    user = db.query(User).filter(User.username == token_data.username).first()
    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is disabled or locked by administrator"
        )
    if user.role == "student" and user.classes:
        all_blocked = all(getattr(c, 'is_blocked', False) for c in user.classes)
        if all_blocked:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Lớp học của bạn đang tạm thời bị chặn truy cập để phục vụ thi/bảo trì hệ thống."
            )
    return user

class RoleChecker:
    """RBAC role checker dependency"""
    def __init__(self, allowed_roles: list):
        self.allowed_roles = allowed_roles

    def __call__(self, current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in self.allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access forbidden: Insufficient permissions"
            )
        return current_user

# Shortcut RBAC checkers
require_admin = RoleChecker(["admin"])
require_lecturer = RoleChecker(["lecturer", "admin"])
require_student = RoleChecker(["student"])
require_any_user = RoleChecker(["admin", "lecturer", "student"])

def get_current_user_flexible(request: Request, db: Session = Depends(get_db)) -> User:
    """Dependency getting User from JWT (Authorization Bearer header, or short-lived scoped 'media' query token)."""
    authorization: str = request.headers.get("Authorization")
    from_query = False
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ", 1)[1]
    else:
        token = request.query_params.get("token")
        from_query = True

    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not token:
        raise credentials_exception

    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
        token_scope = payload.get("scope")
        # Strictly reject full-privilege access tokens in URL query strings
        if from_query and token_scope != "media":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Access token is not allowed in query parameters; use a scoped media token.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not from_query and token_scope == "media":
            raise credentials_exception
        username: str = payload.get("sub")
        role: str = payload.get("role")
        if username is None or role is None:
            raise credentials_exception
        token_data = TokenData(username=username, role=role)
    except JWTError:
        raise credentials_exception

    user = db.query(User).filter(User.username == token_data.username).first()
    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is disabled or locked by administrator"
        )
    if user.role == "student" and user.classes:
        all_blocked = all(getattr(c, 'is_blocked', False) for c in user.classes)
        if all_blocked:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Lớp học của bạn đang tạm thời bị chặn truy cập để phục vụ thi/bảo trì hệ thống."
            )
    return user

class FlexibleRoleChecker:
    """Flexible RBAC role checker dependency"""
    def __init__(self, allowed_roles: list):
        self.allowed_roles = allowed_roles

    def __call__(self, current_user: User = Depends(get_current_user_flexible)) -> User:
        if current_user.role not in self.allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access forbidden: Insufficient permissions"
            )
        return current_user

require_lecturer_flexible = FlexibleRoleChecker(["lecturer", "admin"])
require_any_user_flexible = FlexibleRoleChecker(["admin", "lecturer", "student"])

