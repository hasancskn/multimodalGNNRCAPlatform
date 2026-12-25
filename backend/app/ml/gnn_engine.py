import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import networkx as nx
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

from app.core.config import get_settings
from app.ml.anomaly_detector import ServiceAnomalySummary
from app.ml.drain_parser import build_log_feature_matrix

EDGE_FEAT_DIM = 3  # [log_call_rate, log_latency_ms, error_rate_ratio]


class EdgeFeaturedGATv2Layer(nn.Module):
    """
    Edge-Featured Multi-Head GATv2 Layer (Brody et al., ICLR 2022).
    Dynamic attention incorporating pairwise edge telemetry features:
      e_ij = a^T LeakyReLU(W_src h_i + W_dst h_j + W_edge e_ij_feat)
    """

    def __init__(
        self,
        in_features: int,
        out_features: int,
        heads: int = 4,
        edge_dim: int = EDGE_FEAT_DIM,
        concat: bool = True,
        dropout: float = 0.1,
    ):
        super().__init__()
        self.in_features = in_features
        self.out_features = out_features
        self.heads = heads
        self.concat = concat
        self.dropout = dropout

        self.W_src = nn.Linear(in_features, out_features * heads, bias=False)
        self.W_dst = nn.Linear(in_features, out_features * heads, bias=False)
        self.W_edge = nn.Linear(edge_dim, out_features * heads, bias=False)
        self.attn_vec = nn.Parameter(torch.empty(heads, out_features))
        self.bias = nn.Parameter(torch.zeros(out_features * heads if concat else out_features))
        self.reset_parameters()

    def reset_parameters(self) -> None:
        nn.init.xavier_uniform_(self.W_src.weight, gain=1.414)
        nn.init.xavier_uniform_(self.W_dst.weight, gain=1.414)
        nn.init.xavier_uniform_(self.W_edge.weight, gain=1.414)
        nn.init.xavier_uniform_(self.attn_vec, gain=1.414)

    def forward(
        self,
        x: torch.Tensor,
        adj_mask: torch.Tensor,
        edge_feats: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        # x: [N, Fin], adj_mask: [N, N], edge_feats: [N, N, E]
        n = x.size(0)
        h_src = self.W_src(x).view(n, self.heads, self.out_features)  # [N, H, F]
        h_dst = self.W_dst(x).view(n, self.heads, self.out_features)  # [N, H, F]
        h_edge = self.W_edge(edge_feats).view(n, n, self.heads, self.out_features)  # [N, N, H, F]

        # GATv2 dynamic attention: nonlinearity applied BEFORE dot product with attn_vec
        pair = h_src.unsqueeze(1) + h_dst.unsqueeze(0) + h_edge  # [N, N, H, F]
        e = torch.einsum("ijhf,hf->ijh", F.leaky_relu(pair, negative_slope=0.2), self.attn_vec)

        mask = adj_mask.unsqueeze(-1) <= 0
        e = e.masked_fill(mask, -1e9)
        alpha = F.softmax(e, dim=1)
        alpha_drop = F.dropout(alpha, p=self.dropout, training=self.training)

        out = torch.einsum("ijh,jhf->ihf", alpha_drop, h_dst)
        if self.concat:
            out = out.reshape(n, self.heads * self.out_features)
        else:
            out = out.mean(dim=1)
        out = out + self.bias
        return out, alpha.mean(dim=-1)


class TwoLayerGAT(nn.Module):
    """2-Layer Edge-Featured GATv2 (4 attention heads, ELU)."""

    def __init__(self, in_dim: int, hidden_dim: int = 32, heads: int = 4):
        super().__init__()
        self.in_dim = in_dim
        self.hidden_dim = hidden_dim
        self.heads = heads
        self.gat1 = EdgeFeaturedGATv2Layer(in_dim, hidden_dim, heads=heads, concat=True, dropout=0.1)
        self.gat2 = EdgeFeaturedGATv2Layer(hidden_dim * heads, hidden_dim, heads=1, concat=False, dropout=0.1)
        self.readout = nn.Linear(hidden_dim + in_dim, 1)

    def forward(
        self,
        x: torch.Tensor,
        adj_mask: torch.Tensor,
        edge_feats: torch.Tensor,
    ) -> tuple[torch.Tensor, torch.Tensor]:
        h1, alpha1 = self.gat1(x, adj_mask, edge_feats)
        h1 = F.elu(h1)
        h2, alpha2 = self.gat2(h1, adj_mask, edge_feats)
        h2 = F.elu(h2)
        logits = self.readout(torch.cat([h2, x], dim=-1)).squeeze(-1)
        attn = 0.5 * (alpha1 + alpha2)
        return logits, attn


class TwoLayerGCN(nn.Module):
    """2-Layer GCN with symmetric normalized adjacency."""

    def __init__(self, in_dim: int, hidden_dim: int = 32):
        super().__init__()
        self.in_dim = in_dim
        self.fc1 = nn.Linear(in_dim, hidden_dim)
        self.fc2 = nn.Linear(hidden_dim, hidden_dim)
        self.readout = nn.Linear(hidden_dim + in_dim, 1)

    def forward(self, x: torch.Tensor, norm_adj: torch.Tensor) -> torch.Tensor:
        h = F.relu(norm_adj @ self.fc1(x))
        h = F.relu(norm_adj @ self.fc2(h))
        return self.readout(torch.cat([h, x], dim=-1)).squeeze(-1)


class GNNRootCauseEngine:
    """
    Hybrid Stage 1 Edge-Featured GATv2 + GCN + Statistical Root Cause Isolation Engine.
    Supports:
      - Comparative multi-method ranking (GATv2, GCN, Robust Z-Score, Personalized PageRank)
      - Human-in-the-Loop retraining with Leave-One-Out Cross-Validation (LOOCV) & early stopping
      - Versioned checkpoint persistence and 1-click rollback
    """

    def __init__(self, artifacts_dir: str | None = None):
        settings = get_settings()
        self.artifacts_dir = Path(artifacts_dir or settings.model_artifacts_dir)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.checkpoint_path = self.artifacts_dir / "gat_gcn_checkpoint.pt"
        self.active_checkpoint_name: str = "cold_start"
        torch.manual_seed(42)

        self.gat_models: dict[int, TwoLayerGAT] = {}
        self.gcn_models: dict[int, TwoLayerGCN] = {}
        self.is_trained = False
        self._load_checkpoint_if_exists()

    def _get_or_init_models(self, in_dim: int, hidden_dim: int = 32, heads: int = 4) -> tuple[TwoLayerGAT, TwoLayerGCN]:
        if in_dim not in self.gat_models:
            torch.manual_seed(42 + in_dim)
            self.gat_models[in_dim] = TwoLayerGAT(in_dim=in_dim, hidden_dim=hidden_dim, heads=heads)
            self.gcn_models[in_dim] = TwoLayerGCN(in_dim=in_dim, hidden_dim=hidden_dim)
        return self.gat_models[in_dim], self.gcn_models[in_dim]

    def _load_checkpoint_from_path(self, path: Path) -> bool:
        if not path.exists():
            return False
        try:
            ckpt = torch.load(path, map_location="cpu", weights_only=False)
            in_dim = int(ckpt["in_dim"])
            hidden_dim = int(ckpt.get("hidden_dim", 32))
            heads = int(ckpt.get("heads", 4))
            gat = TwoLayerGAT(in_dim=in_dim, hidden_dim=hidden_dim, heads=heads)
            gcn = TwoLayerGCN(in_dim=in_dim, hidden_dim=hidden_dim)
            gat.load_state_dict(ckpt["gat_state_dict"])
            gcn.load_state_dict(ckpt["gcn_state_dict"])
            self.gat_models[in_dim] = gat
            self.gcn_models[in_dim] = gcn
            self.is_trained = True
            self.active_checkpoint_name = ckpt.get("version_name") or path.name
            return True
        except Exception:
            self.is_trained = False
            self.active_checkpoint_name = "cold_start"
            return False

    def _load_checkpoint_if_exists(self) -> None:
        self._load_checkpoint_from_path(self.checkpoint_path)

    def list_checkpoints(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for p in sorted(self.artifacts_dir.glob("gat_gcn_v*.pt"), reverse=True):
            try:
                ckpt = torch.load(p, map_location="cpu", weights_only=False)
                rows.append(
                    {
                        "filename": p.name,
                        "version_name": ckpt.get("version_name", p.stem),
                        "created_at": ckpt.get("created_at", ""),
                        "feature_mode": ckpt.get("feature_mode", "T+LT"),
                        "architecture": ckpt.get("architecture", "GATv2+GCN"),
                        "samples_used": int(ckpt.get("samples_used", 0)),
                        "cv_top1": float(ckpt.get("cv_top1_accuracy", 0.0)),
                        "is_active": p.name == self.active_checkpoint_name or ckpt.get("version_name") == self.active_checkpoint_name,
                    }
                )
            except Exception:
                continue
        return rows[:15]

    def activate_checkpoint(self, filename: str) -> bool:
        safe_name = Path(filename).name
        target = self.artifacts_dir / safe_name
        if not target.exists() or not safe_name.startswith("gat_gcn_v"):
            return False
        if not self._load_checkpoint_from_path(target):
            return False
        shutil.copyfile(target, self.checkpoint_path)
        self.active_checkpoint_name = safe_name
        return True

    def _build_graph_tensors(
        self, services: list[str], edges: list[dict[str, Any]]
    ) -> tuple[torch.Tensor, torch.Tensor, torch.Tensor, nx.DiGraph]:
        idx = {s: i for i, s in enumerate(services)}
        n = len(services)
        adj = np.eye(n, dtype=np.float32)
        edge_feats = np.zeros((n, n, EDGE_FEAT_DIM), dtype=np.float32)
        g = nx.DiGraph()
        for s in services:
            g.add_node(s)

        for e in edges:
            src = e.get("source_service") or e.get("source")
            dst = e.get("target_service") or e.get("target")
            if src in idx and dst in idx:
                i, j = idx[src], idx[dst]
                call_rate = float(e.get("call_rate", 10.0) or 10.0)
                latency_ms = float(e.get("avg_latency_ms", 12.0) or 12.0)
                err_rate = float(e.get("error_rate", 0.0) or 0.0)
                feat_vec = np.array(
                    [
                        np.tanh(np.log1p(max(call_rate, 0.0)) / 6.0),
                        np.tanh(np.log1p(max(latency_ms, 0.0)) / 7.0),
                        np.clip(err_rate / 100.0, 0.0, 1.0),
                    ],
                    dtype=np.float32,
                )
                adj[i, j] = 1.0
                adj[j, i] = 1.0
                edge_feats[i, j] = feat_vec
                edge_feats[j, i] = feat_vec
                g.add_edge(src, dst, weight=max(call_rate, 1.0))

        deg = adj.sum(axis=1)
        deg_inv_sqrt = np.power(np.maximum(deg, 1e-6), -0.5)
        norm_adj = (deg_inv_sqrt[:, None] * adj) * deg_inv_sqrt[None, :]
        return (
            torch.from_numpy(adj),
            torch.from_numpy(norm_adj),
            torch.from_numpy(edge_feats),
            g,
        )

    def _compute_unsupervised_prior(
        self,
        services: list[str],
        anomalies: dict[str, ServiceAnomalySummary],
        logs_by_service: dict[str, list[dict[str, Any]]],
        graph: nx.DiGraph,
    ) -> np.ndarray:
        n = len(services)
        local_raw = np.zeros(n, dtype=np.float64)
        idx = {s: i for i, s in enumerate(services)}

        for i, svc in enumerate(services):
            anom = anomalies[svc]
            entries = logs_by_service.get(svc, [])
            err_logs = sum(
                1
                for e in entries
                if str(e.get("level", "")).upper() in {"ERROR", "FATAL", "CRITICAL", "ERR"}
                or any(
                    k in str(e.get("raw_message") or e.get("message") or "").lower()
                    for k in ("exhausted", "oom", "killed", "deadlock", "crash", "sigkill", "refused", "timeout")
                )
            )
            cause_signals = (
                max(anom.metric_z_scores.get("db_pool_used", 0.0), 0.0) * 1.35
                + max(anom.metric_z_scores.get("anon_memory_mb", 0.0), 0.0) * 1.15
                + max(anom.metric_z_scores.get("cpu_cores", 0.0), 0.0) * 0.85
                + max(anom.metric_z_scores.get("error_rate_5xx", 0.0), 0.0) * 0.90
                + max(anom.metric_z_scores.get("p95_latency_ms", 0.0), 0.0) * 0.65
                + (anom.metric_missing_ratio * 28.0 if anom.metric_missing_ratio >= 0.45 else 0.0)
                + (min(max(anom.anon_memory_slope_mb_per_min, 0.0) * 0.28, 16.0) if anom.anon_memory_slope_mb_per_min >= 10.0 else 0.0)
                + min(max(anom.cusum_score - 5.0, 0.0) * 0.15, 5.0)
                + np.log1p(err_logs) * 2.2
            )
            local_raw[i] = max(cause_signals, 0.05)

        adjusted = local_raw.copy()
        for u, v in graph.edges():
            iu, iv = idx[u], idx[v]
            if local_raw[iu] > 3.0 and local_raw[iv] > 3.0:
                transfer = 0.35 * min(local_raw[iu], local_raw[iv])
                adjusted[iv] += transfer
                adjusted[iu] = max(adjusted[iu] - 0.25 * transfer, 0.1)
            elif anomalies[u].metric_missing_ratio >= 0.45 and anomalies[v].composite_z < 3.0:
                adjusted[iu] += 6.0

        return adjusted

    def _compute_personalized_pagerank(
        self,
        services: list[str],
        anomalies: dict[str, ServiceAnomalySummary],
        graph: nx.DiGraph,
    ) -> dict[str, float]:
        if not services:
            return {}
        personalization = {}
        total = 0.0
        for s in services:
            w = max(anomalies[s].composite_z, 0.05) + (15.0 if anomalies[s].metric_missing_ratio >= 0.45 else 0.0)
            personalization[s] = w
            total += w
        personalization = {k: v / max(total, 1e-6) for k, v in personalization.items()}

        if graph.number_of_edges() == 0:
            return personalization
        try:
            pr = nx.pagerank(graph, alpha=0.72, personalization=personalization, max_iter=100)
            return {k: float(v) for k, v in pr.items()}
        except Exception:
            return personalization

    def rank_services(
        self,
        services: list[str],
        edges: list[dict[str, Any]],
        anomalies: dict[str, ServiceAnomalySummary],
        logs_by_service: dict[str, list[dict[str, Any]]],
        feature_mode: str = "T+LT",
        top_k: int = 3,
        gat_heads: int = 4,
        gat_hidden_dim: int = 32,
    ) -> dict[str, Any]:
        if not services:
            return {
                "feature_mode": feature_mode,
                "architecture": "Edge-Featured GATv2 + GCN",
                "methods": {},
                "top_suspects": [],
                "attention_edges": [],
                "node_features_dim": 0,
                "trained_checkpoint_used": self.is_trained,
            }

        tel_mat = np.asarray([anomalies[s].feature_vector for s in services], dtype=np.float32)
        log_mat, log_meta = build_log_feature_matrix(services, logs_by_service, feature_mode=feature_mode)
        x_np = np.hstack([tel_mat, log_mat]) if log_mat.shape[1] > 0 else tel_mat
        in_dim = int(x_np.shape[1])

        adj_t, norm_adj_t, edge_feats_t, graph = self._build_graph_tensors(services, edges)
        x_t = torch.from_numpy(x_np)

        gat, gcn = self._get_or_init_models(in_dim=in_dim, hidden_dim=gat_hidden_dim, heads=gat_heads)
        gat.eval()
        gcn.eval()
        with torch.no_grad():
            gat_logits, attn_matrix = gat(x_t, adj_t, edge_feats_t)
            gcn_logits = gcn(x_t, norm_adj_t)

        prior = self._compute_unsupervised_prior(services, anomalies, logs_by_service, graph)
        prior_norm = prior / max(float(np.max(prior)), 1e-6)

        gat_np = gat_logits.numpy().astype(np.float64)
        gcn_np = gcn_logits.numpy().astype(np.float64)

        neural_w = 0.68 if self.is_trained else 0.25
        prior_w = 1.0 - neural_w

        gat_z = (gat_np - gat_np.mean()) / (gat_np.std() + 1e-6)
        gcn_z = (gcn_np - gcn_np.mean()) / (gcn_np.std() + 1e-6)

        attn_np = attn_matrix.numpy().astype(np.float64)
        gat_combined = neural_w * gat_z + prior_w * (prior_norm * 4.2)
        gcn_combined = neural_w * gcn_z + prior_w * (prior_norm * 3.7 + 0.12 * (norm_adj_t.numpy() @ prior_norm))

        def to_probs(scores: np.ndarray) -> np.ndarray:
            shifted = scores - np.max(scores)
            ex = np.exp(shifted)
            return ex / np.sum(ex)

        gat_probs = to_probs(gat_combined)
        gcn_probs = to_probs(gcn_combined)

        z_raw = np.asarray(
            [
                max(anomalies[s].composite_z, 0.05) + (15.0 if anomalies[s].metric_missing_ratio >= 0.45 else 0.0)
                for s in services
            ],
            dtype=np.float64,
        )
        z_probs = z_raw / max(float(np.sum(z_raw)), 1e-6)

        ppr_map = self._compute_personalized_pagerank(services, anomalies, graph)
        ppr_probs = np.asarray([ppr_map.get(s, 0.0) for s in services], dtype=np.float64)

        def make_ranking(probs: np.ndarray) -> list[dict[str, Any]]:
            order = np.argsort(-probs)
            return [
                {
                    "rank": r + 1,
                    "service": services[i],
                    "score": round(float(probs[i]), 4),
                    "composite_z": anomalies[services[i]].composite_z,
                    "metric_missing_ratio": anomalies[services[i]].metric_missing_ratio,
                    "cusum_score": anomalies[services[i]].cusum_score,
                }
                for r, i in enumerate(order)
            ]

        gat_rank = make_ranking(gat_probs)
        gcn_rank = make_ranking(gcn_probs)
        z_rank = make_ranking(z_probs)
        ppr_rank = make_ranking(ppr_probs)

        idx_map = {s: i for i, s in enumerate(services)}
        attention_edges = []
        for e in edges:
            src = e.get("source_service") or e.get("source")
            dst = e.get("target_service") or e.get("target")
            if src in idx_map and dst in idx_map:
                i, j = idx_map[src], idx_map[dst]
                w = float(0.5 * (attn_np[i, j] + attn_np[j, i]))
                err_boost = min(float(e.get("error_rate", 0.0) or 0.0) / 100.0, 1.0) * 0.35
                propagation_score = float(min(1.0, w * 1.4 + 0.30 * (gat_probs[i] + gat_probs[j]) + err_boost))
                attention_edges.append(
                    {
                        "source": src,
                        "target": dst,
                        "attention_weight": round(w, 4),
                        "propagation_intensity": round(propagation_score, 4),
                        "call_rate": float(e.get("call_rate", 10.0) or 10.0),
                        "avg_latency_ms": float(e.get("avg_latency_ms", 12.0) or 12.0),
                        "error_rate": float(e.get("error_rate", 0.0) or 0.0),
                    }
                )

        top_suspects = []
        for item in gat_rank[: max(1, top_k)]:
            svc = item["service"]
            anom = anomalies[svc]
            top_suspects.append(
                {
                    "rank": item["rank"],
                    "service": svc,
                    "gat_probability": item["score"],
                    "gcn_probability": round(float(gcn_probs[idx_map[svc]]), 4),
                    "robust_z_score": anom.composite_z,
                    "pagerank_score": round(float(ppr_map.get(svc, 0.0)), 4),
                    "metric_missing_ratio": anom.metric_missing_ratio,
                    "anon_memory_slope": anom.anon_memory_slope_mb_per_min,
                    "cusum_score": anom.cusum_score,
                    "change_point_idx": anom.change_point_idx,
                    "trigger_reasons": anom.trigger_reasons,
                }
            )

        return {
            "feature_mode": feature_mode,
            "architecture": "Edge-Featured GATv2 + GCN",
            "log_encoder_meta": log_meta,
            "node_features_dim": in_dim,
            "trained_checkpoint_used": self.is_trained,
            "active_checkpoint": self.active_checkpoint_name,
            "methods": {
                "GAT": gat_rank,
                "GCN": gcn_rank,
                "Robust_Z_Score": z_rank,
                "Personalized_PageRank": ppr_rank,
            },
            "top_suspects": top_suspects,
            "attention_edges": attention_edges,
            "node_probabilities": {services[i]: round(float(gat_probs[i]), 4) for i in range(len(services))},
        }

    def _fit_models(
        self,
        items: list[dict[str, Any]],
        target_dim: int,
        epochs: int,
        lr: float,
        gat_heads: int,
        gat_hidden_dim: int,
        seed: int = 42,
    ) -> tuple[TwoLayerGAT, TwoLayerGCN, float]:
        torch.manual_seed(seed)
        gat = TwoLayerGAT(in_dim=target_dim, hidden_dim=gat_hidden_dim, heads=gat_heads)
        gcn = TwoLayerGCN(in_dim=target_dim, hidden_dim=gat_hidden_dim)
        opt = torch.optim.Adam(list(gat.parameters()) + list(gcn.parameters()), lr=lr, weight_decay=1e-4)

        gat.train()
        gcn.train()
        best_loss = float("inf")
        stagnant = 0
        final_loss = 0.0

        for _ in range(epochs):
            epoch_loss = 0.0
            for item in items:
                opt.zero_grad()
                noise = torch.randn_like(item["x"]) * 0.02
                gat_logits, _ = gat(item["x"] + noise, item["adj"], item["edge_feats"])
                gcn_logits = gcn(item["x"] + noise, item["norm_adj"])
                target = torch.tensor([item["label"]], dtype=torch.long)
                loss = F.cross_entropy(gat_logits.unsqueeze(0), target) + 0.7 * F.cross_entropy(gcn_logits.unsqueeze(0), target)
                loss.backward()
                opt.step()
                epoch_loss += float(loss.item())
            final_loss = epoch_loss / max(len(items), 1)
            if final_loss < best_loss - 1e-3:
                best_loss = final_loss
                stagnant = 0
            else:
                stagnant += 1
                if stagnant >= 8 and final_loss < 0.15:
                    break
        return gat, gcn, final_loss

    def train_on_confirmed_incidents(
        self,
        samples: list[dict[str, Any]],
        feature_mode: str = "T+LT",
        epochs: int = 45,
        lr: float = 0.015,
        gat_heads: int = 4,
        gat_hidden_dim: int = 32,
    ) -> dict[str, Any]:
        """
        Human-in-the-Loop supervised training of Edge-Featured GATv2 + GCN on SRE-confirmed incidents.
        Computes Leave-One-Out Cross-Validation (LOOCV) metrics when >= 2 samples exist and saves versioned checkpoints.
        """
        if not samples:
            return {
                "status": "skipped",
                "samples_used": 0,
                "epochs": 0,
                "final_loss": 0.0,
                "top1_accuracy": 0.0,
                "top3_accuracy": 0.0,
                "mrr": 0.0,
                "cv_top1_accuracy": 0.0,
                "cv_top3_accuracy": 0.0,
                "cv_mrr": 0.0,
                "checkpoint_name": "",
                "notes": "Eğitim için onaylanmış olay bulunamadı.",
            }

        prepared = []
        target_dim = None
        for smp in samples:
            services = smp["services"]
            gt = smp["ground_truth_service"]
            if gt not in services:
                continue
            tel_mat = np.asarray([smp["anomalies"][s].feature_vector for s in services], dtype=np.float32)
            log_mat, _ = build_log_feature_matrix(services, smp["logs_by_service"], feature_mode=feature_mode)
            x_np = np.hstack([tel_mat, log_mat]) if log_mat.shape[1] > 0 else tel_mat
            if target_dim is None:
                target_dim = x_np.shape[1]
            if x_np.shape[1] < target_dim:
                x_np = np.hstack([x_np, np.zeros((len(services), target_dim - x_np.shape[1]), dtype=np.float32)])
            else:
                x_np = x_np[:, :target_dim]

            adj_t, norm_adj_t, edge_feats_t, _ = self._build_graph_tensors(services, smp["edges"])
            prepared.append(
                {
                    "x": torch.from_numpy(x_np),
                    "adj": adj_t,
                    "norm_adj": norm_adj_t,
                    "edge_feats": edge_feats_t,
                    "label": services.index(gt),
                    "services": services,
                }
            )

        if not prepared or target_dim is None:
            return {
                "status": "skipped",
                "samples_used": 0,
                "epochs": 0,
                "final_loss": 0.0,
                "top1_accuracy": 0.0,
                "top3_accuracy": 0.0,
                "mrr": 0.0,
                "cv_top1_accuracy": 0.0,
                "cv_top3_accuracy": 0.0,
                "cv_mrr": 0.0,
                "checkpoint_name": "",
                "notes": "Geçerli düğüm etiketine sahip örnek bulunamadı.",
            }

        # Leave-One-Out Cross-Validation (LOOCV) when >= 2 samples exist
        n_eval = len(prepared)
        cv_top1 = 0
        cv_top3 = 0
        cv_mrr_sum = 0.0
        if n_eval >= 2:
            cv_epochs = min(epochs, 30)
            for hold_idx in range(n_eval):
                train_fold = [item for idx_i, item in enumerate(prepared) if idx_i != hold_idx]
                val_item = prepared[hold_idx]
                fold_gat, _, _ = self._fit_models(
                    train_fold, target_dim, cv_epochs, lr, gat_heads, gat_hidden_dim, seed=100 + hold_idx
                )
                fold_gat.eval()
                with torch.no_grad():
                    logits, _ = fold_gat(val_item["x"], val_item["adj"], val_item["edge_feats"])
                    ranked = torch.argsort(logits, descending=True).tolist()
                    rank_pos = ranked.index(val_item["label"]) + 1
                    if rank_pos == 1:
                        cv_top1 += 1
                    if rank_pos <= 3:
                        cv_top3 += 1
                    cv_mrr_sum += 1.0 / rank_pos

        # Full model fit on all confirmed incidents
        gat, gcn, final_loss = self._fit_models(prepared, target_dim, epochs, lr, gat_heads, gat_hidden_dim, seed=42)

        gat.eval()
        top1 = 0
        top3 = 0
        mrr_sum = 0.0
        with torch.no_grad():
            for item in prepared:
                logits, _ = gat(item["x"], item["adj"], item["edge_feats"])
                ranked = torch.argsort(logits, descending=True).tolist()
                rank_pos = ranked.index(item["label"]) + 1
                if rank_pos == 1:
                    top1 += 1
                if rank_pos <= 3:
                    top3 += 1
                mrr_sum += 1.0 / rank_pos

        self.gat_models[target_dim] = gat
        self.gcn_models[target_dim] = gcn
        self.is_trained = True

        now_iso = datetime.now(timezone.utc).isoformat()
        ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        version_filename = f"gat_gcn_v{ts_tag}.pt"
        version_path = self.artifacts_dir / version_filename
        self.active_checkpoint_name = version_filename

        cv_t1_val = round(cv_top1 / n_eval, 4) if n_eval >= 2 else round(top1 / n_eval, 4)
        cv_t3_val = round(cv_top3 / n_eval, 4) if n_eval >= 2 else round(top3 / n_eval, 4)
        cv_mrr_val = round(cv_mrr_sum / n_eval, 4) if n_eval >= 2 else round(mrr_sum / n_eval, 4)

        ckpt_payload = {
            "version_name": version_filename,
            "created_at": now_iso,
            "architecture": "Edge-Featured GATv2 + GCN",
            "in_dim": target_dim,
            "hidden_dim": gat_hidden_dim,
            "heads": gat_heads,
            "feature_mode": feature_mode,
            "samples_used": n_eval,
            "cv_top1_accuracy": cv_t1_val,
            "gat_state_dict": gat.state_dict(),
            "gcn_state_dict": gcn.state_dict(),
        }
        torch.save(ckpt_payload, version_path)
        torch.save(ckpt_payload, self.checkpoint_path)

        return {
            "status": "completed",
            "samples_used": n_eval,
            "epochs": epochs,
            "final_loss": round(final_loss, 4),
            "top1_accuracy": round(top1 / n_eval, 4),
            "top3_accuracy": round(top3 / n_eval, 4),
            "mrr": round(mrr_sum / n_eval, 4),
            "cv_top1_accuracy": cv_t1_val,
            "cv_top3_accuracy": cv_t3_val,
            "cv_mrr": cv_mrr_val,
            "checkpoint_name": version_filename,
            "notes": (
                f"Edge-Featured GATv2 ({gat_heads} başlık, ELU) + GCN {n_eval} olayla eğitildi "
                f"(LOOCV Top-1=%{cv_t1_val * 100:.1f}, Top-3=%{cv_t3_val * 100:.1f}) · Checkpoint: {version_filename}"
            ),
        }


_gnn_engine = GNNRootCauseEngine()


def get_gnn_engine() -> GNNRootCauseEngine:
    return _gnn_engine
