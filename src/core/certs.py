"""从打印机 TLS 证书中取设备信息。

拓竹打印机的自签证书由 "BBL CA" 签发，证书 CN 就是设备序列号，
这是拿到序列号最省事的途径（MQTT 主题需要序列号）。
"""

from __future__ import annotations

import socket
import ssl
from dataclasses import dataclass
from datetime import datetime

from cryptography import x509
from cryptography.x509.oid import NameOID


@dataclass(slots=True)
class CertificateInfo:
    serial: str = ''
    subject: str = ''
    issuer: str = ''
    not_after: datetime | None = None


def _first_common_name(name: x509.Name) -> str:
    values = name.get_attributes_for_oid(NameOID.COMMON_NAME)
    return values[0].value if values else ''


def parse_der_certificate(der: bytes) -> CertificateInfo:
    """解析 DER 编码证书，提取 CN（即序列号）与颁发者。"""
    cert = x509.load_der_x509_certificate(der)
    return CertificateInfo(
        serial=_first_common_name(cert.subject),
        subject=cert.subject.rfc4514_string(),
        issuer=_first_common_name(cert.issuer),
        not_after=getattr(cert, 'not_valid_after_utc', None) or cert.not_valid_after,
    )


def certificate_from_socket(sock: ssl.SSLSocket) -> CertificateInfo:
    """从已建立的 TLS 连接读取对端证书。"""
    der = sock.getpeercert(binary_form=True)
    if not der:
        return CertificateInfo()
    try:
        return parse_der_certificate(der)
    except Exception:
        return CertificateInfo()


def probe_serial(
    host: str, port: int = 990, timeout: float = 6.0, *, connect_timeout: float | None = None
) -> CertificateInfo:
    """不登录、只做一次 TLS 握手，读取打印机证书里的序列号。"""
    deadline = timeout if connect_timeout is None else connect_timeout
    with socket.create_connection((host, port), timeout=deadline) as raw:
        raw.settimeout(timeout)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with ctx.wrap_socket(raw, server_hostname=host) as tls:
            return certificate_from_socket(tls)
