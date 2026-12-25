"use client";

import React, { useMemo, useState } from "react";
import { Check, Copy, Search } from "lucide-react";

interface DocBlock {
  heading: string;
  paragraphs?: string[];
  bullets?: string[];
  code?: string;
}

interface DocSection {
  id: string;
  title: string;
  subtitle: string;
  blocks: DocBlock[];
}

const DOC_SECTIONS: DocSection[] = [
  {
    id: "architecture",
    title: "1. Mimari ve İki Aşamalı KNA Hattı",
    subtitle: "Çevrimiçi anomali tespiti, Drain3 şablonlama, Kenar Öznitelikli GATv2 + GCN ve 3 kanallı VLM füzyonu",
    blocks: [
      {
        heading: "Aşama 0 — Çevrimiçi Anomali Tespiti (15sn Kayan Pencere)",
        paragraphs: [
          "Gelen telemetri Redis kayan pencere tamponunda 15 saniyelik dilimlere bölünür ve her servis için temel çizgiye (baseline) göre Sağlam Z-Skoru ile iki yönlü CUSUM değişim noktası hesaplanır.",
        ],
        code: "z = clip((x - median) / (1.4826 * MAD + eps + 0.05 * |median|), -100, 100)",
        bullets: [
          "metric_missing_ratio >= 0.45 eşiği ile süreç çökmesi / Pod OOMKilled durumları yakalanır.",
          "Linux cgroup v2 memory.stat anon bellek eğimi (MB/dk, page cache hariç) ile bellek sızıntıları izlenir.",
          "Eşik aşımı veya Alertmanager webhook'u geldiğinde Redis dağıtık cooldown kilidi altında otomatik Olay (Incident) açılır ve SSE üzerinden canlı yayınlanır.",
        ],
      },
      {
        heading: "Aşama 1 — Drain3 Log Şablonlama ve GATv2 Topoloji İzolasyonu",
        bullets: [
          "Ham loglar Drain3 (depth=4, sim_th=0.4, IP/UUID/HEX/sayı maskeleme, disk kalıcılığı) ile yapılandırılmış şablonlara ayrılır.",
          "Öznitelik düzenleri: T (yalnızca telemetri), T+LC (log sayımı), T+LT (TF-IDF + TruncatedSVD — varsayılan), T+LE (embedding).",
          "2 katmanlı Kenar Öznitelikli GATv2 (4 dikkat başlığı, ELU) + GCN + Sağlam Z-Skoru + Kişiselleştirilmiş PageRank skorları karşılaştırmalı üretilir ve Top-K odak servis izole edilir.",
        ],
      },
      {
        heading: "Aşama 2 — 3 Kanallı Görsel Edinme + Pluggable VLM Katmanı",
        bullets: [
          "Kanal 1: Bağlı Grafana Image Renderer API üzerinden otomatik pano PNG yakalama.",
          "Kanal 2: Yerleşik 4 panelli yüksek kontrastlı Matplotlib sentetik gözlemlenebilirlik panosu (1280×720 PNG).",
          "Kanal 3: Workbench üzerinden yüklenen veya Ctrl+V ile yapıştırılan pano ekran görüntüleri.",
          "VLM katmanı harici API'ye göndermeden önce PII/token/parola redaksiyonu uygular; VLM sunucusu kapalıysa Deterministik CV + Kural Tabanlı Fallback kesintisiz Türkçe rapor ve runbook üretir.",
        ],
      },
    ],
  },
  {
    id: "ingestion",
    title: "2. Veri Alımı, OTLP Protobuf ve Alertmanager",
    subtitle: "Push API, standart OpenTelemetry (Protobuf/JSON + gzip) ve Alertmanager webhook uç noktaları",
    blocks: [
      {
        heading: "Üretim Veri Alım Uçları (X-API-Key Gerekli)",
        bullets: [
          "POST /api/v1/ingest/logs — JSON toplu log veya ham metin kabulü (otomatik Drain3 ayrıştırma).",
          "POST /api/v1/ingest/metrics — Altın sinyaller + cgroup v2 anon bellek + DB havuzu kabulü ve Aşama 0 tetikleme.",
          "POST /api/v1/ingest/traces — Servis çağrı span'larından canlı bağımlılık grafı güncelleme.",
          "POST /api/v1/webhooks/alertmanager — Prometheus/Grafana/OpenShift alarmlarından anında KNA olayı başlatma.",
        ],
      },
      {
        heading: "OpenTelemetry (OTLP/HTTP — application/x-protobuf & application/json)",
        bullets: [
          "POST /v1/traces · POST /v1/logs · POST /v1/metrics (gzip sıkıştırmalı ikili Protobuf destekli).",
          "Platform öz-gözlemlenebilirlik metrikleri: GET /api/v1/metrics/prometheus",
        ],
        code: `curl -X POST http://localhost:8080/api/v1/ingest/logs \\
  -H "Content-Type: application/json" \\
  -H "X-API-Key: nxrca_live_demo_ingest_key_2026" \\
  -d '{"logs":[{"service_name":"order-service","level":"ERROR","message":"HikariPool-1 connection timeout after 30002ms"}]}'`,
      },
    ],
  },
  {
    id: "agents",
    title: "3. Linux & OpenShift (OCP) Agent Kurulumu",
    subtitle: "cgroup v2 anon bellek toplayıcısı ve restricted-v2 SCC uyumlu Kubernetes/OpenShift DaemonSet",
    blocks: [
      {
        heading: "Linux Sunucu Agent (agents/linux-agent/)",
        bullets: [
          "/proc/stat, /proc/meminfo, cgroup v2 /sys/fs/cgroup/memory.stat (anon bellek) ve belirtilen log dosyalarını 15sn aralıklarla gönderir.",
          "Docker konteyneri veya systemd servisi (nexus-agent.service) olarak çalışır.",
        ],
      },
      {
        heading: "OpenShift restricted-v2 SCC & Kubernetes DaemonSet (agents/openshift-k8s/)",
        bullets: [
          "runAsNonRoot: true, allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities.drop: [ALL], seccompProfile: RuntimeDefault.",
          "API anahtarınız gömülü kopyalanabilir kurulum komutları için Entegrasyon & Agent Merkezi (/integrations) sayfasını kullanın.",
        ],
        code: `oc new-project nexus-observability
oc create secret generic nexus-rca-auth \\
  --from-literal=endpoint='http://<NEXUS_HOST>:8080' \\
  --from-literal=api-key='nxrca_live_demo_ingest_key_2026'
oc apply -f agents/openshift-k8s/ocp-daemonset.yaml`,
      },
    ],
  },
  {
    id: "hitl",
    title: "4. Human-in-the-Loop GATv2 Eğitimi, Güvenlik & GPU VLM",
    subtitle: "LOOCV doğrulama, checkpoint rollback, Fernet şifreleme, sıkı RBAC ve Ollama GPU profili",
    blocks: [
      {
        heading: "SRE Geri Bildirimi, LOOCV ve Checkpoint Rollback",
        bullets: [
          "Olay Savaş Odası (/incidents/[id]) üst çubuğundan gerçek kök neden servisini seçip 'Kök Nedeni Onayla' düğmesine basın.",
          "Model & Benchmark Merkezi (/models) üzerinden GATv2 + GCN modelini yeniden eğitin; Leave-One-Out (LOOCV) metrikleri hesaplanır ve sürüm checkpoint'i (.pt) kaydedilir.",
          "İstediğiniz zaman önceki bir checkpoint sürümüne tek tıkla geri dönebilir ve canlı ablasyon sonuçlarını LaTeX (.tex) veya CSV olarak dışa aktarabilirsiniz.",
        ],
      },
      {
        heading: "Yerel GPU VLM (Ollama / Qwen2-VL-7B) ve Güvenlik Sertleştirme",
        bullets: [
          "Üretim ortamlarında .env dosyasında STRICT_RBAC=true, ENCRYPTION_MASTER_KEY ve OUTBOUND_TLS_VERIFY=true ayarlayın.",
          "ChatOps uyarıları (Slack, Teams, HMAC-SHA256 imzalı Webhook) /integrations altındaki ChatOps sekmesinden tanımlanır.",
        ],
        code: `docker compose --profile gpu-vlm up -d
docker exec -it nexus-rca-ollama ollama pull qwen2-vl:7b`,
      },
    ],
  },
];

