"""通过局域网打印机的 FTPS 证书发现设备。"""

from __future__ import annotations

import threading
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass
from ipaddress import IPv4Network

from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtNetwork import QAbstractSocket, QNetworkInterface

from src.core.certs import probe_serial
from src.utils.logger import get_logger

logger = get_logger('printer.discovery')

_LAN = tuple(IPv4Network(cidr) for cidr in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))


@dataclass
class DiscoveredPrinter:
    host: str
    serial: str

    def as_dict(self) -> dict:
        return asdict(self)


def local_ipv4_addresses() -> list[str]:
    return [
        addr.toString()
        for addr in QNetworkInterface.allAddresses()
        if addr.protocol() == QAbstractSocket.NetworkLayerProtocol.IPv4Protocol
    ]


def _printer_hosts(preferred_host: str) -> list[str]:
    local = set(local_ipv4_addresses())
    hosts = {}
    visited = set()
    for ip in sorted(local):
        subnet = IPv4Network(f'{ip}/24', strict=False)
        if subnet in visited or not any(subnet.subnet_of(network) for network in _LAN):
            continue
        visited.add(subnet)
        for host in subnet.hosts():
            if str(host) not in local:
                hosts[str(host)] = None
    # 只调整本网段内的查找顺序，不向用户输入的任意地址发起连接。
    if preferred_host in hosts:
        del hosts[preferred_host]
        return [preferred_host, *hosts]
    return list(hosts)


def _identify(host: str, timeout: float) -> DiscoveredPrinter | None:
    try:
        info = probe_serial(host, 990, timeout=timeout, connect_timeout=0.35)
    except OSError:
        return None
    if info.serial and 'BBL' in info.issuer:
        return DiscoveredPrinter(host, info.serial)
    return None


def discover(
    timeout: float = 2.5,
    on_found=None,
    on_progress=None,
    should_stop=None,
    preferred_host: str = '',
) -> dict[str, DiscoveredPrinter]:
    """每台设备只连接一次，握手成功就把打印机交给界面。"""
    hosts = _printer_hosts(preferred_host)
    printers = {}
    if not hosts or (should_stop and should_stop()):
        return printers
    if on_progress:
        on_progress('正在查找局域网中的拓竹打印机…')

    pool = ThreadPoolExecutor(max_workers=64)
    try:
        pending = {pool.submit(_identify, host, timeout) for host in hosts}
        while pending:
            done, pending = wait(pending, timeout=0.05, return_when=FIRST_COMPLETED)
            if should_stop and should_stop():
                break
            for future in done:
                printer = future.result()
                if printer:
                    printers[printer.host] = printer
                    if on_found:
                        on_found(printer)
    finally:
        # 已发出的连接自行超时，选中设备或取消时无需等待它们。
        pool.shutdown(wait=False, cancel_futures=True)
    return printers


class DiscoveryThread(QThread):
    """把发现过程放到后台线程，避免界面卡顿。"""

    found = pyqtSignal(object)
    progress = pyqtSignal(str)
    completed = pyqtSignal(dict)

    def __init__(self, preferred_host: str = '', parent=None):
        super().__init__(parent)
        self.preferred_host = preferred_host
        self._stop = threading.Event()

    def cancel(self) -> None:
        self._stop.set()

    def run(self) -> None:  # noqa: D401 - QThread 入口
        try:
            result = discover(
                preferred_host=self.preferred_host,
                on_found=lambda printer: self.found.emit(printer.as_dict()),
                on_progress=self.progress.emit,
                should_stop=self._stop.is_set,
            )
        except Exception as exc:  # 发现失败不应影响主流程
            logger.warning('自动搜索失败：%s', exc)
            result = {}
        self.completed.emit({host: printer.as_dict() for host, printer in result.items()})
