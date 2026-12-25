"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, CheckCircle2, RefreshCw } from "lucide-react";
import { apiFetch, formatRelativeTime } from "@/lib/api";
import { IncidentDetail } from "@/lib/types";
import { SeverityBadge, StatusBadge } from "@/components/Badges";
import { TopologyGraph } from "@/components/TopologyGraph";
import { MetricsChartGrid } from "@/components/MetricsChart";
import { VlmReportPanel } from "@/components/VlmReportPanel";

export default function IncidentWarRoomPage() {
  const params = useParams();
  const id = String(params?.id || "");
  const [incident, setIncident] = useState<IncidentDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [reanalyzing, setReanalyzing] = useState(false);
  const [selectedService, setSelectedService] = useState<string>("");
  const [confirmRootCause, setConfirmRootCause] = useState<string>("");
  const [feedback, setFeedback] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const res = await apiFetch<IncidentDetail>(`/incidents/${id}`);
      setIncident(res);
      setSelectedService(res.top_suspect_service);
      setConfirmRootCause(res.confirmed_root_cause || res.top_suspect_service);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (id) load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const handleStatusChange = async (newStatus: "open" | "investigating" | "resolved") => {
    if (!incident) return;
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await apiFetch<IncidentDetail>(`/incidents/${incident.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: newStatus }),
      });
      setIncident(updated);
      setFeedback(`Olay durumu '${newStatus.toUpperCase()}' olarak güncellendi.`);
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmRootCause = async () => {
    if (!incident || !confirmRootCause) return;
    setSaving(true);
    setFeedback(null);
    try {
      const updated = await apiFetch<IncidentDetail>(`/incidents/${incident.id}`, {
        method: "PATCH",
        body: JSON.stringify({ confirmed_root_cause: confirmRootCause }),
      });
      setIncident(updated);
      setFeedback(
        `Gerçek kök neden '${confirmRootCause}' olarak etiketlendi. Artık Model Merkezinden GAT modelini yeniden eğitebilirsiniz.`
      );
    } finally {
      setSaving(false);
    }
  };

  const handleReanalyze = async () => {
    if (!incident) return;
    setReanalyzing(true);
    setFeedback(null);
    try {
      const updated = await apiFetch<IncidentDetail>(`/incidents/${incident.id}/reanalyze`, {
        method: "POST",
      });
      setIncident(updated);
      setSelectedService(updated.top_suspect_service);
      setFeedback("Olay mevcut GNN/VLM yapılandırmasıyla yeniden analiz edildi.");
    } finally {
      setReanalyzing(false);
    }
  };

  if (loading || !incident) {
    return (
      <div className="panel p-8 text-center text-muted text-[13px]">
        Olay Savaş Odası yükleniyor...
      </div>
    );
  }

  const allServices = (incident.topology_snapshot?.nodes || []).map((n) => n.name);
  const methods = incident.gnn_results?.methods || {};
  const gatList = methods["GAT"] || [];
  const gcnList = methods["GCN"] || [];
  const zList = methods["Robust_Z_Score"] || [];
  const pprList = methods["Personalized_PageRank"] || [];

  const focusSvc = selectedService || incident.top_suspect_service;
  const neighbors = (incident.topology_snapshot?.edges || [])
    .filter((e) => e.source === focusSvc || e.target === focusSvc)
    .map((e) => (e.source === focusSvc ? e.target : e.source));

  const seriesLen = (incident.metrics_series?.[focusSvc] || []).length;
  const faultStart = Math.max(Math.floor(seriesLen * 0.58), 0);
  const faultEnd = Math.max(seriesLen - 1, faultStart);

  return (
    <div className="space-y-4">
      {/* War Room Header */}
      <div className="panel p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2 text-[11.5px] font-mono-num text-muted">
              <Link href="/incidents" className="inline-flex items-center gap-1 text-primary hover:underline no-print">
                <ArrowLeft className="w-3.5 h-3.5" />
                <span>Olay Listesi</span>
              </Link>
              <span>/</span>
              <span className="font-semibold text-ink">{incident.code}</span>
              <SeverityBadge severity={incident.severity} />
              <StatusBadge status={incident.status} />
              <span className="px-1.5 py-0.5 bg-subtle border border-line rounded-sm">
                MOD: {incident.feature_mode}
              </span>
            </div>
            <h1 className="text-[17px] font-bold text-ink">{incident.title}</h1>
            <div className="text-[11.5px] font-mono-num text-muted flex flex-wrap gap-3">
              <span>Tespit: {formatRelativeTime(incident.detected_at)}</span>
              <span>|</span>
              <span>Kaynak: {incident.trigger_source}</span>
              <span>|</span>
              <span>
                GAT Kök Neden: <strong className="text-critical">{incident.top_suspect_service}</strong>
              </span>
              {incident.confirmed_root_cause && (
                <>
                  <span>|</span>
                  <span>
                    SRE Onaylı: <strong className="text-healthy">{incident.confirmed_root_cause}</strong>
                  </span>
                </>
              )}
            </div>
          </div>

          {/* Status & Human-in-the-Loop Controls */}
          <div className="flex flex-wrap items-center gap-2 no-print">
            <select
              className="input-field !w-auto text-[12px]"
              value={incident.status}
              disabled={saving}
              onChange={(e) => handleStatusChange(e.target.value as "open" | "investigating" | "resolved")}
            >
              <option value="open">Durum: Açık</option>
              <option value="investigating">Durum: İnceleniyor</option>
              <option value="resolved">Durum: Çözüldü</option>
            </select>

            <div className="flex items-center gap-1 border border-line rounded-sm p-1 bg-canvas">
              <select
                className="bg-transparent text-[12px] font-mono-num px-1.5 outline-none text-ink"
                value={confirmRootCause}
                onChange={(e) => setConfirmRootCause(e.target.value)}
              >
                {allServices.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={handleConfirmRootCause}
                disabled={saving}
                className="btn-primary !py-1 !px-2 text-[11.5px]"
              >
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>Kök Nedeni Onayla</span>
              </button>
            </div>

            <button type="button" onClick={handleReanalyze} disabled={reanalyzing} className="btn-secondary !py-1.5">
              <RefreshCw className={`w-3.5 h-3.5 ${reanalyzing ? "animate-spin" : ""}`} />
              <span>Yeniden Analiz</span>
            </button>
          </div>
        </div>

        {feedback && (
          <div className="mt-3 px-3 py-2 text-[12px] bg-blue-600/10 border border-blue-600/30 text-primary rounded-sm">
            {feedback}
          </div>
        )}

        {/* Top-3 Diagnostic Signal Strip (GATv2, Z-Score, CUSUM Change-Point, Missing Ratio, Anon Slope) */}
        {(incident.gnn_results?.top_suspects || []).length > 0 && (
          <div className="mt-3 pt-3 border-t border-line grid grid-cols-1 md:grid-cols-3 gap-2.5">
            {incident.gnn_results.top_suspects.slice(0, 3).map((s) => (
              <button
                key={s.service}
                type="button"
                onClick={() => setSelectedService(s.service)}
                className={`text-left p-2.5 rounded-sm border transition-colors ${
                  focusSvc === s.service
                    ? "border-primary bg-primary/5"
                    : "border-line bg-canvas hover:bg-subtle"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono-num text-[12px] font-bold text-ink">
                    #{s.rank} {s.service}
                  </span>
                  <span className={`font-mono-num text-[11px] font-semibold ${s.rank === 1 ? "text-critical" : "text-primary"}`}>
                    GATv2 %{(s.gat_probability * 100).toFixed(1)}
                  </span>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 text-[10.5px] font-mono-num text-muted">
                  <span>Z={s.robust_z_score.toFixed(1)}</span>
                  <span>
                    CUSUM={(s.cusum_score ?? 0).toFixed(1)}
                    {s.change_point_idx !== null && s.change_point_idx !== undefined ? `@${s.change_point_idx}` : ""}
                  </span>
                  <span>Miss=%{Math.round(s.metric_missing_ratio * 100)}</span>
                  <span>Anon={s.anon_memory_slope >= 0 ? "+" : ""}{s.anon_memory_slope.toFixed(1)} MB/dk</span>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Split-Pane Top: Interactive Topology Graph + Comparative GNN Ranking & Drain3 Diff */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Left/Top: Service Dependency Graph with GAT Attention */}
        <div className="xl:col-span-6 panel flex flex-col">
          <div className="panel-header">
            <div className="min-w-0">
              <h2 className="text-[13px] font-semibold text-ink">
                Servis Bağımlılık Grafı ve GATv2 Dikkat Ağırlıkları (α)
              </h2>
              <span className="text-[11px] text-muted">
                Zaman serisini odaklamak için bir düğüme tıklayın (Odak: <span className="font-mono-num font-semibold text-ink">{focusSvc}</span>)
              </span>
            </div>
            <span className="text-[10.5px] font-mono-num px-2 py-0.5 bg-subtle border border-line rounded-sm text-muted whitespace-nowrap shrink-0">
              {incident.gnn_results?.trained_checkpoint_used ? "Eğitilmiş GATv2" : "Hibrit Soğuk Başlangıç"}
            </span>
          </div>
          <div className="p-2 flex-1">
            <TopologyGraph
              nodes={incident.topology_snapshot?.nodes || []}
              edges={incident.topology_snapshot?.edges || []}
              height={390}
              highlightService={incident.top_suspect_service}
              onSelectService={(svc) => setSelectedService(svc)}
            />
          </div>
        </div>

        {/* Right/Top: Multi-Method Comparison + Drain3 Template Diff */}
        <div className="xl:col-span-6 space-y-4">
          {/* Multi-Method Top-3 Comparison Table */}
          <div className="panel">
            <div className="panel-header">
              <h2 className="text-[13px] font-semibold text-ink">
                Çoklu Yöntem Karşılaştırması (Top-3)
              </h2>
              <span className="text-[11px] font-mono-num text-muted whitespace-nowrap shrink-0">
                Öznitelik Boyutu: {incident.gnn_results?.node_features_dim || 0}
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th className="w-[46px]">Sıra</th>
                    <th>GATv2 (4 Head)</th>
                    <th>GCN</th>
                    <th>Sağlam Z</th>
                    <th>PageRank</th>
                  </tr>
                </thead>
                <tbody>
                  {[0, 1, 2].map((idx) => (
                    <tr key={idx}>
                      <td className="font-mono-num font-bold text-muted">#{idx + 1}</td>
                      <td className="font-mono-num leading-tight">
                        {gatList[idx] ? (
                          <>
                            <div className={`text-[11.5px] whitespace-nowrap ${idx === 0 ? "text-critical font-bold" : "font-medium"}`}>
                              {gatList[idx].service}
                            </div>
                            <div className="text-[10.5px] text-muted">%{(gatList[idx].score * 100).toFixed(1)}</div>
                          </>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="font-mono-num leading-tight">
                        {gcnList[idx] ? (
                          <>
                            <div className="text-[11.5px] whitespace-nowrap font-medium">{gcnList[idx].service}</div>
                            <div className="text-[10.5px] text-muted">%{(gcnList[idx].score * 100).toFixed(1)}</div>
                          </>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="font-mono-num leading-tight">
                        {zList[idx] ? (
                          <>
                            <div className="text-[11.5px] whitespace-nowrap font-medium">{zList[idx].service}</div>
                            <div className="text-[10.5px] text-muted">z={zList[idx].composite_z.toFixed(1)}</div>
                          </>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="font-mono-num leading-tight">
                        {pprList[idx] ? (
                          <>
                            <div className="text-[11.5px] whitespace-nowrap font-medium">{pprList[idx].service}</div>
                            <div className="text-[10.5px] text-muted">{pprList[idx].score.toFixed(3)}</div>
                          </>
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Drain3 Log Template Diff */}
          <div className="panel">
            <div className="panel-header">
              <h2 className="text-[13px] font-semibold text-ink">
                Drain3 Log Şablon Farkları (Temel vs Hata)
              </h2>
              <span className="text-[11px] font-mono-num text-muted whitespace-nowrap shrink-0">
                depth=4 · sim_th=0.4
              </span>
            </div>
            <div className="overflow-y-auto max-h-[220px]">
              <table className="data-table table-fixed w-full">
                <thead>
                  <tr>
                    <th className="w-[126px]">Servis</th>
                    <th>Şablon</th>
                    <th className="w-[54px] text-right">Temel</th>
                    <th className="w-[50px] text-right">Hata</th>
                    <th className="w-[62px] text-right">Artış</th>
                  </tr>
                </thead>
                <tbody>
                  {(incident.template_diff || []).slice(0, 6).map((t, i) => (
                    <tr key={`${t.service_name}-${t.cluster_id}-${i}`}>
                      <td className="font-mono-num text-[11px] font-semibold truncate" title={t.service_name}>
                        {t.service_name}
                      </td>
                      <td className="font-mono-num text-[11px] truncate" title={t.template}>
                        {t.template}
                      </td>
                      <td className="font-mono-num text-right text-muted">{t.baseline_count}</td>
                      <td className="font-mono-num text-right font-semibold text-critical">{t.fault_count}</td>
                      <td className="font-mono-num text-right whitespace-nowrap">
                        {t.is_novel ? (
                          <span className="px-1.5 py-0.5 text-[10px] font-semibold bg-red-600/10 text-critical border border-red-600/30 rounded-sm">
                            YENİ
                          </span>
                        ) : (
                          `${t.ratio}x`
                        )}
                      </td>
                    </tr>
                  ))}
                  {(incident.template_diff || []).length === 0 && (
                    <tr>
                      <td colSpan={5} className="text-center py-4 text-muted">
                        Hata penceresinde ayrıştırılmış şablon farkı bulunamadı.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </div>

      {/* Middle Panel: Synchronized Time Series (Apache ECharts) */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <h2 className="text-[13.5px] font-semibold text-ink">
            Senkronize Zaman Serileri — Odak: <span className="font-mono-num text-critical">{focusSvc}</span> (+ 1-Hop Komşular)
          </h2>
          <span className="text-[11px] font-mono-num text-muted">
            Kırmızı bant: Hata penceresi ({faultStart}–{faultEnd}) · 15sn örnekleme
          </span>
        </div>
        <MetricsChartGrid
          metricsSeries={incident.metrics_series || {}}
          focusService={focusSvc}
          neighborServices={neighbors}
          faultStartIdx={faultStart}
          faultEndIdx={faultEnd}
        />
      </div>

      {/* Bottom Panel: Multimodal VLM Diagnosis Report */}
      <VlmReportPanel
        incidentId={incident.id}
        incidentCode={incident.code}
        visualChannel={incident.visual_channel}
        visualImagePaths={incident.visual_image_paths || []}
        vlmReport={incident.vlm_report}
      />
    </div>
  );
}
