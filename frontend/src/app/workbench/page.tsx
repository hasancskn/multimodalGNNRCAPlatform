"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, ClipboardPaste, Columns, FileSpreadsheet, FileUp, Play, Trash2, Upload } from "lucide-react";
import { apiFetch } from "@/lib/api";
import { TopologyGraph } from "@/components/TopologyGraph";
import { VlmReportPanel } from "@/components/VlmReportPanel";
import { TopologyEdgeItem, TopologyNodeItem, VlmReport } from "@/lib/types";

interface ScenarioMeta {
  id: string;
  name: string;
  description: string;
  expected_root_cause: string;
  fault_type: string;
}

interface DrainPreviewResp {
  total_lines: number;
  unique_templates: number;
  compression_ratio: number;
  templates: Array<{
    service_name: string;
    cluster_id: number;
    template: string;
    count: number;
    error_count: number;
  }>;
}

interface WorkbenchResult {
  incident_id: number | null;
  code: string;
  top_suspect_service: string;
  feature_mode: string;
  visual_channel: string;
  visual_image_paths: string[];
  vlm_report: VlmReport;
  topology_snapshot: { nodes: TopologyNodeItem[]; edges: TopologyEdgeItem[] };
  gnn_results: {
    top_suspects: Array<{
      rank: number;
      service: string;
      gat_probability: number;
      gcn_probability: number;
      robust_z_score: number;
      pagerank_score: number;
      metric_missing_ratio: number;
    }>;
  };
}

interface AbCompareSide {
  mode: string;
  top_suspect: string;
  confidence: number;
  fault_category: string;
  node_features_dim: number;
  token_savings_pct: number;
  pipeline_latency_ms: number;
  top_suspects: Array<{
    rank: number;
    service: string;
    gat_probability: number;
    gcn_probability: number;
    robust_z_score: number;
  }>;
}

interface AbCompareResult {
  mode_a: AbCompareSide;
  mode_b: AbCompareSide;
  top1_agreement: boolean;
}

