"""局域网打印机发现。

三条通道并行覆盖常见网络环境：
1. **SSDP 组播**：向 239.255.255.250 的 1990 / 2021 端口发 M-SEARCH；
2. **2021 端口广播**：向 255.255.255.255 与各网段广播地址发 Bambu 的 M99999 探测包；
3. **单播补扫**：直接向本网段每台主机发 M-SEARCH / M99999（绕过组播阻断、AP 隔离）。

若三条通道都没回应（部分固件不实现 SSDP），再用 TCP 990 端口 + 证书 CN 兜底扫描，
这样 A1 系列也能被找出来。
"""

from __future__ import annotations

import ipaddress
import re
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass

from PyQt6.QtCore import QThread, pyqtSignal

from src.core.certs import probe_serial
from src.utils.logger import get_logger

logger = get_logger('printer.discovery')

SSDP_GROUP = '239.255.255.250'
SSDP_PORT = 1990
BAMBU_PORT = 2021
SSDP_ST = 'urn:bambulab-com:device:3dprinter:1'
BAMBU_PROBE = b'M99999'

M_SEARCH = (
    f'M-SEARCH * HTTP/1.1\r\nHOST: {SSDP_GROUP}:{{port}}\r\nST: {SSDP_ST}\r\nMAN: "ssdp:discover"\r\nMX: 2\r\n\r\n'
)

MODEL_NAMES = {
    'BL-P001': 'X1 Carbon',
    'BL-P002': 'X1',
    'C13': 'X1E',
    'C11': 'P1P',
    'C12': 'P1S',
    'N1': 'A1 mini',
    'N2S': 'A1',
    'N6': 'X2D',
    'N7': 'P2S',
    'O1D': 'H2D',
    'O1E': 'H2D Pro',
    'O1S': 'H2S',
    'O1C': 'H2C',
}

_SERIAL_RE = re.compile(r'^[0-9A-Z]{15}$')


@dataclass
class DiscoveredPrinter:
    host: str
    name: str = ''
    model: str = ''
    serial: str = ''
    version: str = ''
    mode: str = ''
    source: str = ''

    @property
    def label(self) -> str:
        return self.name or (f'拓竹 {self.model}' if self.model else '拓竹打印机')

    def as_dict(self) -> dict:
        return asdict(self) | {'label': self.label}

    def fill_from(self, other: DiscoveredPrinter) -> bool:
        """用新信息补全空字段，返回是否有变化。"""
        changed = False
        for field in ('name', 'model', 'serial', 'version', 'mode'):
            if not getattr(self, field) and getattr(other, field):
                setattr(self, field, getattr(other, field))
                changed = True
        if other.source and other.source not in self.source:
            self.source = f'{self.source}+{other.source}' if self.source else other.source
            changed = True
        return changed


# ---------------------------------------------------------------------- 工具


def local_ipv4_addresses() -> list[str]:
    """本机的局域网 IPv4 地址（排除回环与链路本地）。"""
    addresses: set[str] = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addresses.add(info[4][0])
    except OSError:
        pass
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.connect(('223.5.5.5', 80))
        addresses.add(probe.getsockname()[0])
        probe.close()
    except OSError:
        pass
    return [ip for ip in addresses if not ip.startswith(('127.', '169.254.'))]


def subnet_hosts(ip: str, prefix: int = 24) -> list[str]:
    """返回 /24（可调）网段内的所有可用主机地址，跳过自身。"""
    try:
        network = ipaddress.ip_network(f'{ip}/{prefix}', strict=False)
    except ValueError:
        return []
    return [str(host) for host in network.hosts() if str(host) != ip]


def broadcast_addresses(ips: list[str], prefix: int = 24) -> list[str]:
    targets = {'255.255.255.255'}
    for ip in ips:
        try:
            network = ipaddress.ip_network(f'{ip}/{prefix}', strict=False)
        except ValueError:
            continue
        targets.add(str(network.broadcast_address))
    return sorted(targets)


def _parse_headers(raw: bytes) -> dict[str, str]:
    text = raw.decode('utf-8', 'ignore')
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines or 'HTTP' not in lines[0].upper():
        return {}
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if ':' not in line:
            continue
        key, value = line.split(':', 1)
        headers[key.strip().lower()] = value.strip()
    return headers


def _extract_serial(headers: dict[str, str]) -> str:
    usn = headers.get('usn', '')
    candidate = usn.split('::', 1)[0].strip() if usn else ''
    if _SERIAL_RE.match(candidate):
        return candidate
    for value in headers.values():
        match = re.search(r'\b[0-9A-Z]{15}\b', value)
        if match:
            return match.group(0)
    return ''


