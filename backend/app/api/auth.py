from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.security import (
    create_access_token,
    generate_api_key,
    get_current_user,
    hash_password,
    require_role,
    verify_password,
)
from app.models.entities import ApiKey, AuditLog, User
from app.schemas.dto import CreateApiKeyRequest, CreateUserRequest, LoginRequest, TokenResponse

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


async def record_audit(
    db: AsyncSession,
    actor_email: str,
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: str = "",
    details: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            actor_email=actor_email,
            actor_role=actor_role,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id),
            details_json=details or {},
        )
    )


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.email == payload.email.strip().lower()))
    user = result.scalar_one_or_none()
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="E-posta veya parola hatalı.")

    token = create_access_token(user.id, user.email, user.role)
    await record_audit(db, user.email, user.role, "USER_LOGIN", "user", str(user.id))
    await db.commit()
    return TokenResponse(
        access_token=token,
        user={
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "is_active": user.is_active,
        },
    )


@router.get("/me")
async def get_me(user: User = Depends(get_current_user)):
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat(),
    }


@router.get("/users")
async def list_users(db: AsyncSession = Depends(get_db), _: User = Depends(require_role("Admin"))):
    rows = (await db.execute(select(User).order_by(User.id))).scalars().all()
    return [
        {
            "id": u.id,
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "is_active": u.is_active,
            "created_at": u.created_at.isoformat(),
        }
        for u in rows
    ]


@router.post("/users", status_code=201)
async def create_user(
    payload: CreateUserRequest,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_role("Admin")),
):
    email = payload.email.strip().lower()
    exists = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=409, detail="Bu e-posta adresi zaten kayıtlı.")
    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    await record_audit(db, admin.email, admin.role, "USER_CREATE", "user", str(user.id), {"role": user.role})
    await db.commit()
    return {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role}


@router.get("/audit-logs")
async def list_audit_logs(limit: int = 100, db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(AuditLog).order_by(desc(AuditLog.created_at)).limit(min(limit, 300)))).scalars().all()
    return [
        {
            "id": r.id,
            "actor_email": r.actor_email,
            "actor_role": r.actor_role,
            "action": r.action,
            "resource_type": r.resource_type,
            "resource_id": r.resource_id,
            "details": r.details_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/api-keys")
async def list_api_keys(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(ApiKey).order_by(desc(ApiKey.created_at)))).scalars().all()
    return [
        {
            "id": k.id,
            "name": k.name,
            "key_prefix": k.key_prefix,
            "scopes": k.scopes,
            "is_active": k.is_active,
            "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
            "created_by": k.created_by,
            "created_at": k.created_at.isoformat(),
        }
        for k in rows
    ]


@router.post("/api-keys", status_code=201)
async def create_api_key(
    payload: CreateApiKeyRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role("SRE")),
):
    raw_key, prefix, key_hash = generate_api_key()
    key = ApiKey(
        name=payload.name.strip(),
        key_prefix=prefix,
        key_hash=key_hash,
        scopes=payload.scopes,
        is_active=True,
        created_by=user.email,
    )
    db.add(key)
    await db.flush()
    await record_audit(db, user.email, user.role, "API_KEY_CREATE", "api_key", str(key.id), {"name": key.name})
    await db.commit()
    return {
        "id": key.id,
        "name": key.name,
        "key_prefix": key.key_prefix,
        "raw_key": raw_key,
        "scopes": key.scopes,
        "created_at": key.created_at.isoformat(),
    }


@router.delete("/api-keys/{key_id}")
async def revoke_api_key(
    key_id: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(require_role("SRE")),
):
    key = (await db.execute(select(ApiKey).where(ApiKey.id == key_id))).scalar_one_or_none()
    if not key:
        raise HTTPException(status_code=404, detail="API anahtarı bulunamadı.")
    key.is_active = False
    await record_audit(db, user.email, user.role, "API_KEY_REVOKE", "api_key", str(key.id), {"name": key.name})
    await db.commit()
    return {"status": "revoked", "id": key_id}
