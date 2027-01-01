"""SSRF / upload / XSS guards."""
from __future__ import annotations

import html
import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlparse

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class SecurityError(ValueError):
    pass


def validate_public_url(url: str) -> str:
    """Only http/https to public hosts. Rejects localhost/private/reserved."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise SecurityError("只允许 http/https URL")
    host = parsed.hostname
    if not host:
        raise SecurityError("URL 缺少主机名")
    if host in ("localhost",) or host.endswith(".local"):
        raise SecurityError("拒绝抓取内网/本机地址 (SSRF 防护)")
    try:
        ip = ipaddress.ip_address(host)
        ips = [ip]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror as e:
            raise SecurityError(f"无法解析主机: {host}") from e
        ips = []
        for info in infos:
            try:
                ips.append(ipaddress.ip_address(info[4][0]))
            except ValueError:
                continue
    for ip in ips:
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            raise SecurityError("拒绝抓取内网/保留地址 (SSRF 防护)")
    return url


def check_upload(filename: str, size: int, allowed: set[str]) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix not in allowed:
        raise SecurityError(f"不支持的文件类型 {suffix}，允许: {sorted(allowed)}")
    if size > MAX_UPLOAD_BYTES:
        raise SecurityError(f"文件超过 {MAX_UPLOAD_BYTES // 1024 // 1024}MB 上限")
    if size == 0:
        raise SecurityError("空文件")
    return suffix


def escape_html(text: object) -> str:
    return html.escape(str(text), quote=True)


def safe_filename(name: str) -> str:
    cleaned = "".join(c if c.isalnum() or c in "._-" else "_" for c in name)
    return cleaned.strip("._") or "export"
