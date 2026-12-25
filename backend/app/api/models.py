from collections import defaultdict
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import record_audit
from app.core.config import get_settings
from app.core.crypto import decrypt_secret, encrypt_secret, validate_outbound_url
from app.core.database import get_db
from app.core.redis_bus import get_redis_bus
from app.core.security import require_role_if_strict
from app.ml.anomaly_detector import analyze_service_window
from app.ml.gnn_engine import get_gnn_engine
from app.models.entities import Incident, ModelConfiguration, TrainingRun, User
from app.schemas.dto import ModelConfigUpdateRequest

router = APIRouter(prefix="/api/v1/models", tags=["models"])


def _serialize_config(c: ModelConfiguration) -> dict:
    return {
        "id": c.id,
        "active_feature_mode": c.active_feature_mode,
        "gnn_architecture": c.gnn_architecture,
        "gat_heads": c.gat_heads,
        "gat_hidden_dim": c.gat_hidden_dim,
        "z_threshold": c.z_threshold,
        "window_seconds": c.window_seconds,
        "top_k": c.top_k,
        "vlm_enabled": c.vlm_enabled,
        "vlm_provider_type": c.vlm_provider_type,
        "vlm_base_url": c.vlm_base_url,
        "vlm_model_name": c.vlm_model_name,
        "vlm_api_key_set": bool(c.vlm_api_key),
        "vlm_qlora_adapter": c.vlm_qlora_adapter,
        "last_trained_at": c.last_trained_at.isoformat() if c.last_trained_at else None,
        "training_samples_count": c.training_samples_count,
        "trained_checkpoint_active": get_gnn_engine().is_trained,
        "metrics": c.metrics_json,
        "updated_at": c.updated_at.isoformat(),
    }


@router.get("/config")
async def get_model_config(db: AsyncSession = Depends(get_db)):
    cfg = (await db.execute(select(ModelConfiguration).where(ModelConfiguration.key == "default"))).scalar_one_or_none()
    if not cfg:
        cfg = ModelConfiguration(key="default")
        db.add(cfg)
        await db.commit()
        await db.refresh(cfg)
    return _serialize_config(cfg)


@router.put("/config")
async def update_model_config(
    payload: ModelConfigUpdateRequest,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(require_role_if_strict("SRE")),
):
    cfg = (await db.execute(select(ModelConfiguration).where(ModelConfiguration.key == "default"))).scalar_one_or_none()
    if not cfg:
        cfg = ModelConfiguration(key="default")
        db.add(cfg)

    updates = payload.model_dump(exclude_none=True)
    if "vlm_base_url" in updates and updates["vlm_base_url"]:
        ok_url, reason = validate_outbound_url(updates["vlm_base_url"])
        if not ok_url:
            raise HTTPException(status_code=400, detail=reason)
    for field, val in updates.items():
        if field == "vlm_api_key":
            if val == "••••••••" or not val:
                continue
            val = encrypt_secret(val)
        setattr(cfg, field, val)

    await record_audit(
        db,
        user.email if user else "sre-console@nexus-rca.local",
        user.role if user else "SRE",
        "MODEL_CONFIG_UPDATE",
        "model_config",
        "default",
        {k: v for k, v in updates.items() if k != "vlm_api_key"},
    )
    await db.commit()
    await db.refresh(cfg)
    return _serialize_config(cfg)


