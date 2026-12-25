# Nexus RCA Platform — Kurumsal Kullanım ve Entegrasyon Kılavuzu

## 1. Genel Bakış ve Akademik Çekirdek
**Nexus RCA Platform**, *"Graf Sinir Ağları ve Görsel-Dil Modelleri ile Sistem Gözlemlenebilirliği Verilerinden Otomatik Kök Neden Analizi"* tez ve seminer çalışmasının üretim düzeyindeki kurumsal web uygulamasıdır.

### İki Aşamalı + Çevrimiçi Tetiklemeli Mimari
1. **Aşama 0 — Çevrimiçi Anomali Tespiti (15sn Kayan Pencere):**
   - Gelen telemetri Redis kayan pencere tamponunda toplanır; her servis için temel çizgiye (baseline) göre **Sağlam Z-Skoru (Median + MAD)** ve **iki yönlü CUSUM değişim noktası** hesaplanır:
     `z = (x - median) / (1.4826 * MAD + eps + 0.05 * |median|)` ([-100, 100] aralığına kırpılır).
   - Servis durması / Pod çökmesi için `metric_missing_ratio`, bellek sızıntısı için Linux cgroup v2 `anon` bellek eğimi (page cache hariç, MB/dk) izlenir.
   - Eşik aşımı veya Prometheus/Grafana/OpenShift Alertmanager webhook'u geldiğinde otomatik Olay (Incident) kaydı açılır, SSE üzerinden arayüze canlı iletilir ve yapılandırılmış ChatOps kanallarına (Slack/Teams/Webhook) bildirim gönderilir.
2. **Aşama 1 — Drain3 Log Şablonlama ve Kenar Öznitelikli GATv2 İzolasyonu:**
   - Ham loglar **Drain3** (`depth=4`, `sim_th=0.4`, IP/UUID/sayı/hex maskeleme ve disk kalıcılığı `drain3_state.bin`) ile ayrıştırılır.
   - Desteklenen öznitelik düzenleri:
     - `T`: Yalnızca telemetri
     - `T+LC`: Telemetri + log sayım & hata oranları
     - `T+LT`: Telemetri + Drain3 TF-IDF + TruncatedSVD (varsayılan hafif üretim modu)
     - `T+LE`: Opsiyonel Sentence-Transformers MiniLM (kurulu değilse zenginleştirilmiş n-gram SVD fallback)
   - **Karşılaştırmalı Düğüm Skorlama:** 2 katmanlı **Kenar Öznitelikli GATv2** (4 dikkat başlığı, ELU, `[call_rate, avg_latency_ms, error_rate]` kenar öznitelikleriyle), 2 katmanlı **GCN**, **Sağlam Z-Skoru** ve **Kişiselleştirilmiş PageRank** Top-K sıralamaları eşzamanlı üretilir.
   - **Human-in-the-Loop:** SRE mühendislerinin onayladığı kök neden etiketleriyle GATv2+GCN modeli `/models` sayfasından **LOOCV doğrulama** ve sürüm **checkpoint rollback** desteğiyle yeniden eğitilebilir; canlı ablasyon sonuçları **LaTeX (`.tex`)** veya **CSV** olarak dışa aktarılabilir.
3. **Aşama 2 — 3 Kanallı Görsel Edinme + Çok Modlu VLM Füzyonu:**
   - **Kanal 1:** Bağlı Grafana Image Renderer API snapshot yakalama.
   - **Kanal 2:** Yerleşik 4 panelli yüksek kontrastlı Matplotlib sentetik gözlemlenebilirlik panosu (1280×720 PNG).
   - **Kanal 3:** Kullanıcının yüklediği veya Ctrl+V ile yapıştırdığı pano ekran görüntüleri.
   - **VLM Sağlayıcı:** OpenAI-uyumlu multimodal API (Ollama/vLLM `Qwen2-VL-7B`, `Phi-3.5-Vision`, opsiyonel QLoRA adaptörü). VLM sunucusu kapalı veya GPU yoksa sistem kesintisiz olarak **Deterministik CV + Kural Tabanlı Fallback** modunda tam yapılandırılmış Türkçe kök neden raporu ve müdahale adımları (runbook) üretir.

---

## 2. Hızlı Kurulum (Tek Komut)

