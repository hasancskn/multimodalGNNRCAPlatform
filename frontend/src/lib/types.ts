export interface UserInfo {
  id: number;
  email: string;
  full_name: string;
  role: "Admin" | "SRE" | "Viewer";
  is_active: boolean;
}

export interface IncidentSummary {
  id: number;
  code: string;
  title: string;
  severity: "critical" | "high" | "medium" | "low";
  status: "open" | "investigating" | "resolved";
  trigger_source: string;
  detected_at: string;
  top_suspect_service: string;
  confirmed_root_cause: string | null;
  feature_mode: string;
  fault_category: string;
  confidence: number;
  token_savings_pct: number;
  vlm_engine_used: string;
  mttr_seconds: number | null;
}

export interface SuspectItem {
  rank: number;
  service: string;
  gat_probability: number;
  gcn_probability: number;
  robust_z_score: number;
  pagerank_score: number;
  metric_missing_ratio: number;
  anon_memory_slope: number;
  cusum_score?: number;
  change_point_idx?: number | null;
  trigger_reasons: string[];
}

export interface TemplateDiffItem {
  service_name: string;
  cluster_id: number;
  template: string;
  baseline_count: number;
  fault_count: number;
  error_count: number;
  ratio: number;
  is_novel: boolean;
  surge_score: number;
  sample_raw: string;
}

export interface VlmReport {
  root_cause_service: string;
  confidence: number;
  fault_category: string;
  summary: string;
  visual_findings: string[];
  log_evidence: string[];
  propagation_chain: string[];
  remediation_steps: string[];
  estimated_token_savings_pct: number;
  inference_latency_ms: number;
  engine_used: string;
}

export interface MetricPoint {
  timestamp: string;
  p95_latency_ms: number | null;
  error_rate_5xx: number | null;
  cpu_cores: number | null;
  anon_memory_mb: number | null;
  db_pool_used: number | null;
  request_rate: number | null;
  metric_missing_ratio: number;
}

export interface TopologyNodeItem {
  name: string;
  health_status?: string;
  last_anomaly_score?: number;
  anomaly_score?: number;
  gat_probability?: number;
  metric_missing_ratio?: number;
  is_anomalous?: boolean;
  is_top_suspect?: boolean;
  tier?: string;
  namespace?: string;
  language?: string;
  host?: string;
}

export interface TopologyEdgeItem {
  id?: number;
  source: string;
  target: string;
  call_rate?: number;
  avg_latency_ms?: number;
  error_rate?: number;
  attention_weight?: number;
  propagation_intensity?: number;
  source_type?: string;
}

export interface IncidentDetail extends IncidentSummary {
  window_start: string;
  window_end: string;
  gnn_results: {
    feature_mode: string;
    architecture?: string;
    node_features_dim: number;
    trained_checkpoint_used: boolean;
    active_checkpoint?: string;
    methods: Record<string, Array<{ rank: number; service: string; score: number; composite_z: number; metric_missing_ratio: number; cusum_score?: number }>>;
    top_suspects: SuspectItem[];
    attention_edges: TopologyEdgeItem[];
    node_probabilities: Record<string, number>;
  };
  template_diff: TemplateDiffItem[];
  metrics_series: Record<string, MetricPoint[]>;
  topology_snapshot: {
    nodes: TopologyNodeItem[];
    edges: TopologyEdgeItem[];
  };
  visual_channel: string;
  visual_image_paths: string[];
  vlm_report: VlmReport;
  resolved_at: string | null;
}

export interface OverviewResponse {
  kpis: {
    active_incidents: number;
    total_incidents: number;
    monitored_services: number;
    degraded_services: number;
    avg_mttr_minutes: number;
    gnn_top1_accuracy_pct: number;
    vlm_token_savings_pct: number;
    drain_templates_count: number;
    active_feature_mode: string;
  };
  topology: {
    nodes: TopologyNodeItem[];
    edges: TopologyEdgeItem[];
  };
  recent_incidents: IncidentSummary[];
}

export interface ConnectorItem {
  id: number;
  name: string;
  connector_type: "prometheus" | "grafana" | "elk" | "loki" | "jaeger";
  base_url: string;
  auth_type: string;
  credentials_masked: Record<string, string>;
  query_config: Record<string, unknown>;
  is_enabled: boolean;
  poll_interval_seconds: number;
  last_tested_at: string | null;
  last_test_status: string | null;
  last_test_message: string | null;
  last_pulled_at: string | null;
}

export interface ModelConfigResponse {
  id: number;
  active_feature_mode: string;
  gnn_architecture: string;
  gat_heads: number;
  gat_hidden_dim: number;
  z_threshold: number;
  window_seconds: number;
  top_k: number;
  vlm_enabled: boolean;
  vlm_provider_type: string;
  vlm_base_url: string;
  vlm_model_name: string;
  vlm_api_key_set: boolean;
  vlm_qlora_adapter: string;
  last_trained_at: string | null;
  training_samples_count: number;
  trained_checkpoint_active: boolean;
  active_checkpoint_name?: string;
  metrics: {
    last_benchmark_at?: string;
    cases_evaluated?: number;
    benchmark?: Array<{
      method: string;
      feature_mode?: string;
      top1: number;
      top3: number;
      mrr: number;
      mttr_min: number;
      token_savings_pct: number;
      avg_latency_ms?: number;
      cases_evaluated?: number;
    }>;
  };
  updated_at: string;
}