def _printer_from_headers(headers: dict[str, str], fallback_host: str, source: str) -> DiscoveredPrinter | None:
    if not headers:
        return None
    host = headers.get('location', '') or fallback_host
    host = host.replace('http://', '').replace('https://', '').split('/')[0].split(':')[0].strip()
    model_code = headers.get('devmodel.bambu.com', '')
    printer = DiscoveredPrinter(
        host=host,
        name=headers.get('devname.bambu.com', ''),
        model=MODEL_NAMES.get(model_code, model_code),
        serial=_extract_serial(headers),
        version=headers.get('devversion.bambu.com', ''),
        mode=headers.get('devconnect.bambu.com', ''),
        source=source,
    )
    if not printer.serial and not printer.model and 'bambu' not in ' '.join(headers.values()).lower():
        # 不是拓竹设备的普通 SSDP 回应
        return None
    return printer


def _new_socket(broadcast: bool = False) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if broadcast:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.settimeout(0.25)
    sock.bind(('', 0))
    return sock


def _collect(
    sock: socket.socket,
    deadline: float,
    source: str,
    on_found,
    seen: set[str],
    found: list[DiscoveredPrinter],
) -> None:
    while time.monotonic() < deadline:
        try:
            data, addr = sock.recvfrom(4096)
        except TimeoutError:
            continue
        except OSError:
            # Windows 上 ICMP 端口不可达会抛 WSAECONNRESET，忽略继续
            break
        printer = _printer_from_headers(_parse_headers(data), addr[0], source)
        if printer is None or not printer.host:
            continue
        seen.add(printer.host)
        if on_found:
            on_found(printer)
        found.append(printer)


# ---------------------------------------------------------------------- 三条通道


def ssdp_multicast(timeout: float = 3.0, on_found=None) -> list[DiscoveredPrinter]:
    """SSDP 组播，最常见的发现方式。"""
    sock = _new_socket()
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
    found: list[DiscoveredPrinter] = []
    seen: set[str] = set()
    try:
        for _ in range(3):
            for port in (SSDP_PORT, BAMBU_PORT):
                try:
                    sock.sendto(M_SEARCH.format(port=port).encode(), (SSDP_GROUP, port))
                except OSError:
                    pass
            time.sleep(0.12)
        _collect(sock, time.monotonic() + timeout, 'multicast', on_found, seen, found)
    finally:
        sock.close()
    logger.debug('SSDP 组播发现 %s 台', len(found))
    return found


def bambu_broadcast(timeout: float = 2.0, on_found=None) -> list[DiscoveredPrinter]:
    """向广播地址发 2021 端口的 M99999 探测包（Bambu 专有发现端口）。"""
    targets = broadcast_addresses(local_ipv4_addresses())
    sock = _new_socket(broadcast=True)
    found: list[DiscoveredPrinter] = []
    seen: set[str] = set()
    try:
        for _ in range(3):
            for target in targets:
                for port in (BAMBU_PORT, SSDP_PORT):
                    try:
                        payload = BAMBU_PROBE if port == BAMBU_PORT else M_SEARCH.format(port=port).encode()
                        sock.sendto(payload, (target, port))
                    except OSError:
                        pass
            time.sleep(0.12)
        _collect(sock, time.monotonic() + timeout, 'broadcast', on_found, seen, found)
    finally:
        sock.close()
    logger.debug('广播发现 %s 台', len(found))
    return found


def ssdp_unicast(hosts: list[str], timeout: float = 2.5, on_found=None) -> list[DiscoveredPrinter]:
    """逐个主机单播 M-SEARCH / M99999，绕过组播被屏蔽的交换机或 AP 隔离。"""
    if not hosts:
        return []
    sock = _new_socket()
    found: list[DiscoveredPrinter] = []
    seen: set[str] = set()
    try:
        for host in hosts:
            for port, payload in ((SSDP_PORT, M_SEARCH.format(port=SSDP_PORT)), (BAMBU_PORT, None)):
                data = payload.encode() if payload else BAMBU_PROBE
                try:
                    sock.sendto(data, (host, port))
                except OSError:
                    pass
        _collect(sock, time.monotonic() + timeout, 'unicast', on_found, seen, found)
    finally:
        sock.close()
    logger.debug('单播补扫发现 %s 台', len(found))
    return found