```bash
cd nexus-rca-platform
cp .env.example .env
docker compose up -d --build
```

- **Web Arayüzü:** `http://localhost:8080`
- **OpenAPI / Swagger:** `http://localhost:8080/api/docs`
- **Varsayılan Hesaplar:**
  - Admin: `admin@nexus-rca.local` / `NexusAdmin!2026`
  - SRE: `sre@nexus-rca.local` / `NexusSRE!2026`
  - Viewer: `viewer@nexus-rca.local` / `NexusView!2026`
- **Varsayılan Ingestion API Anahtarı:** `nxrca_live_demo_ingest_key_2026`

### Opsiyonel Docker Compose Profilleri
- **Canlı Hata Simülatörü:** `docker compose --profile demo-sandbox up -d --build`
- **Yerel VLM (Ollama):** `docker compose --profile gpu-vlm up -d` ardından `docker exec -it nexus-rca-ollama ollama pull qwen2-vl:7b`
- **Linux Host Agent:** `docker compose --profile agent up -d --build`

---

## 3. Üretim Veri Alımı (Push API, OTLP ve Alertmanager)

### Log Gönderimi (`POST /api/v1/ingest/logs`)
```bash
curl -X POST http://localhost:8080/api/v1/ingest/logs \
  -H "Content-Type: application/json" \
  -H "X-API-Key: nxrca_live_demo_ingest_key_2026" \
  -d '{
    "logs": [
      {"service_name": "order-service", "level": "ERROR", "message": "HikariPool-1 - Connection is not available after 30002ms"}
    ]
  }'
```

### Metrik Gönderimi (`POST /api/v1/ingest/metrics`)
```bash
curl -X POST http://localhost:8080/api/v1/ingest/metrics \
  -H "Content-Type: application/json" \
  -H "X-API-Key: nxrca_live_demo_ingest_key_2026" \
  -d '{
    "metrics": [
      {
        "service_name": "order-service",
        "p95_latency_ms": 1850.0,
        "error_rate_5xx": 24.5,
        "cpu_cores": 1.4,
        "anon_memory_mb": 612.0,
        "db_pool_used": 99.0,
        "metric_missing_ratio": 0.0
      }
    ]
  }'
```

### OpenTelemetry (OTLP/HTTP)
- İzler: `POST http://localhost:8080/v1/traces`
- Loglar: `POST http://localhost:8080/v1/logs`
- Metrikler: `POST http://localhost:8080/v1/metrics`

### Alertmanager Webhook
`POST http://localhost:8080/api/v1/webhooks/alertmanager` uç noktasına yönlendirilen her firing alarm otomatik olarak yeni bir Olay Savaş Odası kaydı başlatır.

---

## 4. Arayüz Modülleri
1. **Komuta Merkezi (`/`):** KPI şeridi, canlı topoloji haritası, son olaylar.
2. **Olay Savaş Odası (`/incidents`, `/incidents/[id]`):** GAT dikkat ağırlıklı servis grafı, 4 yöntemli karşılaştırma tablosu, Drain3 şablon farkı, senkronize ECharts zaman serileri, VLM görsel raporu + lightbox + Markdown/PDF dışa aktarım, Human-in-the-Loop kök neden onayı.
3. **Manuel Analiz Çalışma Alanı (`/workbench`):** Dosya yükleme/log yapıştırma, Ctrl+V pano ekran görüntüsü yapıştırma, anlık Drain3 önizleme, tek tıkla 3 seminer vakası.
4. **Topoloji & Log Gezgini (`/explorer`):** Graf düğüm/kenar editörü, Drain3 şablon frekans grafiği, ham log arama.
5. **Entegrasyonlar & Agent Merkezi (`/integrations`):** Prometheus/Grafana/ELK/Loki/Jaeger bağlayıcıları (Test Et + Veri Çek), API anahtarı yönetimi, Linux/OpenShift/OTel kurulum sihirbazı.
6. **Model & Benchmark Merkezi (`/models`):** Öznitelik modu seçimi, VLM/QLoRA ayarları, tek tıkla GAT yeniden eğitimi, akademik benchmark grafiği.
7. **Kullanım Kılavuzu (`/docs`) ve Ayarlar/RBAC (`/settings`, `/login`):** Yerleşik dokümantasyon, rol yönetimi ve denetim günlüğü.
