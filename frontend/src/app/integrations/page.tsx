"use client";

import React, { useEffect, useState } from "react";
import { Bell, Check, Copy, DownloadCloud, Info, Key, Pencil, Play, Plus, RefreshCw, Save, Send, Terminal, Trash2, X } from "lucide-react";
import { apiFetch, formatRelativeTime } from "@/lib/api";
import { ConnectorItem } from "@/lib/types";

interface NotificationChannelRow {
  id: number;
  name: string;
  channel_type: "slack" | "teams" | "webhook";
  webhook_url_masked: string;
  has_signing_secret: boolean;
  min_severity: string;
  is_enabled: boolean;
  last_sent_at: string | null;
  last_status: string | null;
  last_message: string | null;
}

interface ApiKeyRow {
  id: number;
  name: string;
  key_prefix: string;
  scopes: string;
  is_active: boolean;
  last_used_at: string | null;
  created_by: string;
  created_at: string;
}

interface AgentSnippets {
  server_url: string;
  api_key_used: string;
  docker_run: string;
  systemd_unit: string;
  oc_apply: string;
  otel_collector_yaml: string;
  alertmanager_yaml: string;
}

export default function IntegrationsPage() {
  const [tab, setTab] = useState<"connectors" | "notifications" | "agents" | "keys">("connectors");
  const [connectors, setConnectors] = useState<ConnectorItem[]>([]);
  const [channels, setChannels] = useState<NotificationChannelRow[]>([]);
  const [apiKeys, setApiKeys] = useState<ApiKeyRow[]>([]);
  const [snippets, setSnippets] = useState<AgentSnippets | null>(null);

  // New notification channel form
  const [chName, setChName] = useState("");
  const [chType, setChType] = useState<"slack" | "teams" | "webhook">("slack");
  const [chUrl, setChUrl] = useState("");
  const [chSecret, setChSecret] = useState("");
  const [chMinSev, setChMinSev] = useState("high");

  // Connector create / edit form
  const [editingConnId, setEditingConnId] = useState<number | null>(null);
  const [connName, setConnName] = useState("");
  const [connType, setConnType] = useState<"prometheus" | "grafana" | "elk" | "loki" | "jaeger">("prometheus");
  const [connUrl, setConnUrl] = useState("http://prometheus:9090");
  const [connAuth, setConnAuth] = useState("none");
  const [connToken, setConnToken] = useState("");
  const [connEnabled, setConnEnabled] = useState(true);

  // New API Key form
  const [keyName, setKeyName] = useState("");
  const [createdRawKey, setCreatedRawKey] = useState<string | null>(null);
  const [snippetService, setSnippetService] = useState("prod-worker-01");
  const [snippetKey, setSnippetKey] = useState("nxrca_live_demo_ingest_key_2026");

  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const loadData = async () => {
    const [cList, kList, nList] = await Promise.all([
      apiFetch<ConnectorItem[]>("/connectors"),
      apiFetch<ApiKeyRow[]>("/auth/api-keys"),
      apiFetch<NotificationChannelRow[]>("/notifications"),
    ]);
    setConnectors(cList);
    setApiKeys(kList);
    setChannels(nList);
  };

  const loadSnippets = async (svc = snippetService, key = snippetKey) => {
    const origin = typeof window !== "undefined" ? window.location.origin : "http://localhost:8080";
    const res = await apiFetch<AgentSnippets>(
      `/agents/snippets?service_name=${encodeURIComponent(svc)}&api_key=${encodeURIComponent(key)}&server_url=${encodeURIComponent(origin)}`
    );
    setSnippets(res);
  };

  useEffect(() => {
    loadData();
    loadSnippets();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const copyText = (id: string, txt: string) => {
    navigator.clipboard.writeText(txt);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 1800);
  };

  const resetConnectorForm = () => {
    setEditingConnId(null);
    setConnName("");
    setConnType("prometheus");
    setConnUrl("http://prometheus:9090");
    setConnAuth("none");
    setConnToken("");
    setConnEnabled(true);
  };

  const handleStartEditConnector = (c: ConnectorItem) => {
    setEditingConnId(c.id);
    setConnName(c.name);
    setConnType(c.connector_type);
    setConnUrl(c.base_url);
    setConnAuth(c.auth_type || "none");
    setConnToken("");
    setConnEnabled(c.is_enabled);
  };

  const handleSaveConnector = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!connName.trim() || !connUrl.trim()) return;
    try {
      if (editingConnId !== null) {
        await apiFetch(`/connectors/${editingConnId}`, {
          method: "PUT",
          body: JSON.stringify({
            name: connName.trim(),
            base_url: connUrl.trim(),
            auth_type: connAuth,
            credentials_json: connToken ? { token: connToken } : undefined,
            is_enabled: connEnabled,
          }),
        });
        setActionMsg("Bağlayıcı ayarları güncellendi.");
      } else {
        await apiFetch("/connectors", {
          method: "POST",
          body: JSON.stringify({
            name: connName.trim(),
            connector_type: connType,
            base_url: connUrl.trim(),
            auth_type: connAuth,
            credentials_json: connToken ? { token: connToken } : {},
            is_enabled: connEnabled,
          }),
        });
        setActionMsg("Yeni bağlayıcı eklendi.");
      }
      resetConnectorForm();
      loadData();
    } catch (err: unknown) {
      setActionMsg(err instanceof Error ? err.message : "Bağlayıcı kaydedilemedi.");
    }
  };

  const handleTestConnector = async (id: number) => {
    setActionMsg("Bağlantı test ediliyor...");
    const res = await apiFetch<{ ok: boolean; message: string }>(`/connectors/${id}/test`, { method: "POST" });
    setActionMsg(res.message);
    loadData();
  };

  const handlePullConnector = async (id: number) => {
    setActionMsg("Veri çekiliyor...");
    const res = await apiFetch<{ ok: boolean; summary: string }>(`/connectors/${id}/pull`, { method: "POST" });
    setActionMsg(res.summary);
    loadData();
  };

  const handleDeleteConnector = async (id: number) => {
    await apiFetch(`/connectors/${id}`, { method: "DELETE" });
    setActionMsg("Bağlayıcı silindi.");
    loadData();
  };

  const handleCreateChannel = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chName.trim() || !chUrl.trim()) return;
    try {
      await apiFetch("/notifications", {
        method: "POST",
        body: JSON.stringify({
          name: chName.trim(),
          channel_type: chType,
          webhook_url: chUrl.trim(),
          signing_secret: chSecret.trim(),
          min_severity: chMinSev,
          is_enabled: true,
        }),
      });
      setChName("");
      setChUrl("");
      setChSecret("");
      setActionMsg("Yeni ChatOps / Webhook bildirim kanalı Fernet şifrelemesiyle kaydedildi.");
      loadData();
    } catch (err: unknown) {
      setActionMsg(err instanceof Error ? err.message : "Kanal eklenemedi.");
    }
  };

  const handleTestChannel = async (id: number) => {
    setActionMsg("Test bildirimi gönderiliyor...");
    const res = await apiFetch<{ ok: boolean; message: string }>(`/notifications/${id}/test`, { method: "POST" });
    setActionMsg(res.message);
    loadData();
  };

  const handleDeleteChannel = async (id: number) => {
    await apiFetch(`/notifications/${id}`, { method: "DELETE" });
    setActionMsg("Bildirim kanalı silindi.");
    loadData();
  };

  const handleCreateKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!keyName.trim()) return;
    try {
      const res = await apiFetch<{ raw_key: string }>("/auth/api-keys", {
        method: "POST",
        body: JSON.stringify({ name: keyName.trim() }),
      });
      setCreatedRawKey(res.raw_key);
      setSnippetKey(res.raw_key);
      setKeyName("");
      loadData();
      loadSnippets(snippetService, res.raw_key);
    } catch (err: unknown) {
      setActionMsg(
        err instanceof Error
          ? `API anahtarı oluşturmak için SRE/Admin oturumu gereklidir (${err.message}).`
          : "Anahtar oluşturulamadı."
      );
    }
  };

  const handleRevokeKey = async (id: number) => {
    try {
      await apiFetch(`/auth/api-keys/${id}`, { method: "DELETE" });
      setActionMsg("API anahtarı iptal edildi.");
      loadData();
    } catch (err: unknown) {
      setActionMsg(err instanceof Error ? err.message : "İptal başarısız.");
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-[18px] font-bold tracking-tight text-ink">Entegrasyonlar &amp; Agent Merkezi</h1>
          <p className="text-[12px] text-muted m-0">
            Prometheus, Grafana, ELK, Loki, Jaeger bağlayıcıları · Linux &amp; OpenShift (restricted-v2) Agent kurulum sihirbazı · API Anahtarları
          </p>
        </div>
        <div className="flex items-center gap-1.5">
          <button type="button" onClick={() => setTab("connectors")} className={tab === "connectors" ? "btn-primary" : "btn-secondary"}>
            Pull Bağlayıcılar ({connectors.length})
          </button>
          <button type="button" onClick={() => setTab("notifications")} className={tab === "notifications" ? "btn-primary" : "btn-secondary"}>
            <Bell className="w-3.5 h-3.5" />
            <span>ChatOps Bildirimleri ({channels.length})</span>
          </button>
          <button type="button" onClick={() => setTab("agents")} className={tab === "agents" ? "btn-primary" : "btn-secondary"}>
            <Terminal className="w-3.5 h-3.5" />
            <span>Agent &amp; OTel Kurulum Sihirbazı</span>
          </button>
          <button type="button" onClick={() => setTab("keys")} className={tab === "keys" ? "btn-primary" : "btn-secondary"}>
            <Key className="w-3.5 h-3.5" />
            <span>API Anahtarları ({apiKeys.length})</span>
          </button>
        </div>
      </div>

      {actionMsg && (
        <div className="panel p-2.5 text-[12px] bg-blue-600/10 border-blue-600/30 text-primary">
          {actionMsg}
        </div>
      )}

      {tab === "connectors" && (
        <div className="space-y-3">
          <div className="panel px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-[12px] bg-subtle/60">
            <div className="flex items-center gap-2 text-ink">
              <Info className="w-4 h-4 text-primary shrink-0" />
              <span>
                <strong>Yerel Prometheus</strong> yerleşik konteyner olarak doğrudan hazırdır. <strong>Grafana, Loki ve Jaeger</strong>&apos;ı da yerel ortamda canlı test etmek için{" "}
                <code className="inline-code-pill">docker compose --profile observability up -d</code> çalıştırın veya herhangi bir satırı <strong>Düzenle</strong> ile kendi sunucunuza bağlayın.
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          <div className="xl:col-span-8 panel overflow-x-auto">
            <div className="panel-header">
              <span className="text-[13px] font-semibold">Yapılandırılmış Gözlemlenebilirlik Bağlayıcıları</span>
              <button
                type="button"
                onClick={loadData}
                className="btn-secondary !py-1 !px-2"
                aria-label="Bağlayıcıları Yenile"
                title="Yenile"
              >
                <RefreshCw className="w-3.5 h-3.5" />
              </button>
            </div>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Bağlayıcı &amp; Hedef URL</th>
                  <th>Son Test Durumu</th>
                  <th className="text-right">İşlemler</th>
                </tr>
              </thead>
              <tbody>
                {connectors.map((c) => (
                  <tr key={c.id}>
                    <td className="max-w-[310px]">
                      <div className="flex items-center gap-1.5 flex-wrap">
                        <span className="font-semibold text-ink truncate">{c.name}</span>
                        <span className="font-mono-num text-[10px] uppercase px-1.5 py-0.5 bg-subtle border border-line rounded-sm text-muted shrink-0">
                          {c.connector_type}
                        </span>
                        <span
                          className={`font-mono-num text-[9.5px] uppercase px-1.5 py-0.5 rounded-sm border shrink-0 ${
                            c.is_enabled
                              ? "bg-green-700/10 text-healthy border-green-700/30 font-semibold"
                              : "bg-subtle text-muted border-line"
                          }`}
                        >
                          {c.is_enabled ? "AKTİF" : "ŞABLON"}
                        </span>
                      </div>
                      <div className="font-mono-num text-[11px] text-muted truncate mt-0.5" title={c.base_url}>
                        {c.base_url}
                      </div>
                    </td>
                    <td className="max-w-[215px]">
                      <div className="flex items-center gap-2 font-mono-num text-[11px]">
                        <span
                          className={
                            c.last_test_status === "ok"
                              ? "text-healthy font-semibold"
                              : c.last_test_status === "failed"
                              ? "text-critical font-semibold"
                              : "text-muted"
                          }
                        >
                          {(c.last_test_status || "untested").toUpperCase()}
                        </span>
                        {c.last_pulled_at && (
                          <span className="text-[10.5px] text-muted whitespace-nowrap">
                            · {formatRelativeTime(c.last_pulled_at)}
                          </span>
                        )}
                      </div>
                      {c.last_test_message && (
                        <div className="text-[10.5px] text-muted truncate mt-0.5" title={c.last_test_message}>
                          {c.last_test_message}
                        </div>
                      )}
                    </td>
                    <td className="text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => handleTestConnector(c.id)}
                          className="btn-secondary !py-1 !px-2 text-[11px]"
                        >
                          <Play className="w-3 h-3" />
                          <span>Test Et</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => handlePullConnector(c.id)}
                          className="btn-secondary !py-1 !px-2 text-[11px]"
                        >
                          <DownloadCloud className="w-3 h-3" />
                          <span>Veri Çek</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => handleStartEditConnector(c)}
                          className="btn-secondary !py-1 !px-1.5"
                          aria-label={`${c.name} bağlayıcısını düzenle`}
                          title="Düzenle"
                        >
                          <Pencil className="w-3 h-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteConnector(c.id)}
                          className="btn-secondary !py-1 !px-1.5 text-critical"
                          aria-label={`${c.name} bağlayıcısını sil`}
                          title="Bağlayıcıyı sil"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <form onSubmit={handleSaveConnector} className="xl:col-span-4 panel p-4 space-y-3 h-fit">
            <div className="flex items-center justify-between">
              <div className="text-[13px] font-semibold text-ink">
                {editingConnId !== null ? "Bağlayıcıyı Düzenle" : "Yeni Bağlayıcı Ekle"}
              </div>
              {editingConnId !== null && (
                <button type="button" onClick={resetConnectorForm} className="btn-secondary !py-0.5 !px-2 text-[11px]">
                  <X className="w-3 h-3" />
                  <span>İptal</span>
                </button>
              )}
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Bağlayıcı Adı</label>
              <input
                type="text"
                className="input-field"
                placeholder="Örn. Prod Prometheus"
                value={connName}
                onChange={(e) => setConnName(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Sistem Tipi</label>
              <select
                className="input-field"
                value={connType}
                disabled={editingConnId !== null}
                onChange={(e) => setConnType(e.target.value as ConnectorItem["connector_type"])}
              >
                <option value="prometheus">Prometheus (PromQL)</option>
                <option value="grafana">Grafana (Image Renderer Snapshot)</option>
                <option value="elk">ELK / OpenSearch (DSL)</option>
                <option value="loki">Loki (LogQL)</option>
                <option value="jaeger">Jaeger / Tempo (Span &amp; Topoloji)</option>
              </select>
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Sunucu URL</label>
              <input
                type="text"
                className="input-field font-mono-num"
                value={connUrl}
                onChange={(e) => setConnUrl(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Kimlik Doğrulama</label>
              <select className="input-field" value={connAuth} onChange={(e) => setConnAuth(e.target.value)}>
                <option value="none">Yok</option>
                <option value="bearer">Bearer / Service Account Token</option>
                <option value="api_key">API Key</option>
                <option value="basic">Basic Auth</option>
              </select>
            </div>
            {connAuth !== "none" && (
              <div>
                <label className="text-[11px] font-semibold text-muted block mb-1">
                  Token / Anahtar {editingConnId !== null ? "(değiştirmek için girin)" : ""}
                </label>
                <input
                  type="password"
                  className="input-field font-mono-num"
                  placeholder="••••••••"
                  value={connToken}
                  onChange={(e) => setConnToken(e.target.value)}
                />
              </div>
            )}
            <label className="inline-flex items-center gap-2 text-[12px] text-ink cursor-pointer">
              <input
                type="checkbox"
                checked={connEnabled}
                onChange={(e) => setConnEnabled(e.target.checked)}
              />
              <span>Arkaplan otomatik veri çekimi etkin (AKTİF)</span>
            </label>
            <button type="submit" className="btn-primary w-full justify-center">
              {editingConnId !== null ? <Save className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
              <span>{editingConnId !== null ? "Değişiklikleri Kaydet" : "Bağlayıcıyı Kaydet"}</span>
            </button>
          </form>
        </div>
        </div>
      )}

      {tab === "notifications" && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          <div className="xl:col-span-8 panel overflow-x-auto">
            <div className="panel-header">
              <span className="text-[13px] font-semibold">Çıkış Bildirim Kanalları (Slack / Microsoft Teams / İmzalı Webhook)</span>
              <span className="font-mono-num text-[11px] text-muted">URL &amp; Secret Fernet ile şifrelenir</span>
            </div>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Kanal / Tip</th>
                  <th>Maskeli Webhook URL</th>
                  <th>Min. Şiddet</th>
                  <th>Son Gönderim</th>
                  <th className="text-right">İşlemler</th>
                </tr>
              </thead>
              <tbody>
                {channels.map((ch) => (
                  <tr key={ch.id}>
                    <td>
                      <div className="font-semibold text-ink">{ch.name}</div>
                      <div className="font-mono-num text-[10.5px] uppercase text-muted">
                        {ch.channel_type} {ch.has_signing_secret ? "· HMAC-SHA256" : ""}
                      </div>
                    </td>
                    <td className="font-mono-num text-[11px] text-muted">{ch.webhook_url_masked}</td>
                    <td className="font-mono-num text-[11px] uppercase font-semibold">{ch.min_severity}</td>
                    <td>
                      <div className="font-mono-num text-[11px]">
                        <span className={ch.last_status === "ok" ? "text-healthy font-semibold" : ch.last_status === "failed" ? "text-critical font-semibold" : "text-muted"}>
                          {(ch.last_status || "untested").toUpperCase()}
                        </span>
                      </div>
                      {ch.last_message && (
                        <div className="text-[10.5px] text-muted max-w-[200px] truncate" title={ch.last_message}>
                          {ch.last_message}
                        </div>
                      )}
                    </td>
                    <td className="text-right whitespace-nowrap space-x-1.5">
                      <button type="button" onClick={() => handleTestChannel(ch.id)} className="btn-secondary !py-1 !px-2 text-[11px]">
                        <Send className="w-3 h-3" />
                        <span>Test Gönder</span>
                      </button>
                      <button type="button" onClick={() => handleDeleteChannel(ch.id)} className="btn-secondary !py-1 !px-1.5 text-critical">
                        <Trash2 className="w-3 h-3" />
                      </button>
                    </td>
                  </tr>
                ))}
                {channels.length === 0 && (
                  <tr>
                    <td colSpan={5} className="text-center py-6 text-muted">
                      Henüz tanımlı ChatOps veya Webhook bildirim kanalı yok.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>

          <form onSubmit={handleCreateChannel} className="xl:col-span-4 panel p-4 space-y-3 h-fit">
            <div className="text-[13px] font-semibold text-ink">Yeni Bildirim Kanalı Ekle</div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Kanal Adı</label>
              <input
                type="text"
                className="input-field"
                placeholder="Örn. SRE Kritik Slack Kanalı"
                value={chName}
                onChange={(e) => setChName(e.target.value)}
                required
              />
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-[11px] font-semibold text-muted block mb-1">Platform</label>
                <select className="input-field" value={chType} onChange={(e) => setChType(e.target.value as NotificationChannelRow["channel_type"])}>
                  <option value="slack">Slack (Block Kit)</option>
                  <option value="teams">Microsoft Teams</option>
                  <option value="webhook">Özel JSON Webhook</option>
                </select>
              </div>
              <div>
                <label className="text-[11px] font-semibold text-muted block mb-1">En Düşük Şiddet</label>
                <select className="input-field" value={chMinSev} onChange={(e) => setChMinSev(e.target.value)}>
                  <option value="critical">CRITICAL</option>
                  <option value="high">HIGH+</option>
                  <option value="medium">MEDIUM+</option>
                  <option value="low">ALL (LOW+)</option>
                </select>
              </div>
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Webhook URL</label>
              <input
                type="url"
                className="input-field font-mono-num"
                placeholder="https://hooks.slack.com/services/..."
                value={chUrl}
                onChange={(e) => setChUrl(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Opsiyonel HMAC-SHA256 İmza Anahtarı</label>
              <input
                type="password"
                className="input-field font-mono-num"
                placeholder="X-Nexus-Signature başlığı için"
                value={chSecret}
                onChange={(e) => setChSecret(e.target.value)}
              />
            </div>
            <button type="submit" className="btn-primary w-full justify-center">
              <Plus className="w-3.5 h-3.5" />
              <span>Kanalı Kaydet</span>
            </button>
          </form>
        </div>
      )}

      {tab === "agents" && snippets && (
        <div className="space-y-4">
          <div className="panel p-3.5 flex flex-wrap items-end gap-3">
            <div className="flex-1 min-w-[200px]">
              <label className="text-[11px] font-semibold text-muted block mb-1">Hedef Servis / Host Adı</label>
              <input
                type="text"
                className="input-field font-mono-num"
                value={snippetService}
                onChange={(e) => setSnippetService(e.target.value)}
              />
            </div>
            <div className="flex-1 min-w-[260px]">
              <label className="text-[11px] font-semibold text-muted block mb-1">Gömülecek Ingestion API Anahtarı</label>
              <input
                type="text"
                className="input-field font-mono-num"
                value={snippetKey}
                onChange={(e) => setSnippetKey(e.target.value)}
              />
            </div>
            <button type="button" onClick={() => loadSnippets(snippetService, snippetKey)} className="btn-primary">
              Komutları Güncelle
            </button>
          </div>

          {(
            [
              ["docker", "1. Linux Host Agent — Docker Run (cgroup v2 anon bellek + /proc + log)", snippets.docker_run],
              ["systemd", "2. Linux Host Agent — systemd Servis Birimi (/etc/systemd/system/nexus-agent.service)", snippets.systemd_unit],
              ["ocp", "3. OpenShift (restricted-v2 SCC) & Kubernetes DaemonSet Kurulumu", snippets.oc_apply],
              ["otel", "4. OpenTelemetry Collector Pipeline (OTLP/HTTP → /v1/traces, /v1/logs, /v1/metrics)", snippets.otel_collector_yaml],
              ["am", "5. Prometheus / OpenShift Alertmanager Webhook Yapılandırması", snippets.alertmanager_yaml],
            ] as const
          ).map(([id, heading, code]) => (
            <div key={id} className="panel">
              <div className="panel-header">
                <span className="text-[12.5px] font-semibold text-ink">{heading}</span>
                <button
                  type="button"
                  onClick={() => copyText(id, code)}
                  className="btn-secondary !py-1 !px-2 text-[11.5px]"
                >
                  {copiedId === id ? <Check className="w-3.5 h-3.5 text-healthy" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copiedId === id ? "Kopyalandı" : "Kopyala"}</span>
                </button>
              </div>
              <pre className="p-3.5 m-0 overflow-x-auto text-[11.5px] font-mono-num bg-canvas text-ink">
                {code}
              </pre>
            </div>
          ))}
        </div>
      )}

      {tab === "keys" && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          <div className="xl:col-span-8 panel overflow-x-auto">
            <div className="panel-header">
              <span className="text-[13px] font-semibold">Ingestion &amp; OTLP API Anahtarları</span>
            </div>
            <table className="data-table">
              <thead>
                <tr>
                  <th>Ad &amp; Önek</th>
                  <th>Kapsam</th>
                  <th>Durum</th>
                  <th>Son Kullanım</th>
                  <th className="text-right">İşlem</th>
                </tr>
              </thead>
              <tbody>
                {apiKeys.map((k) => (
                  <tr key={k.id}>
                    <td>
                      <div className="font-medium text-ink">{k.name}</div>
                      <div className="font-mono-num text-[11px] text-muted">{k.key_prefix}••••••••</div>
                    </td>
                    <td className="font-mono-num text-[11px] text-muted">{k.scopes}</td>
                    <td className="font-mono-num text-[11px] whitespace-nowrap">
                      <span className={k.is_active ? "text-healthy font-semibold" : "text-critical"}>
                        {k.is_active ? "AKTİF" : "İPTAL"}
                      </span>
                    </td>
                    <td className="font-mono-num text-[11px] text-muted whitespace-nowrap">{formatRelativeTime(k.last_used_at)}</td>
                    <td className="text-right whitespace-nowrap">
                      {k.is_active && (
                        <button
                          type="button"
                          onClick={() => handleRevokeKey(k.id)}
                          className="btn-secondary !py-1 !px-2 text-[11px] text-critical"
                        >
                          İptal Et
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <form onSubmit={handleCreateKey} className="xl:col-span-4 panel p-4 space-y-3 h-fit">
            <div className="text-[13px] font-semibold text-ink">Yeni API Anahtarı Üret</div>
            <p className="text-[11.5px] text-muted m-0">
              Yeni anahtar oluşturmak için SRE veya Admin rolüyle oturum açmış olmalısınız.
            </p>
            <input
              type="text"
              className="input-field"
              placeholder="Örn. OpenShift Prod Kümesi"
              value={keyName}
              onChange={(e) => setKeyName(e.target.value)}
              required
            />
            <button type="submit" className="btn-primary w-full justify-center">
              <Key className="w-3.5 h-3.5" />
              <span>Anahtar Oluştur</span>
            </button>
            {createdRawKey && (
              <div className="p-2.5 bg-green-700/10 border border-green-700/30 rounded-sm space-y-1.5">
                <div className="text-[11px] font-semibold text-healthy">
                  Yeni API Anahtarı (yalnızca bir kez gösterilir):
                </div>
                <div className="font-mono-num text-[11.5px] break-all text-ink">{createdRawKey}</div>
                <button
                  type="button"
                  onClick={() => copyText("rawkey", createdRawKey)}
                  className="btn-secondary !py-1 !px-2 text-[11px]"
                >
                  <Copy className="w-3 h-3" />
                  <span>Kopyala</span>
                </button>
              </div>
            )}
          </form>
        </div>
      )}
    </div>
  );
}
