# Nexus RCA Platform — Kurumsal Çok Modlu Otomatik Kök Neden Analizi (GNN + VLM RCA)

> Graf Sinir Ağları (GAT/GCN), Drain3 Log Şablonlama ve Görsel-Dil Modelleri (VLM) ile Sistem Gözlemlenebilirliği Verilerinden Otomatik Kök Neden Analizi Platformu.

## Hızlı Başlangıç

```bash
cp .env.example .env
docker compose up -d --build
```

Ayağa kalktıktan sonra:
- **Kurumsal Web Konsolu:** http://localhost:8080
- **Backend OpenAPI:** http://localhost:8080/api/docs
- **Varsayılan Admin:** `admin@nexus-rca.local` / `NexusAdmin!2026`
- **Varsayılan API Anahtarı:** `nxrca_live_demo_ingest_key_2026`

## Opsiyonel Profiller

| Profil | Komut | Açıklama |
|---|---|---|
| Varsayılan | `docker compose up -d --build` | PostgreSQL 16, Redis 7, FastAPI ML Engine, Next.js 15, Nginx |
| Demo Sandbox | `docker compose --profile demo-sandbox up -d --build` | Sürekli telemetri & periyodik hata simülatörü |
| Yerel VLM (GPU/CPU) | `docker compose --profile gpu-vlm up -d` | Ollama (OpenAI-uyumlu `qwen2-vl:7b` / `phi3.5-vision`) |
| Linux Agent | `docker compose --profile agent up -d --build` | `/proc` + cgroup v2 `anon` bellek + log toplayıcısı |

## Testler

```bash
docker compose exec backend pytest -v
```

Ayrıntılı kurumsal kullanım ve entegrasyon rehberi için [docs/USER_MANUAL.md](./docs/USER_MANUAL.md) dosyasına bakın.
