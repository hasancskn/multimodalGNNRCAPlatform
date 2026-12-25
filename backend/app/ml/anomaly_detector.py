from dataclasses import dataclass
from typing import Any

import numpy as np


METRIC_FIELDS = [
    "p95_latency_ms",
    "error_rate_5xx",
    "cpu_cores",
    "anon_memory_mb",
    "db_pool_used",
    "request_rate",
]

EPS = 1e-6


def compute_robust_z_score(
    value: float,
    baseline_values: list[float] | np.ndarray,
    clip_min: float = -100.0,
    clip_max: float = 100.0,
) -> float:
    """
    Thesis Robust Z-Score formula:
        z = (x - median) / (1.4826 * MAD + eps + 0.05 * |median|)
    Clipped to [-100, 100].
    """
    arr = np.asarray([v for v in baseline_values if v is not None and not np.isnan(v)], dtype=np.float64)
    if arr.size == 0:
        return 0.0
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    denom = 1.4826 * mad + EPS + 0.05 * abs(med)
    z = (float(value) - med) / denom
    return float(np.clip(z, clip_min, clip_max))


def compute_anon_memory_slope(timestamps_sec: list[float], anon_mb_values: list[float]) -> float:
    """Linear slope of cgroup v2 anon memory in MB/minute (excludes page cache)."""
    valid = [
        (t, v)
        for t, v in zip(timestamps_sec, anon_mb_values)
        if v is not None and not np.isnan(v)
    ]
    if len(valid) < 3:
        return 0.0
    xs = np.asarray([p[0] for p in valid], dtype=np.float64)
    ys = np.asarray([p[1] for p in valid], dtype=np.float64)
    xs_min = (xs - xs[0]) / 60.0
    if float(np.ptp(xs_min)) < 1e-4:
        return 0.0
    slope, _ = np.polyfit(xs_min, ys, 1)
    return float(slope)


@dataclass
class ServiceAnomalySummary:
    service_name: str
    composite_z: float
    max_z: float
    metric_z_scores: dict[str, float]
    metric_missing_ratio: float
    anon_memory_slope_mb_per_min: float
    is_anomalous: bool
    trigger_reasons: list[str]
    feature_vector: list[float]


