import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import decrypt_secret, validate_outbound_url
from app.models.entities import Incident, NotificationChannel

SEVERITY_RANK = {"low": 1, "medium": 2, "high": 3, "critical": 4}


def build_chatops_payload(channel_type: str, incident_data: dict[str, Any]) -> dict[str, Any]:
    """Format rich Slack Block Kit, Microsoft Teams MessageCard, or structured Webhook payload."""
    settings = get_settings()
    code = incident_data["code"]
    title = incident_data["title"]
    severity = str(incident_data.get("severity", "high")).upper()
    suspect = incident_data.get("top_suspect_service", "unknown")
    category = incident_data.get("fault_category", "Unknown")
    confidence = round(float(incident_data.get("confidence", 0.0)) * 100, 1)
    summary = incident_data.get("summary", "")
    inc_id = incident_data.get("id")
    war_room_url = f"{settings.public_base_url.rstrip('/')}/incidents/{inc_id}" if inc_id else settings.public_base_url

    if channel_type == "slack":
        return {
            "text": f"[Nexus RCA | {severity}] {code}: {title} — Kök Neden: {suspect} (%{confidence})",
            "blocks": [
                {
                    "type": "header",
                    "text": {"type": "plain_text", "text": f"Nexus RCA Olay Uyarısı: {code} ({severity})"},
                },
                {
                    "type": "section",
                    "fields": [
                        {"type": "mrkdwn", "text": f"*Kök Neden Adayı (GAT):*\n`{suspect}`"},
                        {"type": "mrkdwn", "text": f"*Güven / Kategori:*\n%{confidence} · {category}"},
                    ],
                },
                {
                    "type": "section",
                    "text": {"type": "mrkdwn", "text": f"*Özet:* {summary or title}\n<{war_room_url}|Olay Savaş Odasını Aç>"},
                },
            ],
        }

    if channel_type == "teams":
        color = "DC2626" if severity == "CRITICAL" else ("D97706" if severity == "HIGH" else "1D4ED8")
        return {
            "@type": "MessageCard",
            "@context": "http://schema.org/extensions",
            "themeColor": color,
            "summary": f"Nexus RCA {code}: {suspect}",
            "title": f"Nexus RCA [{severity}] {code} — {title}",
            "sections": [
                {
                    "facts": [
                        {"name": "Kök Neden Servisi", "value": suspect},
                        {"name": "Hata Kategorisi", "value": category},
                        {"name": "Güven Skoru", "value": f"%{confidence}"},
                    ],
                    "text": summary or title,
                }
            ],
            "potentialAction": [
                {
                    "@type": "OpenUri",
                    "name": "Olay Savaş Odasını Aç",
                    "targets": [{"os": "default", "uri": war_room_url}],
                }
            ],
        }

    return {
        "event": "nexus.incident.created",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "war_room_url": war_room_url,
        "incident": incident_data,
    }


async def send_channel_notification(channel: NotificationChannel, incident_data: dict[str, Any]) -> tuple[bool, str]:
    settings = get_settings()
    raw_url = decrypt_secret(channel.webhook_url)
    ok_url, reason = validate_outbound_url(raw_url)
    if not ok_url:
        return False, reason

    payload = build_chatops_payload(channel.channel_type, incident_data)
    body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "User-Agent": f"NexusRCA/{settings.app_version}"}

    secret = decrypt_secret(channel.signing_secret)
    if secret:
        sig = hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
        headers["X-Nexus-Signature"] = f"sha256={sig}"

    try:
        async with httpx.AsyncClient(timeout=10.0, verify=settings.outbound_tls_verify) as client:
            resp = await client.post(raw_url, content=body_bytes, headers=headers)
            if 200 <= resp.status_code < 300:
                return True, f"Bildirim iletildi (HTTP {resp.status_code})"
            return False, f"Hedef sunucu HTTP {resp.status_code} döndürdü: {resp.text[:160]}"
    except Exception as exc:
        return False, f"Gönderim hatası ({type(exc).__name__}): {str(exc)[:160]}"


async def dispatch_incident_notifications(db: AsyncSession, inc: Incident) -> int:
    """Dispatch alerts to all enabled notification channels matching severity threshold."""
    channels = (
        await db.execute(select(NotificationChannel).where(NotificationChannel.is_enabled.is_(True)))
    ).scalars().all()
    if not channels:
        return 0

    inc_sev = SEVERITY_RANK.get(inc.severity.lower(), 2)
    rep = inc.vlm_report_json or {}
    payload_data = {
        "id": inc.id,
        "code": inc.code,
        "title": inc.title,
        "severity": inc.severity,
        "status": inc.status,
        "top_suspect_service": inc.top_suspect_service,
        "fault_category": rep.get("fault_category", "Unknown"),
        "confidence": rep.get("confidence", 0.0),
        "summary": rep.get("summary", ""),
    }

    sent_count = 0
    now = datetime.now(timezone.utc)
    for ch in channels:
        min_sev = SEVERITY_RANK.get(ch.min_severity.lower(), 3)
        if inc_sev < min_sev:
            continue
        ok, msg = await send_channel_notification(ch, payload_data)
        ch.last_sent_at = now
        ch.last_status = "ok" if ok else "failed"
        ch.last_message = msg
        if ok:
            sent_count += 1
    await db.commit()
    return sent_count