def _port_open(host: str, port: int = 990, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def tcp_probe(
    hosts: list[str],
    timeout: float = 2.5,
    on_found=None,
    should_stop=None,
    on_progress=None,
) -> list[DiscoveredPrinter]:
    """兜底：先快速筛出 990 端口开放的主机，再用证书 CN 认序列号。

    部分固件完全不响应 SSDP（例如 A1 系列），但 FTP 端口一定开着，
    证书 Issuer 是 BBL CA、CN 就是设备序列号，可信度足够高。
    """
    if not hosts:
        return []

    def alive(host: str) -> str | None:
        if should_stop and should_stop():
            return None
        return host if _port_open(host) else None

    open_hosts: list[str] = []
    with ThreadPoolExecutor(max_workers=64) as pool:
        for result in pool.map(alive, hosts):
            if result:
                open_hosts.append(result)

    if not open_hosts:
        return []

    if on_progress:
        on_progress(f'发现 {len(open_hosts)} 个 FTP 端口，正在读取证书…')

    found: list[DiscoveredPrinter] = []

    def check(host: str):
        if should_stop and should_stop():
            return None
        try:
            info = probe_serial(host, 990, timeout=timeout)
        except Exception:
            return None
        if not info.serial or 'BBL' not in (info.issuer or ''):
            return None
        return DiscoveredPrinter(host=host, serial=info.serial, source='tcp990')

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(check, host) for host in open_hosts]
        for future in as_completed(futures):
            if should_stop and should_stop():
                break
            printer = future.result()
            if printer is not None:
                if on_found:
                    on_found(printer)
                found.append(printer)
    logger.debug('TCP 990 补扫：%s 个开放端口，识别 %s 台', len(open_hosts), len(found))
    return found


# ---------------------------------------------------------------------- 汇总


class DiscoveryResult(dict):
    """host -> DiscoveredPrinter 的合并结果。"""


def _merge(target: dict[str, DiscoveredPrinter], printers: list[DiscoveredPrinter], on_found) -> None:
    for printer in printers:
        if not printer.host:
            continue
        existing = target.get(printer.host)
        if existing is None:
            target[printer.host] = printer
            continue
        if existing.fill_from(printer) and on_found:
            on_found(existing)


def discover(
    timeout: float = 3.0,
    on_found=None,
    on_progress=None,
    should_stop=None,
    deep_scan: bool = True,
) -> dict[str, DiscoveredPrinter]:
    """依次跑三条通道；都没结果时用 TCP 990 兜底。返回 host → 设备信息。"""
    printers: dict[str, DiscoveredPrinter] = {}
    ips = local_ipv4_addresses()
    hosts: list[str] = []
    for ip in ips:
        hosts.extend(subnet_hosts(ip))

    def progress(text: str) -> None:
        if on_progress:
            on_progress(text)

    progress('SSDP 组播搜索中…')
    _merge(printers, ssdp_multicast(min(timeout, 2.0), on_found), on_found)

    progress('2021 端口广播搜索中…')
    _merge(printers, bambu_broadcast(min(timeout, 1.2), on_found), on_found)

    if hosts and not (should_stop and should_stop()):
        progress(f'单播补扫 {len(hosts)} 个地址…')
        _merge(printers, ssdp_unicast(hosts, min(timeout, 1.2), on_found), on_found)

    if deep_scan and not printers and hosts and not (should_stop and should_stop()):
        progress('SSDP 无响应，改用 990 端口扫描…')
        _merge(
            printers,
            tcp_probe(hosts, 2.5, on_found, should_stop, on_progress=progress),
            on_found,
        )

    return dict(sorted(printers.items(), key=lambda item: tuple(int(p) for p in item[0].split('.'))))


class DiscoveryThread(QThread):
    """把发现过程放到后台线程，避免界面卡顿。"""

    found = pyqtSignal(object)
    progress = pyqtSignal(str)
    completed = pyqtSignal(dict)

    def __init__(self, timeout: float = 3.0, deep_scan: bool = True, parent=None):
        super().__init__(parent)
        self.timeout = timeout
        self.deep_scan = deep_scan
        self._stop = threading.Event()

    def cancel(self) -> None:
        self._stop.set()

    def run(self) -> None:  # noqa: D401 - QThread 入口
        try:
            result = discover(
                timeout=self.timeout,
                on_found=lambda printer: self.found.emit(printer.as_dict()),
                on_progress=self.progress.emit,
                should_stop=self._stop.is_set,
                deep_scan=self.deep_scan,
            )
        except Exception as exc:  # 发现失败不应影响主流程
            logger.warning('自动搜索失败：%s', exc)
            result = {}
        self.completed.emit({host: printer.as_dict() for host, printer in result.items()})