@router.post("/train")
async def trigger_gnn_retraining(
    epochs: int = 45,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(require_role_if_strict("SRE")),
):
    """Human-in-the-Loop GAT + GCN retraining on all SRE-confirmed incidents."""
    started = datetime.now(timezone.utc)
    cfg = (await db.execute(select(ModelConfiguration).where(ModelConfiguration.key == "default"))).scalar_one_or_none()
    confirmed_incidents = (
        await db.execute(select(Incident).where(Incident.confirmed_root_cause.is_not(None)))
    ).scalars().all()

    samples = []
    for inc in confirmed_incidents:
        topo = inc.topology_snapshot_json or {}
        series = inc.metrics_series_json or {}
        services = [n["name"] for n in topo.get("nodes", [])] or list(series.keys())
        if not services or inc.confirmed_root_cause not in services:
            continue
        edges = [
            {"source_service": e.get("source"), "target_service": e.get("target"), "call_rate": e.get("call_rate", 10.0)}
            for e in topo.get("edges", [])
        ]
        anomalies = {}
        for svc in services:
            pts = series.get(svc, [])
            split = max(int(len(pts) * 0.58), 1)
            anomalies[svc] = analyze_service_window(
                svc, pts[:split], pts[split:], z_threshold=cfg.z_threshold if cfg else 3.5
            )
        logs_by_service = defaultdict(list)
        for t in inc.template_diff_json or []:
            logs_by_service[t.get("service_name", services[0])].append(
                {"level": "ERROR" if t.get("error_count", 0) > 0 else "INFO", "raw_message": t.get("sample_raw") or t.get("template", "")}
            )
        samples.append(
            {
                "services": services,
                "edges": edges,
                "anomalies": anomalies,
                "logs_by_service": logs_by_service,
                "ground_truth_service": inc.confirmed_root_cause,
            }
        )

    engine = get_gnn_engine()
    result = engine.train_on_confirmed_incidents(
        samples=samples,
        feature_mode=cfg.active_feature_mode if cfg else "T+LT",
        epochs=max(10, min(epochs, 150)),
        gat_heads=cfg.gat_heads if cfg else 4,
        gat_hidden_dim=cfg.gat_hidden_dim if cfg else 32,
    )
    finished = datetime.now(timezone.utc)

    run = TrainingRun(
        started_at=started,
        finished_at=finished,
        status=result["status"],
        feature_mode=cfg.active_feature_mode if cfg else "T+LT",
        samples_used=result["samples_used"],
        epochs=result["epochs"],
        final_loss=result["final_loss"],
        top1_accuracy=result["top1_accuracy"],
        top3_accuracy=result["top3_accuracy"],
        mrr=result["mrr"],
        notes=result["notes"],
    )
    db.add(run)

    if cfg and result["status"] == "completed":
        cfg.last_trained_at = finished
        cfg.training_samples_count = result["samples_used"]

    await record_audit(
        db,
        user.email if user else "sre-console@nexus-rca.local",
        user.role if user else "SRE",
        "GNN_RETRAIN",
        "model",
        "GAT+GCN",
        result,
    )
    await db.commit()
    await db.refresh(run)
    await get_redis_bus().publish_event(
        "model_trained",
        {
            "run_id": run.id,
            "samples_used": result["samples_used"],
            "top1_accuracy": result["top1_accuracy"],
            "final_loss": result["final_loss"],
        },
    )

    return {
        "run_id": run.id,
        **result,
    }


@router.get("/training-runs")
async def list_training_runs(db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(TrainingRun).order_by(desc(TrainingRun.started_at)).limit(25))).scalars().all()
    return [
        {
            "id": r.id,
            "started_at": r.started_at.isoformat(),
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "status": r.status,
            "feature_mode": r.feature_mode,
            "samples_used": r.samples_used,
            "epochs": r.epochs,
            "final_loss": r.final_loss,
            "top1_accuracy": r.top1_accuracy,
            "top3_accuracy": r.top3_accuracy,
            "mrr": r.mrr,
            "notes": r.notes,
        }
        for r in rows
    ]


@router.post("/test-vlm")
async def test_vlm_endpoint(db: AsyncSession = Depends(get_db)):
    cfg = (await db.execute(select(ModelConfiguration).where(ModelConfiguration.key == "default"))).scalar_one_or_none()
    if not cfg:
        return {"ok": False, "message": "Model yapılandırması bulunamadı."}
    ok_url, reason = validate_outbound_url(cfg.vlm_base_url)
    if not ok_url:
        return {"ok": False, "message": reason}
    settings = get_settings()
    url = cfg.vlm_base_url.rstrip("/") + "/models"
    plain_key = decrypt_secret(cfg.vlm_api_key)
    headers = {"Authorization": f"Bearer {plain_key}"} if plain_key else {}
    try:
        async with httpx.AsyncClient(timeout=8.0, verify=settings.outbound_tls_verify) as client:
            resp = await client.get(url, headers=headers)
            if 200 <= resp.status_code < 300:
                return {"ok": True, "message": f"VLM API erişilebilir (HTTP {resp.status_code}) — Model: {cfg.vlm_model_name}"}
            return {"ok": False, "message": f"VLM API HTTP {resp.status_code} döndürdü. Deterministik CV Fallback devrede kalacaktır."}
    except Exception as exc:
        return {
            "ok": False,
            "message": f"VLM sunucusuna ulaşılamadı ({type(exc).__name__}). Sistem kesintisiz olarak Deterministik CV + Kural Tabanlı Fallback modunda çalışmaya devam eder.",
        }
