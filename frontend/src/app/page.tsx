"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, RefreshCw } from "lucide-react";
import { apiFetch, formatRelativeTime } from "@/lib/api";
import { OverviewResponse } from "@/lib/types";
import { TopologyGraph } from "@/components/TopologyGraph";
import { SeverityBadge, StatusBadge } from "@/components/Badges";
import { useLiveEvents } from "@/lib/useLiveEvents";

export default function OverviewPage() {
  const [data, setData] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadOverview = async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await apiFetch<OverviewResponse>("/dashboard/overview");
      setData(res);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Veri yüklenemedi.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadOverview();
  }, []);

  useLiveEvents((eventType) => {
    if (eventType === "incident_created" || eventType === "incident_updated" || eventType === "model_trained") {
      loadOverview();
    }
  });

  const kpis = data?.kpis;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-[18px] font-bold tracking-tight text-ink">Komuta Merkezi</h1>
          <p className="text-[12px] text-muted m-0">
            Canlı mikroservis bağımlılık topolojisi, 15sn kayan pencere anomali durumu ve GNN + VLM teşhis özeti
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link href="/workbench" className="btn-primary">
            <span>Manuel Analiz Başlat</span>
          </Link>
          <button type="button" onClick={loadOverview} className="btn-secondary" disabled={loading}>
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Yenile</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="panel border-red-600/40 bg-red-600/5 p-3 text-[12.5px] text-critical">
          Hata: {error}
        </div>
      )}

      {/* Enterprise KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
        <div className="panel p-3.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">Aktif Olaylar</div>
          <div className="mt-1.5 flex items-baseline justify-between">
            <span className={`text-[24px] font-bold font-mono-num ${(kpis?.active_incidents ?? 0) > 0 ? "text-critical" : "text-healthy"}`}>
              {kpis ? kpis.active_incidents : "—"}
            </span>
            <span className="text-[11px] font-mono-num text-muted">Toplam: {kpis?.total_incidents ?? 0}</span>
          </div>
        </div>

        <div className="panel p-3.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">İzlenen Servisler</div>
          <div className="mt-1.5 flex items-baseline justify-between">
            <span className="text-[24px] font-bold font-mono-num text-ink">
              {kpis ? kpis.monitored_services : "—"}
            </span>
            <span className="text-[11px] font-mono-num text-warning">
              Bozulmuş: {kpis?.degraded_services ?? 0}
            </span>
          </div>
        </div>

        <div className="panel p-3.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">Ortalama MTTR</div>
          <div className="mt-1.5 flex items-baseline justify-between">
            <span className="text-[24px] font-bold font-mono-num text-ink">
              {kpis ? `${kpis.avg_mttr_minutes} dk` : "—"}
            </span>
            <span className="text-[11px] font-mono-num text-healthy">Hedef &lt; 5 dk</span>
          </div>
        </div>

        <div className="panel p-3.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">GNN Top-1 Doğruluk</div>
          <div className="mt-1.5 flex items-baseline justify-between">
            <span className="text-[24px] font-bold font-mono-num text-primary">
              {kpis ? `%${kpis.gnn_top1_accuracy_pct}` : "—"}
            </span>
            <span className="text-[11px] font-mono-num text-muted">Mod: {kpis?.active_feature_mode ?? "T+LT"}</span>
          </div>
        </div>

        <div className="panel p-3.5">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted">VLM Token Tasarrufu</div>
          <div className="mt-1.5 flex items-baseline justify-between">
            <span className="text-[24px] font-bold font-mono-num text-healthy">
              {kpis ? `%${kpis.vlm_token_savings_pct}` : "—"}
            </span>
            <span className="text-[11px] font-mono-num text-muted">Şablon: {kpis?.drain_templates_count ?? 0}</span>
          </div>
        </div>
      </div>

      {/* Live Service Dependency Topology */}
      <div className="panel">
        <div className="panel-header">
          <div>
            <h2 className="text-[13.5px] font-semibold text-ink">Canlı Servis Bağımlılık Topolojisi</h2>
            <span className="text-[11px] text-muted">
              Düğümler Sağlam Z-Skoruna göre renklendirilir; kenarlar ortalama gecikme ve hata yayılımını gösterir
            </span>
          </div>
          <div className="flex items-center gap-3 text-[11px] font-mono-num">
            <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-critical inline-block" /> Kritik</span>
            <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-warning inline-block" /> Bozulmuş</span>
            <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-healthy inline-block" /> Sağlıklı</span>
            <Link href="/explorer" className="btn-secondary !py-1 !px-2 text-[11.5px]">Topoloji Editörü</Link>
          </div>
        </div>
        <div className="p-2">
          {data ? (
            <TopologyGraph nodes={data.topology.nodes} edges={data.topology.edges} height={350} />
          ) : (
            <div className="h-[350px] flex items-center justify-center text-muted text-[12.5px]">
              Topoloji yükleniyor...
            </div>
          )}
        </div>
      </div>

      {/* Recent Detected Anomalies / Incidents Table */}
      <div className="panel">
        <div className="panel-header">
          <h2 className="text-[13.5px] font-semibold text-ink">Son Tespit Edilen Olaylar ve KNA Sonuçları</h2>
          <Link href="/incidents" className="text-[12px] text-primary hover:underline font-medium">
            Tüm Olaylar →
          </Link>
        </div>
        <div className="overflow-x-auto">
          <table className="data-table">
            <thead>
              <tr>
                <th>Olay</th>
                <th>Şiddet / Durum</th>
                <th>Kök Neden (GATv2)</th>
                <th>SRE Onayı</th>
                <th>Güven</th>
                <th>Tespit Zamanı</th>
                <th className="text-right">İşlem</th>
              </tr>
            </thead>
            <tbody>
              {(data?.recent_incidents || []).map((inc) => (
                <tr key={inc.id}>
                  <td className="max-w-[380px]">
                    <div className="flex items-center gap-2">
                      <Link href={`/incidents/${inc.id}`} className="font-mono-num font-semibold text-primary hover:underline whitespace-nowrap">
                        {inc.code}
                      </Link>
                      <span className="font-medium text-ink truncate" title={inc.title}>
                        {inc.title}
                      </span>
                    </div>
                    <div className="text-[11px] text-muted truncate mt-0.5">{inc.fault_category}</div>
                  </td>
                  <td className="whitespace-nowrap">
                    <div className="flex items-center gap-1.5">
                      <SeverityBadge severity={inc.severity} />
                      <StatusBadge status={inc.status} />
                    </div>
                  </td>
                  <td className="font-mono-num font-semibold text-critical whitespace-nowrap">
                    {inc.top_suspect_service}
                  </td>
                  <td className="font-mono-num text-[12px] whitespace-nowrap">
                    {inc.confirmed_root_cause ? (
                      <span className="text-healthy font-semibold">{inc.confirmed_root_cause}</span>
                    ) : (
                      <span className="text-muted">Bekliyor</span>
                    )}
                  </td>
                  <td className="font-mono-num whitespace-nowrap">%{(inc.confidence * 100).toFixed(1)}</td>
                  <td className="font-mono-num text-[11.5px] text-muted whitespace-nowrap">
                    {formatRelativeTime(inc.detected_at)}
                  </td>
                  <td className="text-right whitespace-nowrap">
                    <Link href={`/incidents/${inc.id}`} className="btn-secondary !py-1 !px-2.5 text-[11.5px]">
                      <span>Savaş Odası</span>
                      <ArrowUpRight className="w-3 h-3" />
                    </Link>
                  </td>
                </tr>
              ))}
              {!loading && (data?.recent_incidents?.length ?? 0) === 0 && (
                <tr>
                  <td colSpan={7} className="text-center py-6 text-muted">
                    Henüz kayıtlı olay bulunmuyor.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