export default function WorkbenchPage() {
  const [scenarios, setScenarios] = useState<ScenarioMeta[]>([]);
  const [selectedScenario, setSelectedScenario] = useState<string>("");
  const [title, setTitle] = useState("Manuel KNA Analiz Çalışması");
  const [featureMode, setFeatureMode] = useState("T+LT");
  const [rawLogs, setRawLogs] = useState("");
  const [topologyText, setTopologyText] = useState("");
  const [metricsJson, setMetricsJson] = useState<Record<string, Array<Record<string, unknown>>> | null>(null);
  const [metricsFilename, setMetricsFilename] = useState<string | null>(null);
  const [imageUrls, setImageUrls] = useState<string[]>([]);
  const [saveAsIncident, setSaveAsIncident] = useState(true);

  const [drainPreview, setDrainPreview] = useState<DrainPreviewResp | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [comparingAb, setComparingAb] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [uploadingImg, setUploadingImg] = useState(false);
  const [result, setResult] = useState<WorkbenchResult | null>(null);
  const [abResult, setAbResult] = useState<AbCompareResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<ScenarioMeta[]>("/workbench/scenarios")
      .then(setScenarios)
      .catch(() => {});
  }, []);

  const loadScenario = async (scenarioId: string) => {
    setError(null);
    try {
      const data = await apiFetch<{
        scenario_id: string;
        title: string;
        raw_logs: string;
        topology_json: string;
      }>(`/workbench/scenarios/${scenarioId}`);
      setSelectedScenario(data.scenario_id);
      setTitle(data.title);
      setRawLogs(data.raw_logs);
      setTopologyText(data.topology_json);
      setResult(null);
      // Trigger automatic Drain3 preview
      const prev = await apiFetch<DrainPreviewResp>("/workbench/preview-drain", {
        method: "POST",
        body: JSON.stringify({ raw_logs: data.raw_logs }),
      });
      setDrainPreview(prev);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Örnek vaka yüklenemedi.");
    }
  };

  const handleLogFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    setRawLogs(text);
    setSelectedScenario("");
  };

  const handleMetricsFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    try {
      const text = await file.text();
      if (file.name.toLowerCase().endsWith(".json")) {
        const parsed = JSON.parse(text);
        if (typeof parsed !== "object" || Array.isArray(parsed)) {
          throw new Error("JSON metrik dosyası { 'servis-adi': [ { timestamp, p95_latency_ms, ... } ] } biçiminde olmalıdır.");
        }
        setMetricsJson(parsed);
      } else {
        // Parse CSV: service_name,timestamp,p95_latency_ms,error_rate_5xx,cpu_cores,anon_memory_mb,db_pool_used
        const lines = text.split(/\r?\n/).filter((l) => l.trim().length > 0);
        if (lines.length < 2) throw new Error("CSV dosyası en az başlık ve 1 veri satırı içermelidir.");
        const headers = lines[0].split(",").map((h) => h.trim());
        const grouped: Record<string, Array<Record<string, unknown>>> = {};
        for (let i = 1; i < lines.length; i++) {
          const cols = lines[i].split(",").map((c) => c.trim());
          const row: Record<string, unknown> = {};
          let svc = "uploaded-service";
          headers.forEach((h, idx) => {
            const rawVal = cols[idx] ?? "";
            if (h === "service_name" || h === "service") {
              svc = rawVal || svc;
            } else if (h === "timestamp") {
              row[h] = rawVal;
            } else {
              const num = Number(rawVal);
              row[h] = rawVal === "" || Number.isNaN(num) ? null : num;
            }
          });
          if (!grouped[svc]) grouped[svc] = [];
          grouped[svc].push(row);
        }
        setMetricsJson(grouped);
      }
      setMetricsFilename(file.name);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Metrik dosyası okunamadı.");
    }
    e.target.value = "";
  };

  const uploadImageFile = async (file: File) => {
    setUploadingImg(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const res = await apiFetch<{ url: string }>("/workbench/upload-image", {
        method: "POST",
        body: form,
      });
      setImageUrls((prev) => [...prev, res.url]);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Görsel yüklenemedi.");
    } finally {
      setUploadingImg(false);
    }
  };

  const handleImageInput = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files || []);
    for (const f of files) {
      await uploadImageFile(f);
    }
    e.target.value = "";
  };

  const handlePaste = async (e: React.ClipboardEvent) => {
    const items = Array.from(e.clipboardData?.items || []);
    for (const item of items) {
      if (item.type.startsWith("image/")) {
        e.preventDefault();
        const file = item.getAsFile();
        if (file) {
          await uploadImageFile(file);
        }
      }
    }
  };

  const handleDrainPreview = async () => {
    if (!rawLogs.trim()) return;
    setPreviewLoading(true);
    setError(null);
    try {
      const res = await apiFetch<DrainPreviewResp>("/workbench/preview-drain", {
        method: "POST",
        body: JSON.stringify({ raw_logs: rawLogs }),
      });
      setDrainPreview(res);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Drain3 önizleme hatası.");
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleRunAnalysis = async () => {
    setAnalyzing(true);
    setError(null);
    try {
      const res = await apiFetch<WorkbenchResult>("/workbench/analyze", {
        method: "POST",
        body: JSON.stringify({
          title,
          scenario_id: selectedScenario || null,
          raw_logs: rawLogs,
          feature_mode: featureMode,
          topology_text: topologyText || null,
          metrics_json: metricsJson,
          image_urls: imageUrls,
          save_as_incident: saveAsIncident,
        }),
      });
      setResult(res);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Analiz çalıştırılamadı.");
    } finally {
      setAnalyzing(false);
    }
  };

  const handleCompareAb = async () => {
    setComparingAb(true);
    setError(null);
    try {
      const res = await apiFetch<AbCompareResult>("/workbench/compare-ab?mode_a=T&mode_b=T%2BLT", {
        method: "POST",
        body: JSON.stringify({
          title,
          scenario_id: selectedScenario || null,
          raw_logs: rawLogs,
          feature_mode: featureMode,
          topology_text: topologyText || null,
          metrics_json: metricsJson,
          image_urls: imageUrls,
          save_as_incident: false,
        }),
      });
      setAbResult(res);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "A/B ablasyon karşılaştırması çalıştırılamadı.");
    } finally {
      setComparingAb(false);
    }
  };

  return (
    <div className="space-y-4" onPaste={handlePaste}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-[18px] font-bold tracking-tight text-ink">
            Manuel Analiz &amp; Deneysel Çalışma Alanı
          </h1>
          <p className="text-[12px] text-muted m-0">
            Ham log dosyası/metni, pano ekran görüntüsü (yükle veya Ctrl+V yapıştır) ve servis topolojisi ile anında GNN + VLM KNA çalıştırın
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            className="input-field !w-auto font-mono-num text-[12px]"
            value={featureMode}
            onChange={(e) => setFeatureMode(e.target.value)}
          >
            <option value="T">Öznitelik: T (Yalnızca Telemetri)</option>
            <option value="T+LC">Öznitelik: T+LC (Log Sayımı)</option>
            <option value="T+LT">Öznitelik: T+LT (Drain3 TF-IDF+SVD)</option>
            <option value="T+LE">Öznitelik: T+LE (Embedding)</option>
          </select>
          <label className="btn-secondary cursor-pointer">
            <FileSpreadsheet className="w-3.5 h-3.5" />
            <span>{metricsFilename ? `Metrik: ${metricsFilename}` : "Metrik CSV/JSON"}</span>
            <input type="file" accept=".csv,.json" className="hidden" onChange={handleMetricsFileUpload} />
          </label>
          <button
            type="button"
            onClick={handleCompareAb}
            disabled={comparingAb || (!rawLogs.trim() && !selectedScenario && !metricsJson)}
            className="btn-secondary"
          >
            <Columns className="w-3.5 h-3.5" />
            <span>{comparingAb ? "Kıyaslanıyor..." : "A/B Kıyasla (T vs T+LT)"}</span>
          </button>
          <button
            type="button"
            onClick={handleRunAnalysis}
            disabled={analyzing || (!rawLogs.trim() && !selectedScenario && imageUrls.length === 0 && !metricsJson)}
            className="btn-primary"
          >
            <Play className="w-3.5 h-3.5" />
            <span>{analyzing ? "GATv2 + VLM Çalışıyor..." : "KNA Analizini Çalıştır"}</span>
          </button>
        </div>
      </div>

      {/* 1-Click Seminar Scenario Loader */}
      <div className="panel p-3.5">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-muted mb-2">
          Tek Tıkla Örnek Vaka Yükle (Seminer Senaryoları)
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
          {scenarios.map((sc) => (
            <button
              key={sc.id}
              type="button"
              onClick={() => loadScenario(sc.id)}
              className={`text-left p-3 rounded-sm border transition-colors ${
                selectedScenario === sc.id
                  ? "border-primary bg-primary/5"
                  : "border-line bg-canvas hover:bg-subtle"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <span className="text-[12.5px] font-semibold text-ink leading-snug">{sc.name}</span>
                <span className="font-mono-num text-[10.5px] px-1.5 py-0.5 bg-surface border border-line rounded-sm text-muted whitespace-nowrap shrink-0">
                  {sc.expected_root_cause}
                </span>
              </div>
              <p className="text-[11.5px] text-muted mt-1 mb-0">{sc.description}</p>
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="panel border-red-600/40 bg-red-600/5 p-3 text-[12.5px] text-critical">
          {error}
        </div>
      )}

      {/* Input Grid */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Left: Raw Logs Editor + Drain3 Preview */}
        <div className="xl:col-span-7 space-y-4">
          <div className="panel">
            <div className="panel-header">
              <div className="flex items-center gap-3 flex-1 min-w-0">
                <span className="text-[13px] font-semibold text-ink whitespace-nowrap">Ham Log Girişi</span>
                <input
                  type="text"
                  className="input-field !py-1 max-w-[320px]"
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="Analiz başlığı..."
                />
              </div>
              <div className="flex items-center gap-2">
                <label className="btn-secondary !py-1 !px-2 text-[11.5px] cursor-pointer">
                  <FileUp className="w-3.5 h-3.5" />
                  <span>Dosya (.log/.jsonl/.csv)</span>
                  <input
                    type="file"
                    accept=".log,.jsonl,.txt,.csv"
                    className="hidden"
                    onChange={handleLogFileUpload}
                  />
                </label>
                <button
                  type="button"
                  onClick={handleDrainPreview}
                  disabled={previewLoading || !rawLogs.trim()}
                  className="btn-secondary !py-1 !px-2 text-[11.5px]"
                >
                  <span>{previewLoading ? "Ayrıştırılıyor..." : "Drain3 Önizle"}</span>
                </button>
              </div>
            </div>
            <div className="p-3">
              <textarea
                rows={11}
                className="input-field font-mono-num text-[11.5px] leading-relaxed"
                placeholder="Örnek format: 14:21:05 ERROR [order-service] HikariPool-1 - Connection is not available, request timed out after 30001ms..."
                value={rawLogs}
                onChange={(e) => setRawLogs(e.target.value)}
              />
              <div className="mt-2 flex items-center justify-between text-[11px] text-muted">
                <span>Desteklenen biçimler: düz metin, `ZAMAN SEVİYE [servis] mesaj` veya JSONL</span>
                <label className="inline-flex items-center gap-1.5 cursor-pointer text-ink">
                  <input
                    type="checkbox"
                    checked={saveAsIncident}
                    onChange={(e) => setSaveAsIncident(e.target.checked)}
                  />
                  <span>Analiz sonucunu Olay Savaş Odasına kaydet</span>
                </label>
              </div>
            </div>
          </div>

          {/* Instant Drain3 Preview Table */}
          {drainPreview && (
            <div className="panel">
              <div className="panel-header">
                <span className="text-[12.5px] font-semibold text-ink">
                  Anlık Drain3 Şablon Önizleme (depth=4, sim_th=0.4)
                </span>
                <span className="font-mono-num text-[11px] text-muted">
                  Satır: {drainPreview.total_lines} | Şablon: {drainPreview.unique_templates} | Sıkıştırma: %
                  {(drainPreview.compression_ratio * 100).toFixed(1)}
                </span>
              </div>
              <div className="overflow-x-auto max-h-[200px]">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Servis</th>
                      <th>Küme</th>
                      <th>Şablon</th>
                      <th className="text-right">Adet</th>
                      <th className="text-right">Hata</th>
                    </tr>
                  </thead>
                  <tbody>
                    {drainPreview.templates.map((t, idx) => (
                      <tr key={idx}>
                        <td className="font-mono-num text-[11.5px] font-semibold">{t.service_name}</td>
                        <td className="font-mono-num text-muted">#{t.cluster_id}</td>
                        <td className="font-mono-num text-[11px]">{t.template}</td>
                        <td className="font-mono-num text-right">{t.count}</td>
                        <td className="font-mono-num text-right text-critical font-semibold">{t.error_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>

        {/* Right: Multi-Image Upload / Ctrl+V Paste + Optional Topology Editor */}
        <div className="xl:col-span-5 space-y-4">
          <div className="panel">
            <div className="panel-header">
              <span className="text-[13px] font-semibold text-ink">
                Pano Ekran Görüntüleri (VLM Görsel Girdisi)
              </span>
              <label className="btn-secondary !py-1 !px-2 text-[11.5px] cursor-pointer">
                <Upload className="w-3.5 h-3.5" />
                <span>Görsel Yükle</span>
                <input
                  type="file"
                  accept="image/png,image/jpeg,image/webp"
                  multiple
                  className="hidden"
                  onChange={handleImageInput}
                />
              </label>
            </div>
            <div className="p-3 space-y-2.5">
              <div className="border border-dashed border-line rounded-sm p-4 text-center bg-canvas">
                <ClipboardPaste className="w-5 h-5 mx-auto text-muted mb-1" />
                <div className="text-[12px] font-medium text-ink">
                  {uploadingImg
                    ? "Görsel yükleniyor..."
                    : "Grafana / Datadog / OpenShift ekran görüntüsünü Ctrl+V ile yapıştırın veya dosya seçin"}
                </div>
                <div className="text-[11px] text-muted mt-0.5">
                  PNG, JPG, WebP desteklenir. Görsel yüklenmezse yerleşik 4 panelli sentetik pano otomatik üretilir.
                </div>
              </div>

              {imageUrls.length > 0 && (
                <div className="grid grid-cols-2 gap-2">
                  {imageUrls.map((url, idx) => (
                    <div key={`${url}-${idx}`} className="border border-line rounded-sm overflow-hidden relative bg-canvas">
                      <img src={url} alt={`Yüklenen Pano ${idx + 1}`} className="w-full h-24 object-cover block" />
                      <button
                        type="button"
                        onClick={() => setImageUrls((prev) => prev.filter((_, i) => i !== idx))}
                        className="absolute top-1 right-1 bg-surface/90 border border-line p-1 rounded-sm text-critical"
                        title="Kaldır"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          <div className="panel">
            <div className="panel-header">
              <span className="text-[13px] font-semibold text-ink whitespace-nowrap">
                Servis Topolojisi (JSON / YAML)
              </span>
              <span className="text-[11px] text-muted font-mono-num whitespace-nowrap">
                Boşsa canlı graf kullanılır
              </span>
            </div>
            <div className="p-3">
              <textarea
                rows={7}
                className="input-field font-mono-num text-[11px]"
                placeholder='{"nodes": ["api-gateway", "order-service"], "edges": [{"source": "api-gateway", "target": "order-service"}]}'
                value={topologyText}
                onChange={(e) => setTopologyText(e.target.value)}
              />
            </div>
          </div>
        </div>
      </div>

      {/* Side-by-Side A/B Ablation Comparison Result */}
      {abResult && (
        <div className="panel">
          <div className="panel-header">
            <div>
              <h2 className="text-[13.5px] font-semibold text-ink">
                Yan Yana A/B Öznitelik Ablasyon Karşılaştırması ({abResult.mode_a.mode} vs {abResult.mode_b.mode})
              </h2>
              <span className="text-[11px] text-muted">
                Aynı olay üzerinde yalnızca telemetri (T) ile Drain3 TF-IDF+SVD (T+LT) katkısının doğrudan karşılaştırması
              </span>
            </div>
            <span
              className={`px-2 py-0.5 text-[11px] font-mono-num font-semibold rounded-sm border ${
                abResult.top1_agreement
                  ? "bg-green-700/10 text-healthy border-green-700/30"
                  : "bg-amber-600/10 text-warning border-amber-600/30"
              }`}
            >
              {abResult.top1_agreement ? "TOP-1 UZLAŞMA" : "TOP-1 FARKLI"}
            </span>
          </div>
          <div className="p-4 grid grid-cols-1 md:grid-cols-2 gap-4">
            {[abResult.mode_a, abResult.mode_b].map((side) => (
              <div key={side.mode} className="border border-line rounded-sm p-3 bg-canvas/40 space-y-2">
                <div className="flex items-center justify-between border-b border-line pb-1.5">
                  <span className="font-mono-num font-bold text-[13px] text-primary">MOD: {side.mode}</span>
                  <span className="font-mono-num text-[11px] text-muted">
                    Dim: {side.node_features_dim} · {side.pipeline_latency_ms} ms · Token Tasarrufu: %{side.token_savings_pct}
                  </span>
                </div>
                <div className="text-[12.5px]">
                  Kök Neden: <strong className="font-mono-num text-critical">{side.top_suspect}</strong> · Güven:{" "}
                  <strong className="font-mono-num">%{(side.confidence * 100).toFixed(1)}</strong>
                </div>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Servis</th>
                      <th className="text-right">GATv2</th>
                      <th className="text-right">GCN</th>
                      <th className="text-right">Z</th>
                    </tr>
                  </thead>
                  <tbody>
                    {side.top_suspects.map((s) => (
                      <tr key={s.service}>
                        <td className="font-mono-num">{s.rank}</td>
                        <td className="font-mono-num font-semibold">{s.service}</td>
                        <td className="font-mono-num text-right">%{(s.gat_probability * 100).toFixed(1)}</td>
                        <td className="font-mono-num text-right">%{(s.gcn_probability * 100).toFixed(1)}</td>
                        <td className="font-mono-num text-right">{s.robust_z_score.toFixed(1)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Inline Full GNN + VLM Result */}
      {result && (
        <div className="space-y-4 pt-2 border-t border-line">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-[15px] font-bold text-ink">
              Analiz Tamamlandı — <span className="font-mono-num text-primary">{result.code}</span>
            </h2>
            {result.incident_id && (
              <Link href={`/incidents/${result.incident_id}`} className="btn-primary">
                <span>Olay Savaş Odasında Aç</span>
                <ArrowUpRight className="w-3.5 h-3.5" />
              </Link>
            )}
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
            <div className="xl:col-span-6 panel p-2">
              <div className="px-2 py-1 text-[12px] font-semibold text-ink">Topoloji &amp; GAT İzolasyonu</div>
              <TopologyGraph
                nodes={result.topology_snapshot.nodes}
                edges={result.topology_snapshot.edges}
                height={300}
                highlightService={result.top_suspect_service}
              />
            </div>
            <div className="xl:col-span-6 panel">
              <div className="panel-header">
                <span className="text-[12.5px] font-semibold text-ink">Top-K Şüpheli Servisler</span>
                <span className="font-mono-num text-[11px] text-muted">Mod: {result.feature_mode}</span>
              </div>
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Sıra</th>
                    <th>Servis</th>
                    <th className="text-right">GAT</th>
                    <th className="text-right">GCN</th>
                    <th className="text-right">Z-Skoru</th>
                    <th className="text-right">PageRank</th>
                  </tr>
                </thead>
                <tbody>
                  {result.gnn_results.top_suspects.map((s) => (
                    <tr key={s.service}>
                      <td className="font-mono-num font-bold">#{s.rank}</td>
                      <td className={`font-mono-num font-semibold ${s.rank === 1 ? "text-critical" : ""}`}>
                        {s.service}
                      </td>
                      <td className="font-mono-num text-right">%{(s.gat_probability * 100).toFixed(1)}</td>
                      <td className="font-mono-num text-right">%{(s.gcn_probability * 100).toFixed(1)}</td>
                      <td className="font-mono-num text-right">{s.robust_z_score.toFixed(2)}</td>
                      <td className="font-mono-num text-right">{s.pagerank_score.toFixed(3)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <VlmReportPanel
            incidentId={result.incident_id ?? undefined}
            incidentCode={result.code}
            visualChannel={result.visual_channel}
            visualImagePaths={result.visual_image_paths}
            vlmReport={result.vlm_report}
          />
        </div>
      )}
    </div>
  );
}
