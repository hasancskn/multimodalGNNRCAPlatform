"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowUpRight, RefreshCw, Search } from "lucide-react";
import { apiFetch, formatRelativeTime } from "@/lib/api";
import { IncidentSummary } from "@/lib/types";
import { SeverityBadge, StatusBadge } from "@/components/Badges";
import { useLiveEvents } from "@/lib/useLiveEvents";

export default function IncidentsListPage() {
  const [incidents, setIncidents] = useState<IncidentSummary[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (statusFilter) params.set("status", statusFilter);
      if (severityFilter) params.set("severity", severityFilter);
      if (search.trim()) params.set("q", search.trim());
      const res = await apiFetch<IncidentSummary[]>(`/incidents?${params.toString()}`);
      setIncidents(res);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter, severityFilter]);

  useLiveEvents((eventType) => {
    if (eventType === "incident_created" || eventType === "incident_updated") {
      load();
    }
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-[18px] font-bold tracking-tight text-ink">Olay Savaş Odası — Olay Kuyruğu</h1>
          <p className="text-[12px] text-muted m-0">
            Çevrimiçi anomali tespiti, Alertmanager webhook ve manuel çalışma alanından üretilen tüm KNA olayları
          </p>
        </div>
        <button type="button" onClick={load} className="btn-secondary">
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          <span>Listeyi Yenile</span>
        </button>
      </div>

      {/* Filter Bar */}
      <div className="panel p-3 flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="w-3.5 h-3.5 text-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            className="input-field input-search"
            placeholder="Olay kodu, başlık veya servis adı ara..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && load()}
          />
        </div>
        <select
          className="input-field !w-auto min-w-[150px]"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
        >
          <option value="">Tüm Durumlar</option>
          <option value="open">Açık</option>
          <option value="investigating">İnceleniyor</option>
          <option value="resolved">Çözüldü</option>
        </select>
        <select
          className="input-field !w-auto min-w-[150px]"
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
        >
          <option value="">Tüm Şiddetler</option>
          <option value="critical">Kritik</option>
          <option value="high">Yüksek</option>
          <option value="medium">Orta</option>
          <option value="low">Düşük</option>
        </select>
        <button type="button" onClick={load} className="btn-primary">
          Filtrele
        </button>
      </div>

      <div className="panel overflow-x-auto">
        <table className="data-table">
          <thead>
            <tr>
              <th>Olay Kodu &amp; Başlık</th>
              <th>Şiddet / Durum</th>
              <th>Kök Neden (GATv2)</th>
              <th>SRE Onayı</th>
              <th>Mod / Tasarruf</th>
              <th>Tespit Zamanı</th>
              <th className="text-right">İşlem</th>
            </tr>
          </thead>
          <tbody>
            {incidents.map((inc) => (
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
                  <div className="font-mono-num text-[10.5px] text-muted mt-0.5">
                    Kaynak: {inc.trigger_source} · {inc.fault_category}
                  </div>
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
                    <span className="text-muted">Onaylanmadı</span>
                  )}
                </td>
                <td className="font-mono-num text-[11.5px] whitespace-nowrap">
                  <span>{inc.feature_mode}</span>
                  <span className="text-muted"> · </span>
                  <span className="text-healthy">%{inc.token_savings_pct}</span>
                </td>
                <td className="font-mono-num text-[11.5px] text-muted whitespace-nowrap">
                  {formatRelativeTime(inc.detected_at)}
                </td>
                <td className="text-right whitespace-nowrap">
                  <Link href={`/incidents/${inc.id}`} className="btn-secondary !py-1 !px-2.5 text-[11.5px]">
                    <span>İncele</span>
                    <ArrowUpRight className="w-3 h-3" />
                  </Link>
                </td>
              </tr>
            ))}
            {!loading && incidents.length === 0 && (
              <tr>
                <td colSpan={7} className="text-center py-8 text-muted">
                  Filtre kriterlerine uyan olay kaydı bulunamadı.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
