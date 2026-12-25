import base64
import hashlib
import ipaddress
import re
import socket
from typing import Any
from urllib.parse import urlparse

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

ENC_PREFIX = "enc::"
SENSITIVE_CRED_KEYS = {"token", "password", "api_key", "webhook_secret"}

# Cloud metadata endpoints always blocked to prevent SSRF credential theft
BLOCKED_METADATA_HOSTS = {
    "169.254.169.254",
    "metadata.google.internal",
    "metadata.goog",
    "100.100.100.200",
}

_REDACTION_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"), r"\1<REDACTED_TOKEN>"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "<REDACTED_JWT>"),
    (re.compile(r"\b(nxrca_[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9]{12,}|AKIA[0-9A-Z]{16})\b"), "<REDACTED_KEY>"),
    (re.compile(r"(?i)\b(password|passwd|pwd|secret|api_key|apikey|token)\s*[:=]\s*['\"]?[^\s,'\";]+['\"]?"), r"\1=<REDACTED>"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "<REDACTED_EMAIL>"),
]


def _get_fernet() -> Fernet:
    settings = get_settings()
    raw_material = (settings.encryption_master_key or settings.jwt_secret_key).encode("utf-8")
    digest = hashlib.sha256(raw_material).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    if plaintext.startswith(ENC_PREFIX):
        return plaintext
    token = _get_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")
    return f"{ENC_PREFIX}{token}"


def decrypt_secret(stored: str) -> str:
    if not stored:
        return ""
    if not stored.startswith(ENC_PREFIX):
        return stored
    raw = stored[len(ENC_PREFIX) :]
    try:
        return _get_fernet().decrypt(raw.encode("ascii")).decode("utf-8")
    except InvalidToken:
        return ""


def encrypt_credentials_dict(creds: dict[str, Any] | None) -> dict[str, Any]:
    if not creds:
        return {}
    out = dict(creds)
    for k in SENSITIVE_CRED_KEYS:
        val = out.get(k)
        if isinstance(val, str) and val and val != "••••••••":
            out[k] = encrypt_secret(val)
    return out


def decrypt_credentials_dict(creds: dict[str, Any] | None) -> dict[str, Any]:
    if not creds:
        return {}
    out = dict(creds)
    for k in SENSITIVE_CRED_KEYS:
        val = out.get(k)
        if isinstance(val, str) and val:
            out[k] = decrypt_secret(val)
    return out


def redact_sensitive_text(text: str) -> str:
    """Redact credentials, tokens, JWTs, API keys, and emails before external VLM transmission."""
    if not text:
        return ""
    sanitized = text
    for pattern, repl in _REDACTION_PATTERNS:
        sanitized = pattern.sub(repl, sanitized)
    return sanitized


def validate_outbound_url(url: str, block_private_networks: bool | None = None) -> tuple[bool, str]:
    """Validate outbound connector/webhook/VLM URL against SSRF & cloud metadata access."""
    settings = get_settings()
    strict_private = settings.ssrf_block_private_networks if block_private_networks is None else block_private_networks

    try:
        parsed = urlparse(url.strip())
    except Exception:
        return False, "Geçersiz URL biçimi."

    if parsed.scheme not in {"http", "https"}:
        return False, f"İzin verilmeyen protokol: '{parsed.scheme}'. Yalnızca http/https desteklenir."

    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "URL içinde geçerli bir ana bilgisayar (host) adı yok."

    if host in BLOCKED_METADATA_HOSTS:
        return False, f"Güvenlik politikası: Bulut metadata adresi ({host}) engellendi."

    # Direct IP literal check
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or str(ip) in BLOCKED_METADATA_HOSTS:
            return False, f"Güvenlik politikası: Link-local / metadata IP ({host}) engellendi."
        if strict_private and (ip.is_private or ip.is_loopback or ip.is_reserved):
            return False, f"SSRF koruması: Özel ağ adresi ({host}) engellendi."
        return True, "ok"
    except ValueError:
        pass

    # Optional DNS resolution check when strict_private is active
    if strict_private:
        try:
            infos = socket.getaddrinfo(host, None)
            for info in infos:
                ip = ipaddress.ip_address(info[4][0])
                if ip.is_private or ip.is_loopback or ip.is_link_local:
                    return False, f"SSRF koruması: '{host}' özel ağ IP adresine ({ip}) çözümlendi."
        except Exception:
            pass

    return True, "ok"
