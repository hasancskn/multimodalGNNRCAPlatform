import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from drain3 import TemplateMiner
from drain3.file_persistence import FilePersistence
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer

from app.core.config import get_settings


@dataclass
class ParsedLogResult:
    cluster_id: int
    template: str
    param_count: int
    change_type: str


class DrainLogProcessor:
    """Production Drain3 template miner (depth=4, sim_th=0.4) with domain masking, optional disk persistence, and feature extractors."""

    def __init__(
        self,
        depth: int = 4,
        sim_th: float = 0.4,
        max_children: int = 100,
        persistence_path: str | None = None,
    ):
        config = TemplateMinerConfig()
        config.drain_depth = depth
        config.drain_sim_th = sim_th
        config.drain_max_children = max_children
        config.drain_extra_delimiters = ["=", ":", ",", ";", "[", "]", "(", ")"]
        config.masking_instructions = [
            MaskingInstruction(
                r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b",
                "<UUID>",
            ),
            MaskingInstruction(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?\b", "<IP>"),
            MaskingInstruction(r"\b0x[0-9a-fA-F]+\b", "<HEX>"),
            MaskingInstruction(r"\b[0-9a-fA-F]{16,}\b", "<HEX>"),
            MaskingInstruction(r"\b\d+(?:\.\d+)?(?:ms|s|us|mb|gb|kb|%)\b", "<QUANT>"),
            MaskingInstruction(r"\b\d+(?:\.\d+)?\b", "<NUM>"),
        ]
        persistence = None
        if persistence_path:
            p = Path(persistence_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            persistence = FilePersistence(str(p))
            config.snapshot_interval_minutes = 1
        self.miner = TemplateMiner(persistence_handler=persistence, config=config)

    def parse_line(self, raw_message: str) -> ParsedLogResult:
        cleaned = re.sub(r"\s+", " ", (raw_message or "").strip())
        if not cleaned:
            return ParsedLogResult(cluster_id=0, template="<EMPTY>", param_count=0, change_type="none")
        res = self.miner.add_log_message(cleaned)
        template = res["template_mined"]
        param_count = len(re.findall(r"<[^>]+>", template))
        return ParsedLogResult(
            cluster_id=int(res["cluster_id"]),
            template=template,
            param_count=param_count,
            change_type=str(res.get("change_type", "none")),
        )

    def parse_batch(self, messages: list[str]) -> list[ParsedLogResult]:
        return [self.parse_line(msg) for msg in messages]

    def save_state(self) -> None:
        if self.miner.persistence_handler is not None:
            try:
                self.miner.save_state("batch_flush")
            except Exception:
                pass


# Global persistent miner for live ingestion (preserves Drain3 cluster IDs across restarts)
_live_miner: DrainLogProcessor | None = None


def get_live_drain_processor() -> DrainLogProcessor:
    global _live_miner
    if _live_miner is None:
        settings = get_settings()
        state_file = str(Path(settings.model_artifacts_dir) / "drain3_state.bin")
        _live_miner = DrainLogProcessor(depth=4, sim_th=0.4, persistence_path=state_file)
    return _live_miner


def compute_template_diff(
    baseline_logs: list[dict[str, Any]],
    fault_logs: list[dict[str, Any]],
    processor: DrainLogProcessor | None = None,
    top_n: int = 12,
) -> list[dict[str, Any]]:
    """Compare Drain3 templates between baseline and fault windows to surface novel & surging patterns."""
    proc = processor or DrainLogProcessor(depth=4, sim_th=0.4)

    base_counts: Counter[tuple[str, str]] = Counter()
    fault_counts: Counter[tuple[str, str]] = Counter()
    error_counts: Counter[tuple[str, str]] = Counter()
    sample_raw: dict[tuple[str, str], str] = {}
    cluster_ids: dict[tuple[str, str], int] = {}

    for item in baseline_logs:
        svc = str(item.get("service_name") or item.get("service") or "unknown")
        msg = str(item.get("raw_message") or item.get("message") or "")
        parsed = proc.parse_line(msg)
        key = (svc, parsed.template)
        base_counts[key] += 1
        cluster_ids[key] = parsed.cluster_id
        sample_raw.setdefault(key, msg)

    for item in fault_logs:
        svc = str(item.get("service_name") or item.get("service") or "unknown")
        msg = str(item.get("raw_message") or item.get("message") or "")
        lvl = str(item.get("level") or "INFO").upper()
        parsed = proc.parse_line(msg)
        key = (svc, parsed.template)
        fault_counts[key] += 1
        cluster_ids[key] = parsed.cluster_id
        if lvl in {"ERROR", "FATAL", "CRITICAL", "ERR", "WARN", "WARNING"} or any(
            tok in msg.lower() for tok in ("error", "exception", "timeout", "oom", "exhausted", "refused", "failed", "503", "500")
        ):
            error_counts[key] += 1
        sample_raw[key] = msg

    all_keys = set(base_counts.keys()) | set(fault_counts.keys())
    diffs: list[dict[str, Any]] = []
    for key in all_keys:
        svc, tmpl = key
        b_cnt = base_counts[key]
        f_cnt = fault_counts[key]
        if f_cnt == 0:
            continue
        is_novel = b_cnt == 0
        ratio = float(f_cnt) / float(max(b_cnt, 1))
        err_cnt = error_counts[key]
        score = (3.0 if is_novel else 1.0) * (1.0 + np.log1p(f_cnt)) * (1.5 if err_cnt > 0 else 0.7) * min(ratio, 20.0)
        diffs.append(
            {
                "service_name": svc,
                "cluster_id": cluster_ids.get(key, 0),
                "template": tmpl,
                "baseline_count": int(b_cnt),
                "fault_count": int(f_cnt),
                "error_count": int(err_cnt),
                "ratio": round(ratio, 2),
                "is_novel": is_novel,
                "surge_score": round(float(score), 3),
                "sample_raw": sample_raw.get(key, "")[:320],
            }
        )

    diffs.sort(key=lambda d: d["surge_score"], reverse=True)
    return diffs[:top_n]


def build_log_feature_matrix(
    services: list[str],
    logs_by_service: dict[str, list[dict[str, Any]]],
    feature_mode: str = "T+LT",
    svd_dim: int = 8,
) -> tuple[np.ndarray, dict[str, Any]]:
    """
    Build per-service log representation according to thesis feature mode:
      - T:    zero log features (telemetry only)
      - T+LC: log count, error/warn count, error ratio, unique template count (4 dims)
      - T+LT: LC + TF-IDF + TruncatedSVD over Drain3 templates (default production mode)
      - T+LE: optional Sentence-Transformers MiniLM if installed, else enriched n-gram SVD
    """
    mode = (feature_mode or "T+LT").upper()
    n_svc = len(services)
    if mode == "T" or n_svc == 0:
        return np.zeros((n_svc, 0), dtype=np.float32), {"mode": "T", "log_feature_dim": 0}

    proc = DrainLogProcessor(depth=4, sim_th=0.4)
    lc_rows: list[list[float]] = []
    service_docs: list[str] = []

    for svc in services:
        entries = logs_by_service.get(svc, [])
        total = len(entries)
        err_cnt = 0
        warn_cnt = 0
        templates: list[str] = []
        for entry in entries:
            msg = str(entry.get("raw_message") or entry.get("message") or "")
            lvl = str(entry.get("level") or "INFO").upper()
            if lvl in {"ERROR", "FATAL", "CRITICAL", "ERR"} or any(
                k in msg.lower() for k in ("error", "exception", "timeout", "oom", "exhausted", "panic", "refused", "failed")
            ):
                err_cnt += 1
            elif lvl in {"WARN", "WARNING"}:
                warn_cnt += 1
            tmpl = entry.get("template_text") or proc.parse_line(msg).template
            templates.append(tmpl)

        unique_tmpl = len(set(templates))
        err_ratio = float(err_cnt) / float(max(total, 1))
        lc_rows.append(
            [
                float(np.log1p(total)),
                float(np.log1p(err_cnt)),
                float(err_ratio),
                float(np.log1p(unique_tmpl + warn_cnt * 0.25)),
            ]
        )
        service_docs.append(" ".join(templates) if templates else "empty_service_log")

    lc_mat = np.asarray(lc_rows, dtype=np.float32)
    if mode == "T+LC":
        return lc_mat, {"mode": "T+LC", "log_feature_dim": int(lc_mat.shape[1])}

    # T+LE optional Sentence-Transformers check
    if mode == "T+LE":
        try:
            from sentence_transformers import SentenceTransformer  # type: ignore

            model = SentenceTransformer("all-MiniLM-L6-v2")
            emb = model.encode(service_docs, normalize_embeddings=True)
            emb_arr = np.asarray(emb, dtype=np.float32)
            # Compress via SVD to keep GNN input dimension compact and consistent
            target_dim = min(svd_dim, emb_arr.shape[1], max(1, n_svc - 1))
            if emb_arr.shape[1] > target_dim and n_svc > 2:
                emb_arr = TruncatedSVD(n_components=target_dim, random_state=42).fit_transform(emb_arr)
            if emb_arr.shape[1] < svd_dim:
                pad = np.zeros((n_svc, svd_dim - emb_arr.shape[1]), dtype=np.float32)
                emb_arr = np.hstack([emb_arr, pad])
            full = np.hstack([lc_mat, emb_arr[:, :svd_dim].astype(np.float32)])
            return full, {"mode": "T+LE", "encoder": "all-MiniLM-L6-v2", "log_feature_dim": int(full.shape[1])}
        except Exception:
            # Graceful fallback to word+char n-gram TF-IDF + SVD
            pass

    # Default T+LT: TF-IDF + TruncatedSVD on Drain3 templates
    try:
        ngram_range = (1, 2) if mode == "T+LT" else (1, 3)
        vec = TfidfVectorizer(max_features=256, ngram_range=ngram_range, token_pattern=r"(?u)\b\w+\b|<[A-Z]+>")
        tfidf = vec.fit_transform(service_docs)
        max_comp = min(svd_dim, tfidf.shape[1] - 1, max(1, n_svc - 1))
        if max_comp >= 1 and tfidf.shape[1] > 1:
            svd = TruncatedSVD(n_components=max_comp, random_state=42)
            reduced = svd.fit_transform(tfidf).astype(np.float32)
        else:
            reduced = tfidf.toarray().astype(np.float32)
    except Exception:
        reduced = np.zeros((n_svc, svd_dim), dtype=np.float32)

    if reduced.shape[1] < svd_dim:
        pad = np.zeros((n_svc, svd_dim - reduced.shape[1]), dtype=np.float32)
        reduced = np.hstack([reduced, pad])
    else:
        reduced = reduced[:, :svd_dim]

    full = np.hstack([lc_mat, reduced])
    return full, {
        "mode": mode,
        "encoder": "drain3_tfidf_svd" if mode == "T+LT" else "drain3_ngram_svd_fallback",
        "log_feature_dim": int(full.shape[1]),
    }
