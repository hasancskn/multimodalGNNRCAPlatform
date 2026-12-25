"use client";

import React, { useEffect, useRef, useState } from "react";
import * as echarts from "echarts";
import { BarChart3, Cpu, Download, History, Play, RotateCcw, Save, Wifi } from "lucide-react";
import { apiFetch, formatRelativeTime } from "@/lib/api";
import { ModelConfigResponse } from "@/lib/types";
import { useTheme } from "@/lib/theme";

interface TrainingRunRow {
  id: number;
  started_at: string;
  finished_at: string | null;
  status: string;
  feature_mode: string;
  samples_used: number;
  epochs: number;
  final_loss: number;
  top1_accuracy: number;
  top3_accuracy: number;
  mrr: number;
  notes: string;
}

interface CheckpointRow {
  filename: string;
  version_name: string;
  created_at: string;
  feature_mode: string;
  architecture: string;
  samples_used: number;
  cv_top1: number;
  is_active: boolean;
}

export default function ModelsPage() {
  const { theme } = useTheme();
  const isDark = theme === "dark";
  const chartRef = useRef<HTMLDivElement | null>(null);

  const [cfg, setCfg] = useState<ModelConfigResponse | null>(null);
  const [runs, setRuns] = useState<TrainingRunRow[]>([]);
  const [checkpoints, setCheckpoints] = useState<CheckpointRow[]>([]);
  const [vlmApiKeyInput, setVlmApiKeyInput] = useState("");
  const [saving, setSaving] = useState(false);
  const [training, setTraining] = useState(false);
  const [benchmarking, setBenchmarking] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const load = async () => {
    const [c, r, ck] = await Promise.all([
      apiFetch<ModelConfigResponse>("/models/config"),
      apiFetch<TrainingRunRow[]>("/models/training-runs"),
      apiFetch<{ checkpoints: CheckpointRow[] }>("/models/checkpoints"),
    ]);
    setCfg(c);
    setRuns(r);
    setCheckpoints(ck.checkpoints || []);
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    const bench = cfg?.metrics?.benchmark || [];
    if (!chartRef.current || bench.length === 0) return;
    const chart = echarts.init(chartRef.current);
    chart.setOption({
      animation: false,
      backgroundColor: "transparent",
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        backgroundColor: isDark ? "#161B22" : "#FFFFFF",
        borderColor: isDark ? "#262C36" : "#DDE1E6",
        textStyle: { color: isDark ? "#E6EDF3" : "#111827", fontSize: 11, fontFamily: "'JetBrains Mono', monospace" },
      },
      legend: {
        top: 0,
        textStyle: { color: isDark ? "#8B949E" : "#4B5563", fontSize: 11 },
      },
      grid: { left: 48, right: 20, top: 36, bottom: 32 },
      xAxis: {
        type: "category",
        data: bench.map((b) => b.method),
        axisLabel: { color: isDark ? "#E6EDF3" : "#111827", fontSize: 11, fontFamily: "'JetBrains Mono', monospace" },
      },
      yAxis: {
        type: "value",
        max: 100,
        name: "%",
        splitLine: { lineStyle: { color: isDark ? "#262C36" : "#E5E7EB", type: "dashed" } },
        axisLabel: { color: isDark ? "#8B949E" : "#4B5563", fontSize: 10.5 },
      },
      series: [
        {
          name: "Top-1 (%)",
          type: "bar",
          data: bench.map((b) => Number((b.top1 * 100).toFixed(1))),
          itemStyle: { color: "#1D4ED8" },
          barMaxWidth: 22,
        },
        {
          name: "Top-3 (%)",
          type: "bar",
          data: bench.map((b) => Number((b.top3 * 100).toFixed(1))),
          itemStyle: { color: "#15803D" },
          barMaxWidth: 22,
        },
        {
          name: "MRR (×100)",
          type: "bar",
          data: bench.map((b) => Number((b.mrr * 100).toFixed(1))),
          itemStyle: { color: "#D97706" },
          barMaxWidth: 22,
        },
        {
          name: "Token Tasarrufu (%)",
          type: "line",
          data: bench.map((b) => b.token_savings_pct),
          lineStyle: { color: "#DC2626", width: 2 },
          itemStyle: { color: "#DC2626" },
        },
      ],
    });
    const onResize = () => chart.resize();
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("resize", onResize);
      chart.dispose();
    };
  }, [cfg, isDark]);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!cfg) return;
    setSaving(true);
    setMessage(null);
    try {
      const payload: Record<string, unknown> = {
        active_feature_mode: cfg.active_feature_mode,
        gat_heads: cfg.gat_heads,
        gat_hidden_dim: cfg.gat_hidden_dim,
        z_threshold: cfg.z_threshold,
        window_seconds: cfg.window_seconds,
        top_k: cfg.top_k,
        vlm_enabled: cfg.vlm_enabled,
        vlm_base_url: cfg.vlm_base_url,
        vlm_model_name: cfg.vlm_model_name,
        vlm_qlora_adapter: cfg.vlm_qlora_adapter,
      };
      if (vlmApiKeyInput.trim()) {
        payload.vlm_api_key = vlmApiKeyInput.trim();
      }
      const updated = await apiFetch<ModelConfigResponse>("/models/config", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      setCfg(updated);
      setVlmApiKeyInput("");
      setMessage("Model ve VLM sağlayıcı yapılandırması Fernet şifrelemesiyle kaydedildi.");
    } catch (err: unknown) {
      setMessage(err instanceof Error ? err.message : "Ayarlar kaydedilemedi.");
    } finally {
      setSaving(false);
    }
  };

  const handleTrain = async () => {
    setTraining(true);
    setMessage(null);
    try {
      const res = await apiFetch<{
        status: string;
        samples_used: number;
        final_loss: number;
        top1_accuracy: number;
        cv_top1_accuracy?: number;
        checkpoint_name?: string;
        notes: string;
      }>("/models/train?epochs=45", { method: "POST" });
      setMessage(
        `GATv2 + GCN Eğitimi (${res.status}): ${res.samples_used} olay · Kayıp=${res.final_loss} · LOOCV Top-1=%${(
          (res.cv_top1_accuracy ?? res.top1_accuracy) * 100
        ).toFixed(1)} · Checkpoint: ${res.checkpoint_name || "-"}`
      );
      await load();
    } catch (err: unknown) {
      setMessage(err instanceof Error ? err.message : "Eğitim başlatılamadı.");
    } finally {
      setTraining(false);
    }
  };

  const handleRunBenchmark = async () => {
    setBenchmarking(true);
    setMessage(null);
    try {
      const res = await apiFetch<{ cases_evaluated: number }>("/models/benchmark/run", { method: "POST" });
      setMessage(`Canlı ablasyon benchmarkı tamamlandı (${res.cases_evaluated} vaka üzerinde GATv2, GCN, Z-Skoru, PageRank değerlendirildi).`);
      await load();
    } catch (err: unknown) {
      setMessage(err instanceof Error ? err.message : "Benchmark çalıştırılamadı.");
    } finally {
      setBenchmarking(false);
    }
  };

  const handleActivateCheckpoint = async (filename: string) => {
    setMessage(null);
    try {
      await apiFetch(`/models/checkpoints/${encodeURIComponent(filename)}/activate`, { method: "POST" });
      setMessage(`Checkpoint geri yüklendi ve aktif edildi: ${filename}`);
      await load();
    } catch (err: unknown) {
      setMessage(err instanceof Error ? err.message : "Rollback başarısız.");
    }
  };

  const handleTestVlm = async () => {
    setMessage("VLM uç noktası test ediliyor...");
    const res = await apiFetch<{ ok: boolean; message: string }>("/models/test-vlm", { method: "POST" });
    setMessage(res.message);
  };

  if (!cfg) {
    return <div className="panel p-6 text-muted">Model yapılandırması yükleniyor...</div>;
  }

  const benchmarkRows = cfg.metrics?.benchmark || [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-[18px] font-bold tracking-tight text-ink">Model &amp; Benchmark Merkezi</h1>
          <p className="text-[12px] text-muted m-0">
            Kenar öznitelikli GATv2 + GCN, LOOCV yeniden eğitimi, checkpoint rollback, canlı ablasyon ve LaTeX/CSV dışa aktarım
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={handleRunBenchmark} disabled={benchmarking} className="btn-secondary">
            <BarChart3 className="w-3.5 h-3.5" />
            <span>{benchmarking ? "Ablasyon Çalışıyor..." : "Canlı Ablasyon Çalıştır"}</span>
          </button>
          <button type="button" onClick={handleTrain} disabled={training} className="btn-primary">
            <Play className="w-3.5 h-3.5" />
            <span>{training ? "GATv2 + GCN Eğitiliyor..." : "Onaylı Olaylarla GATv2 Yeniden Eğit"}</span>
          </button>
        </div>
      </div>

      {message && (
        <div className="panel p-2.5 text-[12px] bg-blue-600/10 border-blue-600/30 text-primary">
          {message}
        </div>
      )}

      {/* Config Form Grid */}
      <form onSubmit={handleSave} className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="xl:col-span-6 panel p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2">
            <div className="flex items-center gap-2 min-w-0">
              <Cpu className="w-4 h-4 text-primary shrink-0" />
              <h2 className="text-[13px] font-semibold text-ink whitespace-nowrap">
                Aşama 0 &amp; 1 — CUSUM + GATv2 Ayarları
              </h2>
            </div>
            <span
              className="font-mono-num text-[10.5px] px-2 py-0.5 bg-subtle border border-line rounded-sm text-muted whitespace-nowrap shrink-0 max-w-[230px] truncate"
              title={cfg.active_checkpoint_name || "cold_start"}
            >
              {cfg.active_checkpoint_name || (cfg.trained_checkpoint_active ? "EĞİTİLMİŞ" : "cold_start")}
            </span>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Öznitelik Düzeni</label>
              <select
                className="input-field font-mono-num h-[34px]"
                value={cfg.active_feature_mode}
                onChange={(e) => setCfg({ ...cfg, active_feature_mode: e.target.value })}
              >
                <option value="T">T — Yalnızca Telemetri</option>
                <option value="T+LC">T+LC — Log Sayımı</option>
                <option value="T+LT">T+LT — Drain3 TF-IDF+SVD</option>
                <option value="T+LE">T+LE — Embedding / SVD</option>
              </select>
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">GATv2 Dikkat Başlığı (Heads)</label>
              <input
                type="number"
                min={1}
                max={8}
                className="input-field font-mono-num"
                value={cfg.gat_heads}
                onChange={(e) => setCfg({ ...cfg, gat_heads: Number(e.target.value) })}
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Sağlam Z-Skoru Eşiği</label>
              <input
                type="number"
                step="0.1"
                className="input-field font-mono-num"
                value={cfg.z_threshold}
                onChange={(e) => setCfg({ ...cfg, z_threshold: Number(e.target.value) })}
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Kayan Pencere (sn)</label>
              <input
                type="number"
                className="input-field font-mono-num"
                value={cfg.window_seconds}
                onChange={(e) => setCfg({ ...cfg, window_seconds: Number(e.target.value) })}
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Top-K Şüpheli İzolasyonu</label>
              <input
                type="number"
                min={1}
                max={10}
                className="input-field font-mono-num"
                value={cfg.top_k}
                onChange={(e) => setCfg({ ...cfg, top_k: Number(e.target.value) })}
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">GATv2 Gizli Boyut</label>
              <input
                type="number"
                min={8}
                max={128}
                className="input-field font-mono-num"
                value={cfg.gat_hidden_dim}
                onChange={(e) => setCfg({ ...cfg, gat_hidden_dim: Number(e.target.value) })}
              />
            </div>
          </div>
        </div>

        <div className="xl:col-span-6 panel p-4 space-y-3">
          <div className="flex items-center justify-between border-b border-line pb-2">
            <h2 className="text-[13px] font-semibold text-ink">Aşama 2 — Pluggable VLM Sağlayıcı (PII Redaksiyonlu)</h2>
            <label className="inline-flex items-center gap-1.5 text-[12px] font-medium cursor-pointer">
              <input
                type="checkbox"
                checked={cfg.vlm_enabled}
                onChange={(e) => setCfg({ ...cfg, vlm_enabled: e.target.checked })}
              />
              <span>Harici VLM Etkin</span>
            </label>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="col-span-2">
              <label className="text-[11px] font-semibold text-muted block mb-1">VLM API Base URL (Ollama / vLLM / Kurumsal Gateway)</label>
              <input
                type="text"
                className="input-field font-mono-num"
                value={cfg.vlm_base_url}
                onChange={(e) => setCfg({ ...cfg, vlm_base_url: e.target.value })}
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Model Adı</label>
              <input
                type="text"
                className="input-field font-mono-num"
                placeholder="qwen2-vl:7b / phi3.5-vision"
                value={cfg.vlm_model_name}
                onChange={(e) => setCfg({ ...cfg, vlm_model_name: e.target.value })}
              />
            </div>
            <div>
              <label className="text-[11px] font-semibold text-muted block mb-1">Opsiyonel QLoRA Adaptör Yolu</label>
              <input
                type="text"
                className="input-field font-mono-num"
                placeholder="/adapters/nexus-rca-qlora-v1"
                value={cfg.vlm_qlora_adapter}
                onChange={(e) => setCfg({ ...cfg, vlm_qlora_adapter: e.target.value })}
              />
            </div>
            <div className="col-span-2">
              <label className="text-[11px] font-semibold text-muted block mb-1">
                API Anahtarı {cfg.vlm_api_key_set ? "(Fernet şifreli kayıtlı — değiştirmek için yeni değer girin)" : ""}
              </label>
              <input
                type="password"
                className="input-field font-mono-num"
                placeholder="••••••••"
                value={vlmApiKeyInput}
                onChange={(e) => setVlmApiKeyInput(e.target.value)}
              />
            </div>
          </div>

          <div className="flex items-center justify-between pt-2">
            <button type="button" onClick={handleTestVlm} className="btn-secondary">
              <Wifi className="w-3.5 h-3.5" />
              <span>VLM Bağlantısını Test Et</span>
            </button>
            <button type="submit" disabled={saving} className="btn-primary">
              <Save className="w-3.5 h-3.5" />
              <span>{saving ? "Kaydediliyor..." : "Ayarları Kaydet"}</span>
            </button>
          </div>
        </div>
      </form>

      {/* Academic Benchmark Chart + Publication Export */}
      <div className="panel">
        <div className="panel-header flex-wrap">
          <div>
            <h2 className="text-[13.5px] font-semibold text-ink">
              Akademik Benchmark &amp; Canlı Ablasyon Karşılaştırması
            </h2>
            <span className="text-[11px] text-muted font-mono-num">
              {cfg.metrics?.cases_evaluated
                ? `Son canlı koşum: ${cfg.metrics.cases_evaluated} vaka · ${formatRelativeTime(cfg.metrics.last_benchmark_at)}`
                : "Canlı değerlendirme için yukarıdaki 'Canlı Ablasyon Çalıştır' düğmesini kullanın"}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <a
              href="/api/v1/models/benchmark/export?fmt=latex"
              download="nexus-rca-ablation-benchmark.tex"
              className="btn-secondary !py-1 !px-2.5 text-[11.5px]"
            >
              <Download className="w-3.5 h-3.5" />
              <span>LaTeX (.tex)</span>
            </a>
            <a
              href="/api/v1/models/benchmark/export?fmt=csv"
              download="nexus-rca-ablation-benchmark.csv"
              className="btn-secondary !py-1 !px-2.5 text-[11.5px]"
            >
              <Download className="w-3.5 h-3.5" />
              <span>CSV İndir</span>
            </a>
          </div>
        </div>

        <div className="p-4 space-y-4">
          <div ref={chartRef} className="w-full h-[270px]" />

          <div className="overflow-x-auto border border-line rounded-sm">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Yöntem</th>
                  <th className="text-right">Top-1 (%)</th>
                  <th className="text-right">Top-3 (%)</th>
                  <th className="text-right">MRR</th>
                  <th className="text-right">Token Tasarrufu (%)</th>
                  <th className="text-right">Ort. Çıkarım (ms)</th>
                </tr>
              </thead>
              <tbody>
                {benchmarkRows.map((b, i) => (
                  <tr key={`${b.method}-${i}`}>
                    <td className="font-mono-num font-semibold">{b.method}</td>
                    <td className="font-mono-num text-right text-primary font-semibold">%{(b.top1 * 100).toFixed(1)}</td>
                    <td className="font-mono-num text-right text-healthy">%{(b.top3 * 100).toFixed(1)}</td>
                    <td className="font-mono-num text-right">{b.mrr.toFixed(3)}</td>
                    <td className="font-mono-num text-right">%{b.token_savings_pct}</td>
                    <td className="font-mono-num text-right text-muted">{b.avg_latency_ms ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Checkpoint Versioning & Training History — Full-Width Stacked for Zero Clipping */}
      <div className="space-y-4">
        <div className="panel overflow-x-auto">
          <div className="panel-header">
            <div className="flex items-center gap-2">
              <History className="w-4 h-4 text-primary" />
              <span className="text-[13px] font-semibold">Model Checkpoint Sürümleri (Rollback)</span>
            </div>
            <span className="font-mono-num text-[11px] text-muted">
              Toplam {checkpoints.length} sürüm
            </span>
          </div>
          <table className="data-table">
            <thead>
              <tr>
                <th>Checkpoint Dosyası</th>
                <th>Mimari</th>
                <th>Öznitelik Modu</th>
                <th className="text-right">Örnek</th>
                <th className="text-right">LOOCV Top-1</th>
                <th className="text-right">Durum / İşlem</th>
              </tr>
            </thead>
            <tbody>
              {checkpoints.map((ck) => (
                <tr key={ck.filename}>
                  <td className="font-mono-num text-[11.5px] font-semibold whitespace-nowrap">{ck.filename}</td>
                  <td className="text-[12px] text-muted whitespace-nowrap">{ck.architecture}</td>
                  <td className="font-mono-num text-[11.5px] whitespace-nowrap">{ck.feature_mode}</td>
                  <td className="font-mono-num text-right">{ck.samples_used}</td>
                  <td className="font-mono-num text-right font-semibold text-primary">%{(ck.cv_top1 * 100).toFixed(1)}</td>
                  <td className="text-right whitespace-nowrap">
                    {ck.is_active ? (
                      <span className="px-2 py-0.5 text-[10.5px] font-mono-num font-semibold bg-green-700/10 text-healthy border border-green-700/30 rounded-sm">
                        AKTİF
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => handleActivateCheckpoint(ck.filename)}
                        className="btn-secondary !py-1 !px-2 text-[11px]"
                      >
                        <RotateCcw className="w-3 h-3" />
                        <span>Geri Yükle</span>
                      </button>
                    )}
                  </td>
                </tr>
              ))}
              {checkpoints.length === 0 && (
                <tr>
                  <td colSpan={6} className="text-center py-6 text-muted text-[12px]">
                    Henüz sürüm checkpoint'i yok; ilk eğitimde otomatik oluşturulur.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        <div className="panel overflow-x-auto">
          <div className="panel-header">
            <span className="text-[13px] font-semibold">Human-in-the-Loop GATv2 + GCN Eğitim Geçmişi</span>
          </div>
          <table className="data-table">
            <thead>
              <tr>
                <th>Run</th>
                <th>Başlangıç</th>
                <th>Mod</th>
                <th className="text-right">Örnek</th>
                <th className="text-right">Kayıp</th>
                <th className="text-right">Top-1</th>
                <th className="text-right">Top-3</th>
                <th className="text-right">MRR</th>
                <th>Notlar</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id}>
                  <td className="font-mono-num font-semibold whitespace-nowrap">#{r.id}</td>
                  <td className="font-mono-num text-[11px] text-muted whitespace-nowrap">{formatRelativeTime(r.started_at)}</td>
                  <td className="font-mono-num whitespace-nowrap">{r.feature_mode}</td>
                  <td className="font-mono-num text-right">{r.samples_used}</td>
                  <td className="font-mono-num text-right">{r.final_loss.toFixed(4)}</td>
                  <td className="font-mono-num text-right font-semibold text-primary">%{(r.top1_accuracy * 100).toFixed(1)}</td>
                  <td className="font-mono-num text-right text-healthy">%{(r.top3_accuracy * 100).toFixed(1)}</td>
                  <td className="font-mono-num text-right">{r.mrr.toFixed(3)}</td>
                  <td className="text-[11.5px] text-muted">{r.notes}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
