from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "Nexus RCA Platform"
    app_version: str = "1.3.0"
    database_url: str = "postgresql+asyncpg://nexus:nexus_rca_secure_pw@postgres:5432/nexus_rca"
    redis_url: str = "redis://redis:6379/0"
    retention_days: int = 30

    jwt_secret_key: str = "change-this-in-production-nexus-rca-jwt-secret-2026"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720
    encryption_master_key: str = ""
    strict_rbac: bool = False
    outbound_tls_verify: bool = True
    ssrf_block_private_networks: bool = False
    public_base_url: str = "http://localhost:8080"

    seed_admin_email: str = "admin@nexus-rca.local"
    seed_admin_password: str = "NexusAdmin!2026"
    seed_default_api_key: str = "nxrca_live_demo_ingest_key_2026"

    default_feature_mode: str = "T+LT"
    anomaly_window_seconds: int = 15
    anomaly_z_threshold: float = 3.5
    top_k_suspects: int = 3

    media_dir: str = "/app/media"
    model_artifacts_dir: str = "/app/model_artifacts"

    vlm_enabled: bool = False
    vlm_api_base_url: str = "http://ollama:11434/v1"
    vlm_api_key: str = "ollama"
    vlm_model_name: str = "qwen2-vl:7b"
    vlm_qlora_adapter: str = ""
    vlm_timeout_seconds: int = 45

    @property
    def sync_database_url(self) -> str:
        if "+asyncpg" in self.database_url:
            return self.database_url.replace("+asyncpg", "+psycopg2")
        if "+aiosqlite" in self.database_url:
            return self.database_url.replace("+aiosqlite", "")
        return self.database_url


@lru_cache()
def get_settings() -> Settings:
    return Settings()
