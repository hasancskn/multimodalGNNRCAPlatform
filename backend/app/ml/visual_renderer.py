import base64
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from app.core.config import get_settings
from app.core.crypto import decrypt_secret, validate_outbound_url

matplotlib.use("Agg")


class VisualAcquisitionService:
    """
    3-Channel Visual Acquisition Engine:
      1. Grafana Snapshot via Grafana Image Renderer API (/render/d/<uid>)
      2. Built-in Synthetic 4-Panel Observability Dashboard Renderer (1280x720 PNG)
      3. Manual Uploaded / Clipboard-Pasted Screenshots (PNG/JPG/WebP)
    """

    def __init__(self, media_dir: str | None = None):
        settings = get_settings()
        self.media_dir = Path(media_dir or settings.media_dir)
        self.media_dir.mkdir(parents=True, exist_ok=True)

    async def capture_grafana_snapshot(
        self,
        grafana_url: str,
        api_token: str,
        dashboard_uid: str,
        service_name: str,
        from_ms: int | None = None,
        to_ms: int | None = None,
        panel_id: int | None = None,
        timeout_sec: float = 15.0,
    ) -> str | None:
        """Channel 1: Fetch rendered PNG snapshot from connected Grafana Image Renderer."""
        ok_url, _ = validate_outbound_url(grafana_url)
        if not ok_url:
            return None
        settings = get_settings()
        base = grafana_url.rstrip("/")
        if panel_id is not None:
            endpoint = f"{base}/render/d-solo/{dashboard_uid}/nexus-rca"
        else:
            endpoint = f"{base}/render/d/{dashboard_uid}/nexus-rca"

        params: dict[str, Any] = {
            "width": 1280,
            "height": 720,
            "var-service": service_name,
            "kiosk": "true",
        }
        if panel_id is not None:
            params["panelId"] = panel_id
        if from_ms and to_ms:
            params["from"] = from_ms
            params["to"] = to_ms

        plain_token = decrypt_secret(api_token)
        headers = {"Authorization": f"Bearer {plain_token}"} if plain_token else {}
        try:
            async with httpx.AsyncClient(timeout=timeout_sec, verify=settings.outbound_tls_verify) as client:
                resp = await client.get(endpoint, params=params, headers=headers)
                if resp.status_code == 200 and resp.headers.get("content-type", "").startswith("image/"):
                    filename = f"grafana_{service_name}_{uuid.uuid4().hex[:10]}.png"
                    target = self.media_dir / filename
                    target.write_bytes(resp.content)
                    return f"/media/{filename}"
        except Exception:
            return None
        return None

    def render_synthetic_dashboard(
        self,
        incident_code: str,
        suspect_service: str,
        neighbors: list[str],
        metrics_series: dict[str, list[dict[str, Any]]],
        fault_start_idx: int,
        fault_end_idx: int,
    ) -> str:
        """
        Channel 2: Built-in high-contrast 4-panel observability dashboard renderer (1280x720 PNG).
        Panels:
          1. p95 Latency (ms)
          2. 5xx Error Rate (%)
          3. CPU Utilization (cores)
          4. Anon Memory (MB) & DB Pool Usage (%)
        """
        plt.rcParams.update(
            {
                "font.family": "DejaVu Sans",
                "axes.edgecolor": "#CBD5E1",
                "axes.linewidth": 0.9,
                "grid.color": "#E2E8F0",
                "grid.linestyle": "--",
                "grid.linewidth": 0.6,
            }
        )

        fig, axes = plt.subplots(2, 2, figsize=(12.8, 7.2), dpi=100)
        fig.patch.set_facecolor("#FFFFFF")

        services_to_plot = [suspect_service] + [n for n in neighbors if n != suspect_service and n in metrics_series][:3]
        palette = {
            0: ("#DC2626", 2.3, "-"),   # Suspect service: Critical Red
            1: ("#1D4ED8", 1.5, "-"),   # 1-hop neighbor 1: Enterprise Blue
            2: ("#D97706", 1.4, "--"),  # 1-hop neighbor 2: Amber
            3: ("#475569", 1.3, ":"),   # 1-hop neighbor 3: Slate
        }

        panels = [
            (axes[0, 0], "p95_latency_ms", "p95 Gecikme (ms)", "ms"),
            (axes[0, 1], "error_rate_5xx", "5xx Hata Oranı (%)", "%"),
            (axes[1, 0], "cpu_cores", "CPU Kullanımı (cores)", "cores"),
            (axes[1, 1], "anon_or_db", "Anon Bellek (MB) / DB Havuzu (%)", "MB / %"),
        ]

        # Decide whether Panel 4 focuses on db_pool_used or anon_memory_mb based on suspect variance
        suspect_rows = metrics_series.get(suspect_service, [])
        db_vals = [float(r["db_pool_used"]) for r in suspect_rows if r.get("db_pool_used") is not None]
        anon_vals = [float(r["anon_memory_mb"]) for r in suspect_rows if r.get("anon_memory_mb") is not None]
        use_db_panel = (len(db_vals) >= 3 and max(db_vals) >= 75.0)
        panel4_field = "db_pool_used" if use_db_panel else "anon_memory_mb"
        panel4_title = "DB Bağlantı Havuzu Kullanımı (%)" if use_db_panel else "cgroup v2 Anon Bellek (MB — Page Cache Hariç)"
        panel4_unit = "%" if use_db_panel else "MB"

        for ax, field, title, unit in panels:
            actual_field = panel4_field if field == "anon_or_db" else field
            actual_title = panel4_title if field == "anon_or_db" else title
            actual_unit = panel4_unit if field == "anon_or_db" else unit

            ax.set_facecolor("#F8FAFC")
            ax.grid(True, alpha=0.8)

            max_len = 0
            for idx_s, svc in enumerate(services_to_plot):
                rows = metrics_series.get(svc, [])
                if not rows:
                    continue
                xs = np.arange(len(rows))
                max_len = max(max_len, len(rows))
                ys = np.array(
                    [float(r[actual_field]) if r.get(actual_field) is not None else np.nan for r in rows],
                    dtype=float,
                )
                color, lw, ls = palette.get(idx_s, ("#64748B", 1.2, "-"))
                label = f"{svc} (ODAK)" if idx_s == 0 else svc
                ax.plot(xs, ys, color=color, linewidth=lw, linestyle=ls, label=label, marker="o" if idx_s == 0 else None, markersize=2.8)

                # Mark missing segments explicitly for service-down visibility
                if idx_s == 0 and np.isnan(ys).any():
                    nan_idx = np.where(np.isnan(ys))[0]
                    ax.axvspan(nan_idx[0] - 0.3, nan_idx[-1] + 0.3, facecolor="#FEE2E2", alpha=0.65, hatch="//", edgecolor="#DC2626")

            # Fault window highlight band
            if max_len > 0:
                fs = max(0, min(fault_start_idx, max_len - 1))
                fe = max(fs, min(fault_end_idx, max_len - 1))
                ax.axvspan(fs, fe, color="#DC2626", alpha=0.11, label="Hata Penceresi" if actual_field == "p95_latency_ms" else None)
                ax.axvline(fs, color="#DC2626", linestyle="--", linewidth=0.9, alpha=0.75)

            ax.set_title(actual_title, fontsize=10.5, fontweight="bold", color="#0F172A", loc="left", pad=8)
            ax.set_ylabel(actual_unit, fontsize=8.5, color="#334155")
            ax.set_xlabel("15sn Pencere İndeksi", fontsize=8, color="#475569")
            ax.tick_params(labelsize=8, colors="#334155")
            ax.legend(loc="upper left", fontsize=7.5, frameon=True, facecolor="#FFFFFF", edgecolor="#CBD5E1")

        ts_label = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        fig.suptitle(
            f"NEXUS RCA TELEMETRİ PANOSU  |  OLAY: {incident_code}  |  ODAK SERVİS: {suspect_service}  |  {ts_label}",
            fontsize=11.5,
            fontweight="bold",
            color="#0F172A",
            x=0.02,
            ha="left",
            y=0.98,
        )
        plt.tight_layout(rect=[0.0, 0.0, 1.0, 0.94])

        filename = f"synth_{incident_code.lower()}_{uuid.uuid4().hex[:8]}.png"
        target = self.media_dir / filename
        fig.savefig(target, dpi=100)
        plt.close(fig)
        return f"/media/{filename}"

    def save_uploaded_screenshot(self, raw_bytes: bytes, original_filename: str = "upload.png") -> str:
        """Channel 3: Validate and store user-uploaded or Ctrl+V pasted dashboard images."""
        ext = Path(original_filename).suffix.lower()
        if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
            ext = ".png"
        filename = f"manual_{uuid.uuid4().hex[:12]}{ext}"
        target = self.media_dir / filename
        target.write_bytes(raw_bytes)
        # Validate image integrity with Pillow
        try:
            with Image.open(target) as img:
                img.verify()
        except Exception:
            target.unlink(missing_ok=True)
            raise ValueError("Yüklenen dosya geçerli bir PNG/JPG/WebP görseli değil.")
        return f"/media/{filename}"

    def resolve_disk_path(self, media_url: str) -> Path | None:
        if not media_url:
            return None
        name = Path(media_url).name
        candidate = self.media_dir / name
        return candidate if candidate.exists() else None

    def encode_image_base64(self, media_url: str) -> str | None:
        path = self.resolve_disk_path(media_url)
        if not path:
            return None
        return base64.b64encode(path.read_bytes()).decode("ascii")


_visual_service = VisualAcquisitionService()


def get_visual_service() -> VisualAcquisitionService:
    return _visual_service
