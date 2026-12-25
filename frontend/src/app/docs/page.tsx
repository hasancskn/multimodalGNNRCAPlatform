"use client";

import React, { useMemo, useState } from "react";
import { Search } from "lucide-react";

const DOC_SECTIONS = [
  {
    id: "architecture",
    title: "1. Mimari ve İki Aşamalı KNA Hattı",
    content: `Nexus RCA Platformu, yüksek lisans tezindeki iki aşamalı + çevrimiçi tetiklemeli çok modlu kök neden analizi mimarisini kurumsal üretim düzeyinde uygular.

AŞAMA 0 — Çevrimiçi Anomali Tespiti (15sn Kayan Pencere):
- Gelen metrikler 15 saniyelik pencerelere ayrılır ve her servis için temel çizgiye (baseline) göre Sağlam Z-Skoru hesaplanır:
  z = (x - median) / (1.4826 * MAD + eps + 0.05 * |median|), [-100, 100] aralığına kırpılır.
- Servis çökmesi / Pod OOMKill tespiti için metric_missing_ratio ve Linux cgroup v2 anon bellek eğimi (page cache hariç, MB/dk) paralel izlenir.
- Eşik aşımı veya Alertmanager webhook'u geldiğinde otomatik Olay (Incident) kaydı açılır.

AŞAMA 1 — Drain3 Şablonlama + GNN Topoloji İzolasyonu:
- Ham loglar Drain3 (depth=4, sim_th=0.4, IP/UUID/sayı/hex maskeleme) ile yapılandırılmış şablonlara dönüştürülür.
- Seçilebilir öznitelik düzenleri: T (yalnızca telemetri), T+LC (log sayımı), T+LT (TF-IDF + TruncatedSVD — varsayılan), T+LE (Sentence-Transformers MiniLM / n-gram fallback).
- 2 katmanlı GAT (4 dikkat başlığı, ELU) + GCN + Sağlam Z-Skoru + Kişiselleştirilmiş PageRank skorları karşılaştırmalı üretilir ve Top-K (varsayılan Top-3) odak servis izole edilir.

AŞAMA 2 — 3 Kanallı Görsel Edinme + VLM Füzyonu:
- Kanal 1: Bağlı Grafana Image Renderer API üzerinden pano PNG yakalama.
- Kanal 2: Yerleşik 4 panelli yüksek kontrastlı Matplotlib sentetik pano üreticisi (1280x720 PNG).
- Kanal 3: Kullanıcının Workbench ekranından yüklediği veya Ctrl+V ile yapıştırdığı pano ekran görüntüleri.
- VLM katmanı OpenAI-uyumlu multimodal uç noktaya (Ollama/vLLM Qwen2-VL-7B, Phi-3.5-Vision + opsiyonel QLoRA) bağlanır; sunucu kapalıysa otomatik olarak Deterministik CV + İstatistiksel Fallback motoru kesintisiz Türkçe teşhis raporu ve runbook üretir.`,
  },
  {
    id: "ingestion",
    title: "2. Veri Alımı, OTLP ve Alertmanager API",
    content: `Platform hem Push (Agent/OTel/Webhook) hem Pull (Prometheus/Grafana/ELK/Loki/Jaeger) hem de Manuel Analiz destekler.

Üretim Veri Alım Uçları (X-API-Key başlığı zorunlu):
- POST /api/v1/ingest/logs      → JSON toplu log veya raw_text gönderimi (otomatik Drain3 ayrıştırma)
- POST /api/v1/ingest/metrics   → Servis metrikleri (p95_latency_ms, error_rate_5xx, cpu_cores, anon_memory_mb, db_pool_used, metric_missing_ratio)
- POST /api/v1/ingest/traces    → Servis çağrı span'ları (bağımlılık grafını canlı günceller)
- POST /api/v1/webhooks/alertmanager → Prometheus/Grafana/OpenShift Alertmanager alarmlarını anında tam KNA olayına çevirir

OpenTelemetry (OTLP/HTTP) Uçları:
- POST /v1/traces
- POST /v1/logs
- POST /v1/metrics

Örnek curl Testi:
curl -X POST http://localhost:8080/api/v1/ingest/logs \\
  -H "Content-Type: application/json" \\
  -H "X-API-Key: nxrca_live_demo_ingest_key_2026" \\
  -d '{"logs":[{"service_name":"order-service","level":"ERROR","message":"HikariPool-1 connection timeout after 30002ms"}]}'`,
  },
  {
    id: "agents",
    title: "3. Linux & OpenShift (OCP) Agent Kurulumu",
    content: `Repodaki agents/ dizini iki hazır dağıtım paketi sunar:

1) Linux Sunucu Agent (agents/linux-agent/):
- /proc/stat, /proc/meminfo, cgroup v2 /sys/fs/cgroup/memory.stat (özellikle 'anon' alanı — page cache hariç) ve belirtilen log dosyalarını okuyarak 15sn aralıklarla Nexus RCA API'ye batch gönderir.
- Docker veya systemd servisi (nexus-agent.service) olarak çalışır.

2) OpenShift & Kubernetes Agent (agents/openshift-k8s/):
- Red Hat OpenShift restricted-v2 SCC ilkelerine tam uyumludur:
  • runAsNonRoot: true
  • allowPrivilegeEscalation: false
  • readOnlyRootFilesystem: true
  • capabilities: drop: ["ALL"]
  • seccompProfile: RuntimeDefault
- Entegrasyonlar & Agent Merkezi (/integrations) sayfasından API anahtarınız gömülü kopyalanabilir 'oc apply -f' ve 'otel-collector.yaml' manifestlerini alabilirsiniz.`,
  },
  {
    id: "hitl",
    title: "4. Human-in-the-Loop GAT Eğitimi ve VLM GPU Profili",
    content: `Soğuk başlangıç (cold-start) ortamlarında platform denetimsiz hibrit skorlama (Sağlam Z-Skoru + metric_missing_ratio + ters yönlü topoloji atfı) ile hemen çalışır.

SRE Geri Bildirim Döngüsü:
1. Olay Savaş Odası (/incidents/[id]) üst çubuğunda gerçek kök neden servisini seçip "Kök Nedeni Onayla" düğmesine basın.
2. Model & Benchmark Merkezi (/models) sayfasında "Onaylı Olaylarla GAT Yeniden Eğit" düğmesine tıklayın.
3. PyTorch 2 katmanlı GAT (4 başlık, ELU) + GCN ağırlıkları onaylı olaylar üzerinde Adam optimizasyonu ile güncellenir ve /app/model_artifacts/gat_gcn_checkpoint.pt dosyasına kaydedilir.

Yerel GPU VLM (Ollama / Qwen2-VL-7B) Etkinleştirme:
- docker compose --profile gpu-vlm up -d
- docker exec -it nexus-rca-ollama ollama pull qwen2-vl:7b
- /models sayfasında "Harici VLM Etkin" kutusunu işaretleyip URL olarak http://ollama:11434/v1 ve model olarak qwen2-vl:7b değerini kaydedin.`,
  },
];

