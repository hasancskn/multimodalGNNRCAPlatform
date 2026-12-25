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
          <Search className="w-3.5 h-3.5 text-muted absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            className="input-field pl-8"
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
              <th>Kod</th>
              <th>Olay Başlığı</th>
              <th>Kaynak</th>
              <th>Şiddet</th>
              <th>Durum</th>
              <th>GAT Kök Neden</th>
              <th>SRE Onayı</th>
              <th>Mod</th>
              <th>Token Tasarrufu</th>
              <th>Tespit</th>
              <th></th>
            </tr>
          </thead>
          <tbody>
            {incidents.map((inc) => (
              <tr key={inc.id}>
                <td className="font-mono-num font-semibold text-primary">
                  <Link href={`/incidents/${inc.id}`} className="hover:underline">
                    {inc.code}
                  </Link>
                </td>
                <td className="font-medium max-w-[300px] truncate">{inc.title}</td>
                <td className="font-mono-num text-[11px] text-muted">{inc.trigger_source}</td>
                <td><SeverityBadge severity={inc.severity} /></td>
                <td><StatusBadge status={inc.status} /></td>
                <td className="font-mono-num font-semibold text-critical">{inc.top_suspect_service}</td>
                <td className="font-mono-num text-[12px]">
                  {inc.confirmed_root_cause ? (
                    <span className="text-healthy font-semibold">{inc.confirmed_root_cause}</span>
                  ) : (
                    <span className="text-muted">Onaylanmadı</span>
                  )}
                </td>
                <td className="font-mono-num text-[11.5px]">{inc.feature_mode}</td>
                <td className="font-mono-num text-healthy">%{inc.token_savings_pct}</td>
                <td className="font-mono-num text-[11.5px] text-muted">{formatRelativeTime(inc.detected_at)}</td>
                <td className="text-right">
                  <Link href={`/incidents/${inc.id}`} className="btn-secondary !py-1 !px-2 text-[11.5px]">
                    <span>İncele</span>
                    <ArrowUpRight className="w-3 h-3" />
                  </Link>
                </td>
              </tr>
            ))}
            {!loading && incidents.length === 0 && (
              <tr>
                <td colSpan={11} className="text-center py-8 text-muted">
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
