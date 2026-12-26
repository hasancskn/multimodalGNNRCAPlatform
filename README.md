# Nexus RCA Platform — Multimodal Automated Root Cause Analysis (GNN + VLM RCA)

[![Version](https://img.shields.io/badge/version-v1.4.0-1D4ED8?style=flat-square)](https://github.com/hasancskn/multimodalGNNRCAPlatform/releases)
[![License](https://img.shields.io/badge/license-Apache%202.0-15803D?style=flat-square)](./LICENSE)
[![Backend](https://img.shields.io/badge/backend-FastAPI%20%7C%20PyTorch%20GATv2%20%7C%20Drain3-0F172A?style=flat-square)](#architecture)
[![Frontend](https://img.shields.io/badge/frontend-Next.js%2015%20%7C%20React%20Flow%20%7C%20ECharts-0F172A?style=flat-square)](#web-console-modules)
[![Deploy](https://img.shields.io/badge/deploy-Docker%20Compose%20%7C%20OpenShift%20SCC-D97706?style=flat-square)](#quick-start)

> **Kurumsal Çok Modlu Otomatik Kök Neden Analizi Platformu**
>
> *"Graf Sinir Ağları ve Görsel-Dil Modelleri ile Sistem Gözlemlenebilirliği Verilerinden Otomatik Kök Neden Analizi"* konulu yüksek lisans tezi ve seminer çalışmasının uçtan uca üretim (production-grade) web platformu uygulamasıdır.

---

## Neden Nexus RCA?

Modern mikroservis ortamlarında tek bir kök arıza (ör. veritabanı bağlantı havuzu tükenmesi, servis çökmesi veya cgroup v2 bellek sızıntısı) saniyeler içinde onlarca bağımlı serviste zincirleme alarm fırtınasına yol açar. Tüm ham logları ve panoları doğrudan büyük dil modellerine (LLM/VLM) vermek hem maliyetli hem gürültülüdür.

**Nexus RCA**, bunu **çevrimiçi tetiklemeli iki aşamalı çok modlu bir hat (pipeline)** ile çözer:
1. **Aşama 0 (Çevrimiçi Anomali Tespiti):** 15 saniyelik kayan pencerelerde **Sağlam Z-Skoru (Median + MAD)**, **CUSUM değişim noktası**, `metric_missing_ratio` (servis çökmesi/OOMKill) ve Linux cgroup v2 `anon` bellek eğimini (page cache hariç) Redis tamponu üzerinde izler.
2. **Aşama 1 (Drain3 + Kenar Öznitelikli GATv2 / GCN İzolasyonu):** Ham logları **Drain3** ile şablonlar, servis bağımlılık grafı üzerinde **Edge-Featured GATv2** (`call_rate`, `avg_latency_ms`, `error_rate` kenar öznitelikleriyle) + **GCN** + **Sağlam Z-Skoru** + **Personalized PageRank** skorlarını hesaplayarak **Top-K (varsayılan Top-3)** odak servisi izole eder — VLM token tüketiminde **~%80+ tasarruf** sağlar.
3. **Aşama 2 (3 Kanallı Görsel Edinme + Pluggable VLM Füzyonu):** İzole edilen servislerin Grafana snapshot'ını, yerleşik 4 panelli 1280×720 sentetik telemetri panosunu veya kullanıcının `Ctrl+V` ile yapıştırdığı ekran görüntüsünü Drain3 log şablonlarıyla birleştirir; OpenAI-uyumlu VLM (`Qwen2-VL-7B`, `Phi-3.5-Vision` + opsiyonel QLoRA) veya GPU yoksa kesintisiz çalışan **Deterministik CV + Kural Tabanlı Fallback** ile yapılandırılmış kök neden raporu ve SRE müdahale adımları (runbook) üretir.

---

## Ekran Görüntüleri (Karbon Koyu Tema)

| Komuta Merkezi — Canlı Topoloji & KPI Şeridi | Olay Savaş Odası — GATv2, Çoklu Yöntem & Drain3 |
|---|---|
| ![Komuta Merkezi](./docs/screenshots/01-command-center-dark.png) | ![Olay Savaş Odası GNN](./docs/screenshots/02-war-room-gnn-dark.png) |

| Aşama 2 — Çok Modlu VLM Teşhis Raporu & Runbook | Model & Benchmark Merkezi — Canlı Ablasyon & Rollback |
|---|---|
| ![VLM Teşhis Raporu](./docs/screenshots/03-war-room-vlm-dark.png) | ![Model ve Ablasyon](./docs/screenshots/04-models-ablation-dark.png) |

---

## Sistem Mimarisi

```mermaid
flowchart LR
    subgraph Sources["Telemetri & Alarm Kaynakları"]
        A1["Linux Agent (/proc + cgroup v2)"]
        A2["OpenShift / K8s OTel Collector (OTLP Protobuf/JSON)"]
        A3["Prometheus / Grafana / Loki / ELK / Jaeger"]
        A4["Alertmanager Webhook & Manuel Workbench"]
    end

    subgraph Stage0["Aşama 0 — Çevrimiçi Tetikleme"]
        R["Redis 15sn Kayan Pencere + Cooldown Lock"]
        Z["Sağlam Z-Skoru (MAD) + CUSUM + metric_missing_ratio"]
    end

    subgraph Stage1["Aşama 1 — Log & GNN İzolasyonu"]
        D["Drain3 (depth=4, sim_th=0.4, Disk Kalıcılığı)"]
        G["Edge-Featured GATv2 + GCN + PageRank (Top-K)"]
    end

    subgraph Stage2["Aşama 2 — Çok Modlu VLM Füzyonu"]
        V["3 Kanallı Görsel Motor (Grafana / Sentetik PNG / Manuel)"]
        L["PII Redaksiyonu + Pluggable VLM / Deterministik CV Fallback"]
    end

    subgraph UI["Kurumsal SRE Konsolu & Bildirimler"]
        W["Next.js 15 Savaş Odası (SSE Canlı Akış, React Flow, Senkron ECharts)"]
        C["Slack / Microsoft Teams / HMAC-SHA256 Webhook"]
    end

    Sources --> R --> Z --> D --> G --> V --> L --> W
    L --> C
```

---

## Hızlı Başlangıç (Tek Komutla Kurulum)

### Ön Gereksinimler
- **Docker** (24+) ve **Docker Compose** (v2+)
- Minimum 4 GB RAM (GPU zorunlu değildir; CPU üzerinde PyTorch GATv2/GCN + Deterministik CV Fallback eksiksiz çalışır)

### 1. Depoyu Klonlayın ve Ayağa Kaldırın
```bash
git clone https://github.com/hasancskn/multimodalGNNRCAPlatform.git
cd multimodalGNNRCAPlatform
cp .env.example .env
docker compose up -d --build
```

İlk açılışta PostgreSQL Alembic şema migrasyonları otomatik uygulanır ve 8 servisli topoloji, 3 gerçekçi seminer vakası (gerçek Drain3, PyTorch GATv2 ve 1280×720 PNG panolarla analiz edilmiş) ile kullanıcı hesapları otomatik olarak yüklenir.

### 2. Erişim Adresleri ve Varsayılan Hesaplar

| Bileşen | Adres |
|---|---|
| **Kurumsal Web Konsolu** | http://localhost:8080 |
| **Backend OpenAPI (Swagger)** | http://localhost:8080/api/docs |
| **Platform Öz-Metrikleri (Prometheus)** | http://localhost:8080/api/v1/metrics/prometheus |
| **Canlı Olay Akışı (SSE)** | http://localhost:8080/api/v1/events/stream |

**Varsayılan Seed Hesapları (`/login`):**
- **Admin:** `admin@nexus-rca.local` / `NexusAdmin!2026`
- **SRE:** `sre@nexus-rca.local` / `NexusSRE!2026`
- **Viewer:** `viewer@nexus-rca.local` / `NexusView!2026`
- **Varsayılan Ingestion API Anahtarı (`X-API-Key`):** `nxrca_live_demo_ingest_key_2026`

---

## Opsiyonel Docker Compose Profilleri

Platform modüler profillerle genişletilebilir:

| Profil | Komut | Amaç |
|---|---|---|
| **Varsayılan** | `docker compose up -d --build` | PostgreSQL 16, Redis 7, FastAPI ML Engine, Next.js 15, Nginx + **Yerleşik Prometheus** |
| **Gözlemlenebilirlik Yığını** | `docker compose --profile observability up -d` | Gerçek yerel **Grafana** (`:3001`), **Loki** (`:3100`) ve **Jaeger** (`:16686`) — tüm bağlayıcılar canlı `OK` verir |
| **Demo Hata Simülatörü** | `docker compose --profile demo-sandbox up -d --build` | 15sn aralıklarla canlı telemetri akışı ve periyodik arıza enjeksiyonu |
| **Yerel VLM (Ollama)** | `docker compose --profile gpu-vlm up -d` | Yerel OpenAI-uyumlu VLM (`docker exec -it nexus-rca-ollama ollama pull qwen2-vl:7b`) |
| **Linux Host Agent** | `docker compose --profile agent up -d --build` | Sunucu `/proc`, cgroup v2 `anon` bellek ve log dosyalarını anlık gönderir |

---

## Web Konsolu Modülleri

1. **Komuta Merkezi (`/`):** Aktif olaylar, izlenen servisler, ortalama MTTR, GATv2 Top-1 doğruluğu, VLM token tasarrufu KPI şeridi, canlı React Flow servis bağımlılık topolojisi ve gerçek zamanlı SSE bildirim şeridi.
2. **Olay Savaş Odası (`/incidents`, `/incidents/[id]`):**
   - Top-3 teşhis sinyal şeridi (`GATv2`, `Z-Skoru`, `CUSUM@idx`, `Metrik Eksikliği`, `Anon Eğimi`).
   - GATv2 dikkat ağırlıklı (`α`) interaktif servis grafı, 4 yöntemli karşılaştırma tablosu ve Drain3 şablon farkları.
   - `echarts.connect` ile imleç-senkronize 4 panelli zaman serisi (hata penceresi vurgulu).
   - Çok modlu VLM teşhis raporu, lightbox pano yakınlaştırma, adım adım SRE runbook, Markdown/PDF dışa aktarım ve **Human-in-the-Loop** gerçek kök neden onayı.
3. **Manuel Analiz Çalışma Alanı (`/workbench`):** Ham log yapıştırma/dosya yükleme, CSV/JSON metrik dosyası yükleme, `Ctrl+V` pano ekran görüntüsü yapıştırma, anlık Drain3 şablon önizleme, tek tıkla 3 seminer vakası ve yan yana **A/B Ablasyon Kıyaslama (`T` vs `T+LT`)**.
4. **Topoloji & Log Gezgini (`/explorer`):** Servis düğüm/kenar editörü, canlı Drain3 şablon kataloğu & frekans grafiği, ham log arama.
5. **Entegrasyonlar & Agent Merkezi (`/integrations`):** Prometheus, Grafana, ELK/OpenSearch, Loki, Jaeger bağlayıcıları (Test Et + Veri Çek), **Slack / Microsoft Teams / HMAC-SHA256 Webhook** bildirim kanalları, API anahtarı yönetimi ve kopyalanabilir Docker / `systemd` / OpenShift (`oc apply`) / OTel Collector kurulum sihirbazı.
6. **Model & Benchmark Merkezi (`/models`):** `T`, `T+LC`, `T+LT`, `T+LE` öznitelik düzeni, VLM/QLoRA ayarları, onaylı olaylarla **LOOCV destekli GATv2 yeniden eğitimi**, sürüm **Checkpoint Rollback**, canlı ablasyon koşumu ve tez/makale için **LaTeX (`.tex`) / CSV** tablo dışa aktarımı.
7. **Yerleşik Kılavuz & RBAC (`/docs`, `/settings`, `/login`):** Aranabilir kurumsal kılavuz, JWT oturumu, rol yönetimi ve genişletilebilir JSON denetim günlüğü (Audit Log).

---

## Hızlı Entegrasyon Örnekleri

### 1. Log ve Metrik Gönderimi (Push API)
```bash
curl -X POST http://localhost:8080/api/v1/ingest/logs \
  -H "Content-Type: application/json" \
  -H "X-API-Key: nxrca_live_demo_ingest_key_2026" \
  -d '{
    "logs": [
      {
        "service_name": "order-service",
        "level": "ERROR",
        "message": "HikariPool-1 - Connection is not available, request timed out after 30002ms"
      }
    ]
  }'
```

### 2. OpenTelemetry Collector (OTLP/HTTP — Protobuf & JSON + gzip)
```yaml
exporters:
  otlphttp/nexus:
    endpoint: "http://<NEXUS_HOST>:8080"
    headers:
      X-API-Key: "nxrca_live_demo_ingest_key_2026"
```

### 3. Prometheus / OpenShift Alertmanager Webhook
```yaml
receivers:
  - name: "nexus-rca-webhook"
    webhook_configs:
      - url: "http://<NEXUS_HOST>:8080/api/v1/webhooks/alertmanager"
        send_resolved: false
```

### 4. OpenShift (`restricted-v2` SCC) & Kubernetes DaemonSet
```bash
oc new-project nexus-observability
oc create secret generic nexus-rca-auth \
  --from-literal=endpoint='http://<NEXUS_HOST>:8080' \
  --from-literal=api-key='nxrca_live_demo_ingest_key_2026'
oc apply -f agents/openshift-k8s/ocp-daemonset.yaml
```

---

## Güvenlik ve Üretim Yapılandırması (`.env`)

Üretim ortamına çıkarken `.env` dosyasında aşağıdaki değerleri özelleştirin:
- `JWT_SECRET_KEY` ve `ENCRYPTION_MASTER_KEY` (bağlayıcı tokenları, VLM anahtarları ve ChatOps URL'leri **Fernet** ile şifrelenir).
- `STRICT_RBAC=true` (tüm yazma/eğitim/bağlayıcı uçlarında zorunlu JWT + SRE/Admin rolü, OTLP ve Alertmanager uçlarında zorunlu `X-API-Key`).
- `OUTBOUND_TLS_VERIFY=true` ve opsiyonel `SSRF_BLOCK_PRIVATE_NETWORKS=true` (bulut metadata IP'leri varsayılan olarak her zaman engellidir).
- Harici VLM çağrılarında log satırlarındaki Bearer token, JWT, API anahtarı, parola ve e-postalar gönderim öncesi otomatik redakte edilir.

---

## Testleri Çalıştırma

```bash
docker compose exec backend pytest -v
```

Test paketi şu bileşenleri doğrular:
- Sağlam Z-Skoru formülü ve kırpma, CUSUM değişim noktası, `metric_missing_ratio`, cgroup v2 `anon` bellek eğimi
- Drain3 şablon madenciliği, maskeleme, disk kalıcılığı (`drain3_state.bin`) ve `T` / `T+LC` / `T+LT` öznitelik matrisleri
- 3 seminer senaryosunun tamamında uçtan uca Edge-Featured GATv2 + GCN + sentetik PNG + VLM/Fallback doğrulaması
- Human-in-the-Loop LOOCV eğitimi ve checkpoint rollback
- Fernet şifreleme, VLM PII redaksiyonu, SSRF koruması, ikili OTLP Protobuf (+ gzip) çözümleme ve Slack/Teams/Webhook formatlayıcıları

---

## Proje Dizin Yapısı

```text
multimodalGNNRCAPlatform/
├── docker-compose.yml               # Modüler profilli orkestrasyon (default, gpu-vlm, demo-sandbox, agent)
├── .env.example                     # Ortam ve güvenlik yapılandırma şablonu
├── nginx/default.conf               # Reverse proxy (API, OTLP /v1, SSE tamponsuz akış, /media, Frontend)
├── backend/
│   ├── alembic/                     # Otomatik PostgreSQL şema migrasyonları
│   ├── app/
│   │   ├── core/                    # config, database, security, crypto (Fernet/PII/SSRF), redis_bus, otlp_decoder, seed
│   │   ├── ml/                      # anomaly_detector (MAD+CUSUM), drain_parser, gnn_engine (GATv2+GCN+LOOCV), visual_renderer, vlm_client, pipeline
│   │   ├── api/                     # auth, ingest (+OTLP/Alertmanager), incidents, workbench (+A/B), explorer, connectors, notifications, models, events
│   │   ├── connectors/              # Prometheus, Grafana, ELK, Loki, Jaeger + Slack/Teams/Webhook ChatOps
│   │   └── workers/                 # Arkaplan connector polling, Stage 0 tarama ve retention temizliği
│   └── tests/                       # 14 kapsamlı birim ve entegrasyon testi
├── frontend/                        # Next.js 15 (App Router), TypeScript, Tailwind, React Flow, Apache ECharts
├── agents/
│   ├── linux-agent/                 # Dockerfile, Python /proc + cgroup v2 agent, systemd birimi
│   └── openshift-k8s/               # restricted-v2 SCC DaemonSet, OTel Collector YAML, Helm chart iskeleti
├── demo-sandbox/                    # Canlı mikroservis telemetri & kaos hata simülatörü
└── docs/USER_MANUAL.md              # Detaylı Türkçe kurumsal kullanım ve entegrasyon kılavuzu
```

Ayrıntılı Türkçe kurumsal kullanım kılavuzu için [docs/USER_MANUAL.md](./docs/USER_MANUAL.md) dosyasına göz atabilirsiniz.

---

## Lisans
Bu proje [Apache License 2.0](./LICENSE) kapsamında açık kaynak olarak sunulmaktadır.