export default function DocsPage() {
  const [activeTab, setActiveTab] = useState(DOC_SECTIONS[0].id);
  const [search, setSearch] = useState("");

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return DOC_SECTIONS;
    return DOC_SECTIONS.filter(
      (s) => s.title.toLowerCase().includes(q) || s.content.toLowerCase().includes(q)
    );
  }, [search]);

  const current = filtered.find((s) => s.id === activeTab) || filtered[0];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-[18px] font-bold tracking-tight text-ink">Kurumsal Kullanım &amp; Entegrasyon Kılavuzu</h1>
          <p className="text-[12px] text-muted m-0">
            Platform mimarisi, matematiksel formüller, OTLP/Alertmanager entegrasyonu ve OpenShift dağıtım rehberi (ayrıca repoda docs/USER_MANUAL.md)
          </p>
        </div>
        <div className="relative w-full sm:w-[280px]">
          <Search className="w-3.5 h-3.5 text-muted absolute left-2.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            className="input-field pl-8"
            placeholder="Dokümantasyonda ara..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-3 panel p-2 space-y-1 h-fit">
          {filtered.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => setActiveTab(s.id)}
              className={`w-full text-left px-3 py-2 rounded-sm text-[12.5px] font-medium ${
                current?.id === s.id
                  ? "bg-primary/10 text-primary border-l-2 border-primary"
                  : "text-muted hover:text-ink hover:bg-subtle"
              }`}
            >
              {s.title}
            </button>
          ))}
        </div>

        <div className="lg:col-span-9 panel p-5">
          {current ? (
            <div className="space-y-3">
              <h2 className="text-[15.5px] font-bold text-ink border-b border-line pb-2">{current.title}</h2>
              <pre className="whitespace-pre-wrap font-sans text-[13px] leading-relaxed text-ink m-0">
                {current.content}
              </pre>
            </div>
          ) : (
            <div className="text-muted text-[12.5px]">Aramanızla eşleşen dokümantasyon bölümü bulunamadı.</div>
          )}
        </div>
      </div>
    </div>
  );
}
