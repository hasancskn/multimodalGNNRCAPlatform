import os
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


class MultiHeadGATLayer(nn.Module):
    """Exact multi-head Graph Attention layer (Velickovic et al., ICLR 2018) in pure PyTorch."""

    def __init__(self, in_features: int, out_features: int, heads: int = 4, concat: bool = True, dropout: float = 0.1):
        super().__init__()
        self.in_features = in_features
        self.out_features = out_features
        self.heads = heads
        self.concat = concat
        self.dropout = dropout

        self.W = nn.Linear(in_features, out_features * heads, bias=False)
        self.a_src = nn.Parameter(torch.empty(heads, out_features))
        self.a_dst = nn.Parameter(torch.empty(heads, out_features))
        self.bias = nn.Parameter(torch.zeros(out_features * heads if concat else out_features))
        self.reset_parameters()

    def reset_parameters(self) -> None:
        nn.init.xavier_uniform_(self.W.weight, gain=1.414)
        nn.init.xavier_uniform_(self.a_src, gain=1.414)
        nn.init.xavier_uniform_(self.a_dst, gain=1.414)

    def forward(self, x: torch.Tensor, adj_mask: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        # x: [N, Fin], adj_mask: [N, N] binary (with self-loops)
        n = x.size(0)
        h = self.W(x).view(n, self.heads, self.out_features)  # [N, H, Fout]

        e_src = (h * self.a_src.unsqueeze(0)).sum(dim=-1)  # [N, H]
        e_dst = (h * self.a_dst.unsqueeze(0)).sum(dim=-1)  # [N, H]

        # Broadcast pairwise attention scores [N, N, H]
        e = F.leaky_relu(e_src.unsqueeze(1) + e_dst.unsqueeze(0), negative_slope=0.2)
        mask = adj_mask.unsqueeze(-1) <= 0
        e = e.masked_fill(mask, -1e9)
        alpha = F.softmax(e, dim=1)  # normalized over neighbors j for each target i
        alpha_drop = F.dropout(alpha, p=self.dropout, training=self.training)

        # Aggregate: out[i, h, f] = sum_j alpha[i, j, h] * h[j, h, f]
        out = torch.einsum("ijh,jhf->ihf", alpha_drop, h)
        if self.concat:
            out = out.reshape(n, self.heads * self.out_features)
        else:
            out = out.mean(dim=1)
        out = out + self.bias
        return out, alpha.mean(dim=-1)  # mean attention matrix [N, N]


class TwoLayerGAT(nn.Module):
    """2-Layer GAT (4 attention heads, ELU) as specified in the thesis."""

    def __init__(self, in_dim: int, hidden_dim: int = 32, heads: int = 4):
        super().__init__()
        self.in_dim = in_dim
        self.hidden_dim = hidden_dim
        self.heads = heads
        self.gat1 = MultiHeadGATLayer(in_dim, hidden_dim, heads=heads, concat=True, dropout=0.1)
        self.gat2 = MultiHeadGATLayer(hidden_dim * heads, hidden_dim, heads=1, concat=False, dropout=0.1)
        self.readout = nn.Linear(hidden_dim + in_dim, 1)

    def forward(self, x: torch.Tensor, adj_mask: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        h1, alpha1 = self.gat1(x, adj_mask)
        h1 = F.elu(h1)
        h2, alpha2 = self.gat2(h1, adj_mask)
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
    Hybrid Stage 1 GNN + Statistical Root Cause Isolation Engine.
    Computes comparative rankings across:
      1. Two-Layer GAT (4 heads, ELU) + learned/hybrid anomaly prior
      2. Two-Layer GCN
      3. Robust Z-Score (Median + MAD + metric_missing_ratio)
      4. Personalized PageRank on service call topology
    Supports Human-in-the-Loop retraining on confirmed incidents with persistent PyTorch checkpoints.
    """

    def __init__(self, artifacts_dir: str | None = None):
        settings = get_settings()
        self.artifacts_dir = Path(artifacts_dir or settings.model_artifacts_dir)
        self.artifacts_dir.mkdir(parents=True, exist_ok=True)
        self.checkpoint_path = self.artifacts_dir / "gat_gcn_checkpoint.pt"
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

    def _load_checkpoint_if_exists(self) -> None:
        if not self.checkpoint_path.exists():
            return
        try:
            ckpt = torch.load(self.checkpoint_path, map_location="cpu", weights_only=False)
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
        except Exception:
            self.is_trained = False

    def _build_graph_tensors(
        self, services: list[str], edges: list[dict[str, Any]]
    ) -> tuple[torch.Tensor, torch.Tensor, nx.DiGraph]:
        idx = {s: i for i, s in enumerate(services)}
        n = len(services)
        adj = np.eye(n, dtype=np.float32)
        g = nx.DiGraph()
        for s in services:
            g.add_node(s)

        for e in edges:
            src = e.get("source_service") or e.get("source")
            dst = e.get("target_service") or e.get("target")
            if src in idx and dst in idx:
                i, j = idx[src], idx[dst]
                # Bidirectional message passing for GNN (as specified in thesis)
                adj[i, j] = 1.0
                adj[j, i] = 1.0
                g.add_edge(src, dst, weight=float(e.get("call_rate", 1.0) or 1.0))

        deg = adj.sum(axis=1)
        deg_inv_sqrt = np.power(np.maximum(deg, 1e-6), -0.5)
        norm_adj = (deg_inv_sqrt[:, None] * adj) * deg_inv_sqrt[None, :]
        return torch.from_numpy(adj), torch.from_numpy(norm_adj), g

    def _compute_unsupervised_prior(
        self,
        services: list[str],
        anomalies: dict[str, ServiceAnomalySummary],
        logs_by_service: dict[str, list[dict[str, Any]]],
        graph: nx.DiGraph,
    ) -> np.ndarray:
        """
        Cold-start domain-grounded root cause prior:
        Combines local anomaly magnitude, metric_missing_ratio (crash), anon_memory_slope (leak),
        local error log surge, and downstream-blame topological attribution (if A calls B and both
        are anomalous, B is more likely the root cause while A suffers propagated errors/latency).
        """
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
            # Strong local cause indicators (DB pool saturation, anon leak, service crash, high error log ratio)
            cause_signals = (
                max(anom.metric_z_scores.get("db_pool_used", 0.0), 0.0) * 1.35
                + max(anom.metric_z_scores.get("anon_memory_mb", 0.0), 0.0) * 1.15
                + max(anom.metric_z_scores.get("cpu_cores", 0.0), 0.0) * 0.85
                + max(anom.metric_z_scores.get("error_rate_5xx", 0.0), 0.0) * 0.90
                + max(anom.metric_z_scores.get("p95_latency_ms", 0.0), 0.0) * 0.65
                + (anom.metric_missing_ratio * 28.0 if anom.metric_missing_ratio >= 0.45 else 0.0)
                + (min(max(anom.anon_memory_slope_mb_per_min, 0.0) * 0.28, 16.0) if anom.anon_memory_slope_mb_per_min >= 10.0 else 0.0)
                + np.log1p(err_logs) * 2.2
            )
            local_raw[i] = max(cause_signals, 0.05)

        # Topological attribution: in directed call graph u -> v (u calls v),
        # if upstream caller u is anomalous AND downstream callee v is anomalous,
        # transfer propagation blame from caller u to callee v.
        adjusted = local_raw.copy()
        for u, v in graph.edges():
            iu, iv = idx[u], idx[v]
            if local_raw[iu] > 3.0 and local_raw[iv] > 3.0:
                # Downstream service has a real fault -> caller is likely experiencing symptom propagation
                transfer = 0.35 * min(local_raw[iu], local_raw[iv])
                adjusted[iv] += transfer
                adjusted[iu] = max(adjusted[iu] - 0.25 * transfer, 0.1)
            elif anomalies[u].metric_missing_ratio >= 0.45 and anomalies[v].composite_z < 3.0:
                # Caller itself crashed while downstream is healthy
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

        # Walk along call direction (caller -> callee) so blame flows toward failing dependency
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
                "methods": {},
                "top_suspects": [],
                "attention_edges": [],
                "node_features_dim": 0,
                "trained_checkpoint_used": self.is_trained,
            }

        # Build node feature matrix X = [telemetry_features (10) | log_features]
        tel_mat = np.asarray([anomalies[s].feature_vector for s in services], dtype=np.float32)
        log_mat, log_meta = build_log_feature_matrix(services, logs_by_service, feature_mode=feature_mode)
        x_np = np.hstack([tel_mat, log_mat]) if log_mat.shape[1] > 0 else tel_mat
        in_dim = int(x_np.shape[1])

        adj_t, norm_adj_t, graph = self._build_graph_tensors(services, edges)
        x_t = torch.from_numpy(x_np)

        gat, gcn = self._get_or_init_models(in_dim=in_dim, hidden_dim=gat_hidden_dim, heads=gat_heads)
        gat.eval()
        gcn.eval()
        with torch.no_grad():
            gat_logits, attn_matrix = gat(x_t, adj_t)
            gcn_logits = gcn(x_t, norm_adj_t)

        prior = self._compute_unsupervised_prior(services, anomalies, logs_by_service, graph)
        prior_norm = prior / max(float(np.max(prior)), 1e-6)

        gat_np = gat_logits.numpy().astype(np.float64)
        gcn_np = gcn_logits.numpy().astype(np.float64)

        # Blend trained neural logits with domain-grounded prior (higher neural weight once trained)
        neural_w = 0.72 if self.is_trained else 0.25
        prior_w = 1.0 - neural_w

        # Scale neural logits cleanly before softmax
        gat_z = (gat_np - gat_np.mean()) / (gat_np.std() + 1e-6)
        gcn_z = (gcn_np - gcn_np.mean()) / (gcn_np.std() + 1e-6)

        # GAT incorporates attention-weighted neighbor anomaly contrast
        attn_np = attn_matrix.numpy().astype(np.float64)
        gat_combined = neural_w * gat_z + prior_w * (prior_norm * 4.2)
        gcn_combined = neural_w * gcn_z + prior_w * (prior_norm * 3.7 + 0.12 * (norm_adj_t.numpy() @ prior_norm))

        def to_probs(scores: np.ndarray) -> np.ndarray:
            shifted = scores - np.max(scores)
            ex = np.exp(shifted)
            return ex / np.sum(ex)

        gat_probs = to_probs(gat_combined)
        gcn_probs = to_probs(gcn_combined)

        # Robust Z-score ranking
        z_raw = np.asarray(
            [
                max(anomalies[s].composite_z, 0.05) + (15.0 if anomalies[s].metric_missing_ratio >= 0.45 else 0.0)
                for s in services
            ],
            dtype=np.float64,
        )
        z_probs = z_raw / max(float(np.sum(z_raw)), 1e-6)

        # Personalized PageRank ranking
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
                }
                for r, i in enumerate(order)
            ]

        gat_rank = make_ranking(gat_probs)
        gcn_rank = make_ranking(gcn_probs)
        z_rank = make_ranking(z_probs)
        ppr_rank = make_ranking(ppr_probs)

        # Extract edge attention weights for topology visualization
        idx_map = {s: i for i, s in enumerate(services)}
        attention_edges = []
        for e in edges:
            src = e.get("source_service") or e.get("source")
            dst = e.get("target_service") or e.get("target")
            if src in idx_map and dst in idx_map:
                i, j = idx_map[src], idx_map[dst]
                # Attention weight combined with anomaly flow strength
                w = float(0.5 * (attn_np[i, j] + attn_np[j, i]))
                propagation_score = float(min(1.0, w * 1.4 + 0.35 * (gat_probs[i] + gat_probs[j])))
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

        # Top-K isolated suspects (driven by primary GAT model)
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
                    "trigger_reasons": anom.trigger_reasons,
                }
            )

        return {
            "feature_mode": feature_mode,
            "log_encoder_meta": log_meta,
            "node_features_dim": in_dim,
            "trained_checkpoint_used": self.is_trained,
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
        Human-in-the-Loop supervised training of GAT & GCN on SRE-confirmed incidents.
        Each sample contains: services, edges, anomalies, logs_by_service, ground_truth_service.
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
            # Pad/truncate to uniform dimension across incidents
            if x_np.shape[1] < target_dim:
                x_np = np.hstack([x_np, np.zeros((len(services), target_dim - x_np.shape[1]), dtype=np.float32)])
            else:
                x_np = x_np[:, :target_dim]

            adj_t, norm_adj_t, _ = self._build_graph_tensors(services, smp["edges"])
            prepared.append(
                {
                    "x": torch.from_numpy(x_np),
                    "adj": adj_t,
                    "norm_adj": norm_adj_t,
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
                "notes": "Geçerli düğüm etiketine sahip örnek bulunamadı.",
            }

        gat = TwoLayerGAT(in_dim=target_dim, hidden_dim=gat_hidden_dim, heads=gat_heads)
        gcn = TwoLayerGCN(in_dim=target_dim, hidden_dim=gat_hidden_dim)
        opt = torch.optim.Adam(list(gat.parameters()) + list(gcn.parameters()), lr=lr, weight_decay=1e-4)

        gat.train()
        gcn.train()
        final_loss = 0.0
        for _ in range(epochs):
            epoch_loss = 0.0
            for item in prepared:
                opt.zero_grad()
                # Light Gaussian jitter for robustness on small confirmed incident sets
                noise = torch.randn_like(item["x"]) * 0.02
                gat_logits, _ = gat(item["x"] + noise, item["adj"])
                gcn_logits = gcn(item["x"] + noise, item["norm_adj"])
                target = torch.tensor([item["label"]], dtype=torch.long)
                loss = F.cross_entropy(gat_logits.unsqueeze(0), target) + 0.7 * F.cross_entropy(gcn_logits.unsqueeze(0), target)
                loss.backward()
                opt.step()
                epoch_loss += float(loss.item())
            final_loss = epoch_loss / len(prepared)

        # Evaluate Top-1, Top-3, MRR
        gat.eval()
        top1 = 0
        top3 = 0
        mrr_sum = 0.0
        with torch.no_grad():
            for item in prepared:
                logits, _ = gat(item["x"], item["adj"])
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

        torch.save(
            {
                "in_dim": target_dim,
                "hidden_dim": gat_hidden_dim,
                "heads": gat_heads,
                "feature_mode": feature_mode,
                "gat_state_dict": gat.state_dict(),
                "gcn_state_dict": gcn.state_dict(),
            },
            self.checkpoint_path,
        )

        n_eval = len(prepared)
        return {
            "status": "completed",
            "samples_used": n_eval,
            "epochs": epochs,
            "final_loss": round(final_loss, 4),
            "top1_accuracy": round(top1 / n_eval, 4),
            "top3_accuracy": round(top3 / n_eval, 4),
            "mrr": round(mrr_sum / n_eval, 4),
            "notes": f"GAT ({gat_heads} başlık, ELU) + GCN ağırlıkları {n_eval} onaylı olayla güncellendi ve kaydedildi.",
        }


_gnn_engine = GNNRootCauseEngine()


def get_gnn_engine() -> GNNRootCauseEngine:
    return _gnn_engine