export default function DocsPage() {
  const [activeTab, setActiveTab] = useState(DOC_SECTIONS[0].id);
  const [search, setSearch] = useState("");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return DOC_SECTIONS;
    return DOC_SECTIONS.filter((s) => {
      const hay = `${s.title} ${s.subtitle} ${s.blocks.map((b) => `${b.heading} ${(b.paragraphs || []).join(" ")} ${(b.bullets || []).join(" ")} ${b.code || ""}`).join(" ")}`.toLowerCase();
      return hay.includes(q);
    });
  }, [search]);

  const current = filtered.find((s) => s.id === activeTab) || filtered[0];

  const handleCopy = (key: string, text: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 1600);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-[18px] font-bold tracking-tight text-ink">Kurumsal Kullanım &amp; Entegrasyon Kılavuzu</h1>
          <p className="text-[12px] text-muted m-0">
            Platform mimarisi, matematiksel formüller, OTLP Protobuf/Alertmanager entegrasyonu ve OpenShift dağıtım rehberi
          </p>
        </div>
        <div className="relative w-full sm:w-[290px]">
          <Search className="w-3.5 h-3.5 text-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="text"
            className="input-field input-search"
            placeholder="Dokümantasyonda ara..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <div className="lg:col-span-3 panel p-2 space-y-1">
          {filtered.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => setActiveTab(s.id)}
              className={`w-full text-left px-3 py-2 rounded-sm text-[12.5px] font-medium transition-colors ${
                current?.id === s.id
                  ? "bg-primary/10 text-primary border-l-2 border-primary"
                  : "text-muted hover:text-ink hover:bg-subtle border-l-2 border-transparent"
              }`}
            >
              {s.title}
            </button>
          ))}
        </div>

        <div className="lg:col-span-9 panel p-5 space-y-5">
          {current ? (
            <>
              <div className="border-b border-line pb-3">
                <h2 className="text-[16px] font-bold text-ink">{current.title}</h2>
                <p className="text-[12px] text-muted mt-1 mb-0">{current.subtitle}</p>
              </div>

              <div className="space-y-5">
                {current.blocks.map((b, idx) => (
                  <div key={idx} className="space-y-2">
                    <h3 className="text-[13.5px] font-semibold text-ink">{b.heading}</h3>
                    {b.paragraphs?.map((p, pIdx) => (
                      <p key={pIdx} className="text-[12.5px] text-ink/90 leading-relaxed m-0">
                        {p}
                      </p>
                    ))}
                    {b.bullets && (
                      <ul className="space-y-1.5 text-[12.5px] text-ink/90 list-disc pl-5 m-0 leading-relaxed">
                        {b.bullets.map((item, bIdx) => (
                          <li key={bIdx}>{item}</li>
                        ))}
                      </ul>
                    )}
                    {b.code && (
                      <div className="border border-line rounded-sm overflow-hidden bg-canvas">
                        <div className="flex items-center justify-between px-3 py-1.5 border-b border-line bg-subtle text-[10.5px] font-mono-num text-muted">
                          <span>KOMUT / FORMÜL</span>
                          <button
                            type="button"
                            onClick={() => handleCopy(`${current.id}-${idx}`, b.code!)}
                            className="inline-flex items-center gap-1 text-ink hover:text-primary"
                          >
                            {copiedKey === `${current.id}-${idx}` ? (
                              <>
                                <Check className="w-3 h-3 text-healthy" />
                                <span>Kopyalandı</span>
                              </>
                            ) : (
                              <>
                                <Copy className="w-3 h-3" />
                                <span>Kopyala</span>
                              </>
                            )}
                          </button>
                        </div>
                        <pre className="p-3 m-0 overflow-x-auto text-[11.5px] font-mono-num text-ink">{b.code}</pre>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </>
          ) : (
            <div className="text-muted text-[12.5px]">Aramanızla eşleşen dokümantasyon bölümü bulunamadı.</div>
          )}
        </div>
      </div>
    </div>
  );
}
