import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_password, require_admin
from app.models.entities import User
from app.schemas.schemas import AdminUserCreate, AdminUserUpdate, UserOut
from app.services.audit_service import log_audit

router = APIRouter(prefix="/api/v1/admin/users", tags=["Admin - Users"])


@router.get("")
def list_users(
    q: str = "",
    role: str | None = None,
    is_active: bool | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    stmt = select(User)
    if q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(
            or_(
                func.lower(User.email).like(like),
                func.lower(User.username).like(like),
                func.lower(User.full_name).like(like),
            )
        )
    if role:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = db.scalars(stmt.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [UserOut.model_validate(u) for u in items], "total": total, "page": page, "page_size": page_size}


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: AdminUserCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    email = payload.email.strip().lower()
    username = payload.username.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email đã tồn tại")
    if db.scalar(select(User.id).where(User.username == username)):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username đã tồn tại")

    user = User(
        email=email,
        username=username,
        password_hash=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role=payload.role,
        is_active=payload.is_active,
    )
    db.add(user)
    db.flush()
    log_audit(
        db,
        actor=admin,
        action="admin.user.create",
        target_type="user",
        target_id=str(user.id),
        detail={"username": user.username, "role": user.role},
    )
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.patch("/{user_id}", response_model=UserOut)
def update_user(
    user_id: uuid.UUID,
    payload: AdminUserUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy user")

    if payload.email is not None:
        email = payload.email.strip().lower()
        dup = db.scalar(select(User.id).where(User.email == email, User.id != user_id))
        if dup:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email đã được sử dụng")
        user.email = email
    if payload.username is not None:
        uname = payload.username.strip().lower()
        dup = db.scalar(select(User.id).where(User.username == uname, User.id != user_id))
        if dup:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username đã được sử dụng")
        user.username = uname
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.role is not None:
        if user.id == admin.id and payload.role != "admin":
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Không thể tự hạ quyền admin của chính mình")
        user.role = payload.role
    if payload.is_active is not None:
        if user.id == admin.id and not payload.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Không thể tự khóa tài khoản của chính mình")
        user.is_active = payload.is_active
    if payload.password:
        user.password_hash = hash_password(payload.password)

    log_audit(
        db,
        actor=admin,
        action="admin.user.update",
        target_type="user",
        target_id=str(user.id),
        detail={"username": user.username, "role": user.role, "is_active": user.is_active},
    )
    db.commit()
    db.refresh(user)
    return UserOut.model_validate(user)


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if user_id == admin.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Không thể xóa chính tài khoản đang đăng nhập")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy user")

    uname = user.username
    db.delete(user)
    log_audit(
        db,
        actor=admin,
        action="admin.user.delete",
        target_type="user",
        target_id=str(user_id),
        detail={"username": uname},
    )
    db.commit()
