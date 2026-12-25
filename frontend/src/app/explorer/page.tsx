"use client";

import React, { useEffect, useRef, useState } from "react";
import * as echarts from "echarts";
import { Plus, RefreshCw, Search, Trash2 } from "lucide-react";
import { apiFetch, formatRelativeTime } from "@/lib/api";
import { TopologyEdgeItem, TopologyNodeItem } from "@/lib/types";
import { TopologyGraph } from "@/components/TopologyGraph";
import { useTheme } from "@/lib/theme";

interface TemplateRow {
  id: number;
  service_name: string;
  cluster_id: number;
  template_text: string;
  param_count: number;
  total_count: number;
  error_count: number;
  last_seen: string;
}

interface LogRow {
  id: number;
  service_name: string;
  timestamp: string;
  level: string;
  raw_message: string;
  template_cluster_id: number | null;
  template_text: string | null;
  host: string | null;
}

export default function ExplorerPage() {
  const { theme } = useTheme();
  const isDark = theme === "dark";
  const chartRef = useRef<HTMLDivElement | null>(null);

  const [tab, setTab] = useState<"topology" | "templates" | "logs">("topology");
  const [nodes, setNodes] = useState<TopologyNodeItem[]>([]);
  const [edges, setEdges] = useState<TopologyEdgeItem[]>([]);
  const [templates, setTemplates] = useState<TemplateRow[]>([]);
  const [logs, setLogs] = useState<LogRow[]>([]);

  const [serviceFilter, setServiceFilter] = useState("");
  const [levelFilter, setLevelFilter] = useState("");
  const [queryText, setQueryText] = useState("");

  // Edge editor form
  const [newSrc, setNewSrc] = useState("");
  const [newDst, setNewDst] = useState("");
  const [newNodeName, setNewNodeName] = useState("");
  const [newNodeTier, setNewNodeTier] = useState("core");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadAll = async () => {
    const [topo, tmpls, logRows] = await Promise.all([
      apiFetch<{ nodes: TopologyNodeItem[]; edges: TopologyEdgeItem[] }>("/explorer/topology"),
      apiFetch<TemplateRow[]>(`/explorer/templates${serviceFilter ? `?service=${encodeURIComponent(serviceFilter)}` : ""}`),
      apiFetch<LogRow[]>(
        `/explorer/logs?limit=120${serviceFilter ? `&service=${encodeURIComponent(serviceFilter)}` : ""}${
          levelFilter ? `&level=${encodeURIComponent(levelFilter)}` : ""
        }${queryText ? `&q=${encodeURIComponent(queryText)}` : ""}`
      ),
    ]);
    setNodes(topo.nodes);
    setEdges(topo.edges);
    setTemplates(tmpls);
    setLogs(logRows);
  };

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (tab !== "templates" || !chartRef.current || templates.length === 0) return;
    const chart = echarts.init(chartRef.current);
    const top10 = templates.slice(0, 10).reverse();
    chart.setOption({
      animation: false,
      backgroundColor: "transparent",
      tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
      grid: { left: 190, right: 24, top: 16, bottom: 24 },
      xAxis: {
        type: "value",
        splitLine: { lineStyle: { color: isDark ? "#262C36" : "#E5E7EB", type: "dashed" } },
        axisLabel: { color: isDark ? "#8B949E" : "#4B5563", fontSize: 10 },
      },
      yAxis: {
        type: "category",
        data: top10.map((t) => `[${t.service_name}] #${t.cluster_id}`),
        axisLabel: { color: isDark ? "#E6EDF3" : "#111827", fontSize: 10.5, fontFamily: "'JetBrains Mono', monospace" },
      },
      series: [
        {
          name: "Toplam",
          type: "bar",
          data: top10.map((t) => t.total_count),
          itemStyle: { color: "#1D4ED8" },
          barMaxWidth: 16,
        },
        {
          name: "Hata",
          type: "bar",
          data: top10.map((t) => t.error_count),
          itemStyle: { color: "#DC2626" },
          barMaxWidth: 16,
        },
      ],
    });
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [tab, templates, isDark]);

  const handleAddNode = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newNodeName.trim()) return;
    await apiFetch("/explorer/topology/nodes", {
      method: "POST",
      body: JSON.stringify({ name: newNodeName.trim(), tier: newNodeTier }),
    });
    setNewNodeName("");
    setStatusMsg("Servis düğümü eklendi.");
    loadAll();
  };

  const handleAddEdge = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newSrc.trim() || !newDst.trim()) return;
    await apiFetch("/explorer/topology/edges", {
      method: "POST",
      body: JSON.stringify({ source_service: newSrc.trim(), target_service: newDst.trim() }),
    });
    setNewSrc("");
    setNewDst("");
    setStatusMsg("Servis bağımlılık kenarı eklendi.");
    loadAll();
  };

  const handleDeleteEdge = async (edgeId?: number) => {
    if (!edgeId) return;
    await apiFetch(`/explorer/topology/edges/${edgeId}`, { method: "DELETE" });
    setStatusMsg("Bağımlılık kenarı silindi.");
    loadAll();
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-[18px] font-bold tracking-tight text-ink">Topoloji &amp; Log Gezgini</h1>
          <p className="text-[12px] text-muted m-0">
            Servis bağımlılık grafı editörü, canlı Drain3 şablon kataloğu ve ham log arama arayüzü
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          {(
            [
              ["topology", "Topoloji Editörü"],
              ["templates", `Drain3 Şablonları (${templates.length})`],
              ["logs", `Ham Loglar (${logs.length})`],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={tab === key ? "btn-primary" : "btn-secondary"}
            >
              {label}
            </button>
          ))}
          <button type="button" onClick={loadAll} className="btn-secondary" aria-label="Verileri Yenile" title="Yenile">
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {statusMsg && (
        <div className="panel p-2.5 text-[12px] bg-green-700/10 border-green-700/30 text-healthy">
          {statusMsg}
        </div>
      )}

      {tab === "topology" && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          <div className="xl:col-span-8 panel p-2">
            <TopologyGraph nodes={nodes} edges={edges} height={540} />
          </div>
          <div className="xl:col-span-4 space-y-4">
            <form onSubmit={handleAddNode} className="panel p-3.5 space-y-2.5">
              <div className="text-[12.5px] font-semibold text-ink">Yeni Servis Düğümü Ekle</div>
              <input
                type="text"
                className="input-field font-mono-num"
                placeholder="Servis adı (örn. billing-service)"
                value={newNodeName}
                onChange={(e) => setNewNodeName(e.target.value)}
              />
              <div className="flex gap-2">
                <select className="input-field" value={newNodeTier} onChange={(e) => setNewNodeTier(e.target.value)}>
                  <option value="edge">edge</option>
                  <option value="gateway">gateway</option>
                  <option value="core">core</option>
                  <option value="database">database</option>
                  <option value="cache">cache</option>
                </select>
                <button type="submit" className="btn-primary shrink-0">
                  <Plus className="w-3.5 h-3.5" />
                  <span>Ekle</span>
                </button>
              </div>
            </form>

            <form onSubmit={handleAddEdge} className="panel p-3.5 space-y-2.5">
              <div className="text-[12.5px] font-semibold text-ink">Bağımlılık Kenarı Tanımla (Kaynak → Hedef)</div>
              <input
                type="text"
                className="input-field font-mono-num"
                placeholder="Çağırıcı servis (örn. order-service)"
                value={newSrc}
                onChange={(e) => setNewSrc(e.target.value)}
              />
              <input
                type="text"
                className="input-field font-mono-num"
                placeholder="Hedef servis (örn. redis-cache)"
                value={newDst}
                onChange={(e) => setNewDst(e.target.value)}
              />
              <button type="submit" className="btn-primary w-full justify-center">
                <Plus className="w-3.5 h-3.5" />
                <span>Bağımlılık Ekle</span>
              </button>
            </form>

            <div className="panel">
              <div className="panel-header">
                <span className="text-[12px] font-semibold">Aktif Kenarlar ({edges.length})</span>
              </div>
              <div className="max-h-[225px] overflow-y-auto">
                <table className="data-table">
                  <tbody>
                    {edges.map((e) => (
                      <tr key={`${e.id}-${e.source}-${e.target}`}>
                        <td className="font-mono-num text-[11px] whitespace-nowrap">
                          {e.source} → {e.target}
                        </td>
                        <td className="text-right">
                          <button
                            type="button"
                            onClick={() => handleDeleteEdge(e.id)}
                            className="text-critical hover:underline p-1"
                            aria-label={`Bağımlılığı sil: ${e.source} -> ${e.target}`}
                            title="Kenarı sil"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}

      {tab === "templates" && (
        <div className="space-y-4">
          <div className="panel p-3">
            <div className="text-[12.5px] font-semibold text-ink mb-2">
              En Sık Görülen Drain3 Şablonları (Toplam vs Hata Frekansı)
            </div>
            <div ref={chartRef} className="w-full h-[260px]" />
          </div>

          <div className="panel overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Servis</th>
                  <th>Küme ID</th>
                  <th>Drain3 Şablonu</th>
                  <th className="text-right">Parametre</th>
                  <th className="text-right">Toplam</th>
                  <th className="text-right">Hata</th>
                  <th>Son Görülme</th>
                </tr>
              </thead>
              <tbody>
                {templates.map((t) => (
                  <tr key={t.id}>
                    <td className="font-mono-num font-semibold whitespace-nowrap">{t.service_name}</td>
                    <td className="font-mono-num text-muted whitespace-nowrap">#{t.cluster_id}</td>
                    <td className="font-mono-num text-[11.5px]">{t.template_text}</td>
                    <td className="font-mono-num text-right">{t.param_count}</td>
                    <td className="font-mono-num text-right font-semibold">{t.total_count}</td>
                    <td className="font-mono-num text-right text-critical font-semibold">{t.error_count}</td>
                    <td className="font-mono-num text-[11px] text-muted whitespace-nowrap">{formatRelativeTime(t.last_seen)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "logs" && (
        <div className="space-y-3">
          <div className="panel p-3 flex flex-wrap items-center gap-2.5">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="w-3.5 h-3.5 text-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="text"
                className="input-field input-search"
                placeholder="Ham log veya şablon içinde ara..."
                value={queryText}
                onChange={(e) => setQueryText(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && loadAll()}
              />
            </div>
            <select className="input-field !w-auto" value={serviceFilter} onChange={(e) => setServiceFilter(e.target.value)}>
              <option value="">Tüm Servisler</option>
              {nodes.map((n) => (
                <option key={n.name} value={n.name}>
                  {n.name}
                </option>
              ))}
            </select>
            <select className="input-field !w-auto" value={levelFilter} onChange={(e) => setLevelFilter(e.target.value)}>
              <option value="">Tüm Seviyeler</option>
              <option value="FATAL">FATAL</option>
              <option value="ERROR">ERROR</option>
              <option value="WARN">WARN</option>
              <option value="INFO">INFO</option>
            </select>
            <button type="button" onClick={loadAll} className="btn-primary">
              Ara
            </button>
          </div>

          <div className="panel overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Zaman</th>
                  <th>Seviye</th>
                  <th>Servis</th>
                  <th>Küme</th>
                  <th>Ham Mesaj</th>
                </tr>
              </thead>
              <tbody>
                {logs.map((l) => (
                  <tr key={l.id}>
                    <td className="font-mono-num text-[11px] text-muted whitespace-nowrap">
                      {formatRelativeTime(l.timestamp)}
                    </td>
                    <td className="font-mono-num text-[11px] font-semibold">
                      <span
                        className={
                          l.level === "ERROR" || l.level === "FATAL"
                            ? "text-critical"
                            : l.level === "WARN"
                            ? "text-warning"
                            : "text-muted"
                        }
                      >
                        {l.level}
                      </span>
                    </td>
                    <td className="font-mono-num text-[11.5px] font-semibold whitespace-nowrap">{l.service_name}</td>
                    <td className="font-mono-num text-[11px] text-muted whitespace-nowrap">#{l.template_cluster_id ?? "-"}</td>
                    <td className="font-mono-num text-[11.5px] break-words">{l.raw_message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
