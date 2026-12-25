from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import record_audit
from app.connectors.notifications import send_channel_notification
from app.core.crypto import decrypt_secret, encrypt_secret, validate_outbound_url
from app.core.database import get_db
from app.core.security import require_role_if_strict
from app.models.entities import NotificationChannel, User
from app.schemas.dto import NotificationChannelCreateRequest, NotificationChannelUpdateRequest

router = APIRouter(prefix="/api/v1/notifications", tags=["notifications"])


def _mask_url(encrypted_url: str) -> str:
    raw = decrypt_secret(encrypted_url)
    if len(raw) <= 28:
        return "••••••••"
    return f"{raw[:22]}••••{raw[-6:]}"


def _serialize(ch: NotificationChannel) -> dict:
    return {
        "id": ch.id,
        "name": ch.name,
        "channel_type": ch.channel_type,
        "webhook_url_masked": _mask_url(ch.webhook_url),
        "has_signing_secret": bool(ch.signing_secret),
        "min_severity": ch.min_severity,
        "is_enabled": ch.is_enabled,
        "last_sent_at": ch.last_sent_at.isoformat() if ch.last_sent_at else None,
        "last_status": ch.last_status,
        "last_message": ch.last_message,
        "created_at": ch.created_at.isoformat(),
    }


@router.get("")
async def list_notification_channels(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(NotificationChannel).order_by(NotificationChannel.id))).scalars().all()
    return [_serialize(r) for r in rows]


@router.post("", status_code=201)
async def create_notification_channel(
    payload: NotificationChannelCreateRequest,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(require_role_if_strict("SRE")),
):
    ok, reason = validate_outbound_url(payload.webhook_url)
    if not ok:
        raise HTTPException(status_code=400, detail=reason)

    ch = NotificationChannel(
        name=payload.name.strip(),
        channel_type=payload.channel_type,
        webhook_url=encrypt_secret(payload.webhook_url.strip()),
        signing_secret=encrypt_secret(payload.signing_secret.strip()) if payload.signing_secret.strip() else "",
        min_severity=payload.min_severity,
        is_enabled=payload.is_enabled,
        last_status="untested",
    )
    db.add(ch)
    await db.flush()
    await record_audit(
        db,
        user.email if user else "sre-console@nexus-rca.local",
        user.role if user else "SRE",
        "NOTIFICATION_CHANNEL_CREATE",
        "notification_channel",
        str(ch.id),
        {"name": ch.name, "type": ch.channel_type},
    )
    await db.commit()
    await db.refresh(ch)
    return _serialize(ch)


@router.put("/{channel_id}")
async def update_notification_channel(
    channel_id: int,
    payload: NotificationChannelUpdateRequest,
    db: AsyncSession = Depends(get_db),
    _: User | None = Depends(require_role_if_strict("SRE")),
):
    ch = (await db.execute(select(NotificationChannel).where(NotificationChannel.id == channel_id))).scalar_one_or_none()
    if not ch:
        raise HTTPException(status_code=404, detail="Bildirim kanalı bulunamadı.")

    if payload.name is not None:
        ch.name = payload.name.strip()
    if payload.webhook_url is not None and payload.webhook_url.strip():
        ok, reason = validate_outbound_url(payload.webhook_url)
        if not ok:
            raise HTTPException(status_code=400, detail=reason)
        ch.webhook_url = encrypt_secret(payload.webhook_url.strip())
    if payload.signing_secret is not None:
        ch.signing_secret = encrypt_secret(payload.signing_secret.strip()) if payload.signing_secret.strip() else ""
    if payload.min_severity is not None:
        ch.min_severity = payload.min_severity
    if payload.is_enabled is not None:
        ch.is_enabled = payload.is_enabled

    await db.commit()
    await db.refresh(ch)
    return _serialize(ch)


@router.delete("/{channel_id}")
async def delete_notification_channel(
    channel_id: int,
    db: AsyncSession = Depends(get_db),
    _: User | None = Depends(require_role_if_strict("SRE")),
):
    ch = (await db.execute(select(NotificationChannel).where(NotificationChannel.id == channel_id))).scalar_one_or_none()
    if not ch:
        raise HTTPException(status_code=404, detail="Bildirim kanalı bulunamadı.")
    await db.delete(ch)
    await db.commit()
    return {"status": "deleted", "id": channel_id}


@router.post("/{channel_id}/test")
async def test_notification_channel(
    channel_id: int,
    db: AsyncSession = Depends(get_db),
    _: User | None = Depends(require_role_if_strict("SRE")),
):
    ch = (await db.execute(select(NotificationChannel).where(NotificationChannel.id == channel_id))).scalar_one_or_none()
    if not ch:
        raise HTTPException(status_code=404, detail="Bildirim kanalı bulunamadı.")

    sample = {
        "id": 1,
        "code": "INC-TEST-0001",
        "title": "Nexus RCA Bildirim Kanalı Bağlantı Testi",
        "severity": "high",
        "status": "open",
        "top_suspect_service": "order-service",
        "fault_category": "Connectivity Test",
        "confidence": 0.94,
        "summary": "Bu mesaj Nexus RCA Platform ChatOps/Webhook doğrulaması için gönderildi.",
    }
    ok, msg = await send_channel_notification(ch, sample)
    ch.last_sent_at = datetime.now(timezone.utc)
    ch.last_status = "ok" if ok else "failed"
    ch.last_message = msg
    await db.commit()
    return {"ok": ok, "status": ch.last_status, "message": msg}