def analyze_service_window(
    service_name: str,
    baseline_samples: list[dict[str, Any]],
    fault_samples: list[dict[str, Any]],
    z_threshold: float = 3.5,
    window_seconds: int = 15,
) -> ServiceAnomalySummary:
    """
    Stage 0 Online Anomaly Detection over 15s sliding windows.
    Evaluates:
      - Robust Z-Score (Median + MAD) across all key telemetry metrics
      - metric_missing_ratio (critical for crash / service-down detection)
      - cgroup v2 anon memory slope (critical for memory leak detection)
    """
    metric_z: dict[str, float] = {}
    trigger_reasons: list[str] = []

    # Calculate metric_missing_ratio over fault window
    total_expected_cells = max(len(fault_samples) * len(METRIC_FIELDS), 1)
    missing_cells = 0
    explicit_missing_ratios: list[float] = []

    for s in fault_samples:
        if s.get("metric_missing_ratio") is not None:
            explicit_missing_ratios.append(float(s["metric_missing_ratio"]))
        for f in METRIC_FIELDS:
            if s.get(f) is None:
                missing_cells += 1

    if len(fault_samples) == 0:
        missing_ratio = 1.0
    else:
        computed_ratio = float(missing_cells) / float(total_expected_cells)
        missing_ratio = max(computed_ratio, float(np.mean(explicit_missing_ratios)) if explicit_missing_ratios else 0.0)
    missing_ratio = float(np.clip(missing_ratio, 0.0, 1.0))

    # Compute Robust Z-score for each metric
    for field in METRIC_FIELDS:
        base_vals = [float(s[field]) for s in baseline_samples if s.get(field) is not None]
        fault_vals = [float(s[field]) for s in fault_samples if s.get(field) is not None]
        if not fault_vals or not base_vals:
            metric_z[field] = 0.0
            continue
        # Use 90th percentile of fault window (or mean for request_rate drop)
        if field == "request_rate":
            fault_stat = float(np.mean(fault_vals))
            z_val = compute_robust_z_score(fault_stat, base_vals)
            # Request rate drop is also suspicious when negative
            eff_z = abs(z_val) if z_val < -z_threshold else max(z_val, 0.0)
        else:
            fault_stat = float(np.percentile(fault_vals, 90))
            z_val = compute_robust_z_score(fault_stat, base_vals)
            eff_z = max(z_val, 0.0)

        metric_z[field] = round(float(z_val), 3)
        if eff_z >= z_threshold:
            trigger_reasons.append(f"{field} z={z_val:.2f}")

    # cgroup v2 anon memory slope across combined window
    combined = baseline_samples + fault_samples
    ts_sec = [float(i * window_seconds) for i in range(len(combined))]
    anon_vals = [s.get("anon_memory_mb") for s in combined]
    anon_slope = compute_anon_memory_slope(ts_sec, anon_vals)
    if anon_slope >= 18.0:
        trigger_reasons.append(f"anon_memory_slope=+{anon_slope:.1f} MB/min")

    if missing_ratio >= 0.45:
        trigger_reasons.append(f"metric_missing_ratio={missing_ratio:.2f}")

    # Weighted composite anomaly score
    pos_z = [
        max(metric_z.get("p95_latency_ms", 0.0), 0.0) * 1.15,
        max(metric_z.get("error_rate_5xx", 0.0), 0.0) * 1.30,
        max(metric_z.get("cpu_cores", 0.0), 0.0) * 0.90,
        max(metric_z.get("anon_memory_mb", 0.0), 0.0) * 1.10,
        max(metric_z.get("db_pool_used", 0.0), 0.0) * 1.35,
        abs(min(metric_z.get("request_rate", 0.0), 0.0)) * 0.85,
    ]
    max_z = float(max(pos_z)) if pos_z else 0.0
    mean_top2_z = float(np.mean(sorted(pos_z, reverse=True)[:2])) if pos_z else 0.0

    # Strong boost when metrics go missing (service crash / pod OOMKilled / unresponsive)
    crash_boost = missing_ratio * 22.0 if missing_ratio >= 0.45 else 0.0
    leak_boost = min(max(anon_slope, 0.0) * 0.18, 12.0) if anon_slope >= 12.0 else 0.0

    composite_z = float(np.clip(0.60 * max_z + 0.40 * mean_top2_z + crash_boost + leak_boost, 0.0, 100.0))
    is_anomalous = (max_z >= z_threshold) or (missing_ratio >= 0.45) or (anon_slope >= 20.0)

    # Compact numeric telemetry vector (10 dims) for GNN node features
    feature_vector = [
        float(np.tanh(metric_z.get("p95_latency_ms", 0.0) / 10.0)),
        float(np.tanh(metric_z.get("error_rate_5xx", 0.0) / 10.0)),
        float(np.tanh(metric_z.get("cpu_cores", 0.0) / 10.0)),
        float(np.tanh(metric_z.get("anon_memory_mb", 0.0) / 10.0)),
        float(np.tanh(metric_z.get("db_pool_used", 0.0) / 10.0)),
        float(np.tanh(metric_z.get("request_rate", 0.0) / 10.0)),
        float(missing_ratio),
        float(np.tanh(anon_slope / 40.0)),
        float(np.tanh(max_z / 12.0)),
        float(np.tanh(composite_z / 15.0)),
    ]

    return ServiceAnomalySummary(
        service_name=service_name,
        composite_z=round(composite_z, 3),
        max_z=round(max_z, 3),
        metric_z_scores=metric_z,
        metric_missing_ratio=round(missing_ratio, 3),
        anon_memory_slope_mb_per_min=round(anon_slope, 2),
        is_anomalous=is_anomalous,
        trigger_reasons=trigger_reasons,
        feature_vector=feature_vector,
    )
