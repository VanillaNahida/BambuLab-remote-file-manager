"""拓竹打印机 FTP 客户端。

打印机在 990 端口提供**隐式 FTPS**（TCP 建连后立即 TLS，不使用 AUTH TLS），
账号固定 bblp，密码即屏幕上显示的 8 位访问码，数据通道需要 PBSZ 0 / PROT P。
"""

from __future__ import annotations

import errno
import ftplib
import logging
import os
import posixpath
import re
import ssl
import threading
import time
from dataclasses import dataclass
from functools import wraps

from src.core.certs import CertificateInfo, certificate_from_socket

RETRY_DELAYS = (2, 5, 10)
logger = logging.getLogger('ftp.client')

DEFAULT_PORT = 990
FTP_USER = 'bblp'
BLOCK_SIZE = 64 * 1024

# 部分旧固件只协商到 TLS1.2 + 较弱的加密套件
_SECLEVEL_CIPHERS = 'DEFAULT:@SECLEVEL=1'
_CERT_ACCEPT = ssl.CERT_NONE


class BambuFtpError(Exception):
    """可直接展示给用户的 FTP 错误。"""


class RetryExhausted(BambuFtpError):
    """重连次数已用完。"""


def is_disconnect(exc: Exception) -> bool:
    while isinstance(exc, BambuFtpError) and exc.__cause__:
        exc = exc.__cause__
    if isinstance(exc, (ConnectionError, EOFError, TimeoutError, ssl.SSLError)):
        return True
    if isinstance(exc, ftplib.error_temp):
        return str(exc).startswith(('421', '425', '426'))
    return isinstance(exc, OSError) and exc.errno in {
        errno.ENETDOWN,
        errno.ENETUNREACH,
        errno.EHOSTUNREACH,
        errno.ENOTCONN,
        10050,
        10051,
        10053,
        10054,
        10057,
        10060,
        10061,
        10065,
    }


def retry_connection(operation):
    """仅用于可以从头执行的操作。每次重连和重做共用一次机会。"""

    @wraps(operation)
    def run(self, *args, **kwargs):
        for attempt in range(len(RETRY_DELAYS) + 1):
            if self.cancel.is_set():
                raise TransferCancelled
            try:
                return operation(self, *args, **kwargs)
            except Exception as exc:
                if not is_disconnect(exc):
                    raise
                self.close()
                reason = str(exc) or '打印机关闭了连接'
                if attempt == len(RETRY_DELAYS):
                    raise RetryExhausted(f'已重试 {attempt} 次仍失败，请检查打印机和网络。{reason}') from exc
                delay = RETRY_DELAYS[attempt]
                logger.warning(
                    'FTPS %s 失败，%s 秒后重试 %s/%s：%s',
                    operation.__name__,
                    delay,
                    attempt + 1,
                    len(RETRY_DELAYS),
                    reason,
                )
                if self.cancel.wait(delay):
                    raise TransferCancelled from None

    return run


class TransferCancelled(Exception):
    """用户在传输过程中取消。"""


@dataclass(slots=True)
class RemoteEntry:
    """打印机上的一个文件或目录。"""

    name: str
    path: str
    is_dir: bool = False
    size: int = 0
    mtime: float | None = None

    def as_dict(self) -> dict:
        return {
            'name': self.name,
            'path': self.path,
            'is_dir': self.is_dir,
            'size': self.size,
            'mtime': self.mtime,
        }


def normalize_remote(path: str | None) -> str:
    """统一成 /a/b 形式的绝对路径。"""
    if not path:
        return '/'
    path = str(path).replace('\\', '/').strip()
    if not path.startswith('/'):
        path = '/' + path
    normalized = posixpath.normpath(path)
    if not normalized.startswith('/'):
        normalized = '/' + normalized
    return normalized


def join_remote(parent: str, name: str) -> str:
    return normalize_remote(posixpath.join(normalize_remote(parent), name))


def _parse_mlsd_modify(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return time.mktime(time.strptime(value[:14], '%Y%m%d%H%M%S'))
    except (ValueError, OverflowError):
        return None


_LIST_LINE = re.compile(
    r'^(?P<perm>[bcdlps-][rwxstST-]{9})\s+\d+\s+\S+\s+\S+\s+(?P<size>\d+)\s+'
    r'(?P<date>[A-Za-z]{3}\s+\d{1,2}\s+(?:\d{1,2}:\d{2}|\d{4}))\s+(?P<name>.+)$'
)


def _parse_list_date(value: str) -> float | None:
    try:
        if ':' in value:
            parsed = time.strptime(f'{time.strftime("%Y")} {value}', '%Y %b %d %H:%M')
        else:
            parsed = time.strptime(value, '%b %d %Y')
        return time.mktime(parsed)
    except (ValueError, OverflowError):
        return None


class _TLSDataConnection:
    """数据通道包装。

    Python 的 ftplib 在传输结束时会调用 SSLSocket.unwrap() 等待对端 close_notify，
    而拓竹的 FTP 服务端不回这个包，会一直卡到 socket 超时（一次 20 秒）。
    这里换成一个短超时的优雅关闭：close_notify 照发，但不等回包。
    """

    def __init__(self, sock: ssl.SSLSocket):
        self._sock = sock

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def __getattr__(self, name):
        return getattr(self._sock, name)

    def close(self) -> None:
        try:
            self._sock.settimeout(0.4)
            self._sock.unwrap()
        except Exception:
            pass
        finally:
            try:
                self._sock.close()
            except Exception:
                pass


class ImplicitFTP_TLS(ftplib.FTP_TLS):
    """把控制通道改成隐式 TLS：socket 一建立就套上 SSL。"""

    def __init__(self, *args, **kwargs):
        self._sock: ssl.SSLSocket | None = None
        super().__init__(*args, **kwargs)

    @property
    def sock(self):
        return self._sock

    @sock.setter
    def sock(self, value):
        if value is not None and not isinstance(value, ssl.SSLSocket):
            value = self.context.wrap_socket(value, server_hostname=self.host or None)
        self._sock = value

    def ntransfercmd(self, cmd, rest=None):
        """数据通道同样使用 TLS，并复用控制通道的会话（部分 FTP 服务端强制要求）。"""
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p and conn is not None:
            session = getattr(self.sock, 'session', None)
            try:
                conn = self.context.wrap_socket(conn, server_hostname=self.host, session=session)
            except (ssl.SSLError, OSError) as exc:
                try:
                    conn.close()
                except OSError:
                    pass
                raise BambuFtpError(f'数据通道 TLS 协商失败：{exc}') from exc
            return _TLSDataConnection(conn), size
        return conn, size


class BambuFtpClient:
    """一次连接、串行使用；一个实例只在一个线程里操作。"""

    def __init__(self, host: str, access_code: str, port: int = DEFAULT_PORT, timeout: float = 20.0):
        self.cancel = threading.Event()
        self.host = host.strip()
        self.access_code = access_code.strip()
        self.port = int(port)
        self.timeout = timeout
        self.certificate = CertificateInfo()
        self._ftp: ImplicitFTP_TLS | None = None
        self._supports_mlsd: bool | None = None

    # ------------------------------------------------------------------ 连接

    @retry_connection
    def connect(self) -> None:
        self._connect_once()

    @retry_connection
    def check_connection(self) -> None:
        try:
            self._ensure().voidcmd('NOOP')
        except ftplib.error_perm as exc:
            if not str(exc).startswith(('500', '502', '504')):
                raise BambuFtpError(self._explain(exc)) from exc

    def _connect_once(self) -> None:
        self.close()

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = _CERT_ACCEPT
        try:
            context.set_ciphers(_SECLEVEL_CIPHERS)
        except ssl.SSLError:
            pass

        ftp = ImplicitFTP_TLS(context=context, timeout=self.timeout)
        ftp.encoding = 'utf-8'
        try:
            ftp.connect(self.host, self.port, timeout=self.timeout)
            ftp.login(FTP_USER, self.access_code)
            ftp.prot_p()
            ftp.set_pasv(True)
        except ftplib.error_perm as exc:
            self._safe_close(ftp)
            raise BambuFtpError(self._explain(exc)) from exc
        except TimeoutError as exc:
            self._safe_close(ftp)
            raise BambuFtpError(
                f'连接超时：{self.host}:{self.port} 无响应，请确认打印机已开机并开启「局域网模式」'
            ) from exc
        except (ConnectionRefusedError, OSError) as exc:
            self._safe_close(ftp)
            raise BambuFtpError(f'无法连接 {self.host}:{self.port}（{exc}）。请确认打印机已开启「局域网模式」') from exc
        except (EOFError, ftplib.Error):
            self._safe_close(ftp)
            raise

        self._ftp = ftp
        peer = ftp.sock
        self.certificate = certificate_from_socket(peer) if isinstance(peer, ssl.SSLSocket) else CertificateInfo()

    def close(self) -> None:
        if self._ftp is not None:
            self._safe_close(self._ftp)
            self._ftp = None
        self._supports_mlsd = None

    @staticmethod
    def _safe_close(ftp: ftplib.FTP_TLS) -> None:
        try:
            ftp.close()
        except Exception:
            pass

    @property
    def connected(self) -> bool:
        return self._ftp is not None

    @property
    def serial(self) -> str:
        return self.certificate.serial

    def _ensure(self) -> ftplib.FTP_TLS:
        if self._ftp is None:
            self._connect_once()
        assert self._ftp is not None
        return self._ftp

    def _explain(self, exc: Exception) -> str:
        text = str(exc)
        if text.startswith('530'):
            return '访问码错误，或打印机未开启「局域网模式」（访问码在打印机 设置 → 局域网 中查看）'
        if text.startswith('550'):
            return '目标不存在，或当前账号没有权限'
        return f'打印机返回错误：{text}'

    # ------------------------------------------------------------------ 目录

    @retry_connection
    def list_dir(self, path: str) -> list[RemoteEntry]:
        """列目录，优先 MLSD，失败回退 LIST 文本解析。"""
        path = normalize_remote(path)
        ftp = self._ensure()

        if self._supports_mlsd is not False:
            try:
                entries = self._list_mlsd(ftp, path)
                self._supports_mlsd = True
                return _sort_entries(entries)
            except ftplib.error_perm as exc:
                if not str(exc).startswith(('500', '501', '502', '504')):
                    raise BambuFtpError(self._explain(exc)) from exc
                self._supports_mlsd = False
            except ftplib.error_temp as exc:
                raise BambuFtpError(f'读取目录失败：{exc}') from exc

        try:
            return _sort_entries(self._list_text(ftp, path))
        except ftplib.error_perm as exc:
            raise BambuFtpError(self._explain(exc)) from exc
        except (ftplib.Error, OSError) as exc:
            raise BambuFtpError(f'读取目录失败：{exc}') from exc

    def _list_mlsd(self, ftp: ftplib.FTP_TLS, path: str) -> list[RemoteEntry]:
        entries: list[RemoteEntry] = []
        for name, facts in ftp.mlsd(path):
            if name in ('.', '..'):
                continue
            kind = facts.get('type', 'file')
            is_dir = kind in ('dir', 'cdir', 'pdir')
            entries.append(
                RemoteEntry(
                    name=name,
                    path=join_remote(path, name),
                    is_dir=is_dir,
                    size=0 if is_dir else _to_int(facts.get('size')),
                    mtime=_parse_mlsd_modify(facts.get('modify')),
                )
            )
        return entries

    def _list_text(self, ftp: ftplib.FTP_TLS, path: str) -> list[RemoteEntry]:
        lines: list[str] = []
        ftp.retrlines(f'LIST {path}', lines.append)
        entries: list[RemoteEntry] = []
        for line in lines:
            match = _LIST_LINE.match(line.strip())
            if not match:
                continue
            name = match.group('name')
            if name in ('.', '..'):
                continue
            is_dir = match.group('perm').startswith('d')
            entries.append(
                RemoteEntry(
                    name=name,
                    path=join_remote(path, name),
                    is_dir=is_dir,
                    size=0 if is_dir else _to_int(match.group('size')),
                    mtime=_parse_list_date(match.group('date')),
                )
            )
        return entries

    @retry_connection
    def mkdir(self, path: str) -> None:
        ftp = self._ensure()
        try:
            ftp.mkd(normalize_remote(path))
        except ftplib.error_perm as exc:
            # 目录已存在视为成功
            if not str(exc).startswith('550'):
                raise BambuFtpError(self._explain(exc)) from exc

    def ensure_remote_dir(self, path: str) -> None:
        """逐级创建目录（已存在不报错）。"""
        path = normalize_remote(path)
        if path == '/':
            return
        current = '/'
        for part in [p for p in path.split('/') if p]:
            current = join_remote(current, part)
            self.mkdir(current)

    def rename(self, src: str, dst: str) -> None:
        ftp = self._ensure()
        try:
            ftp.rename(normalize_remote(src), normalize_remote(dst))
        except ftplib.error_perm as exc:
            raise BambuFtpError(self._explain(exc)) from exc

    def delete_file(self, path: str) -> None:
        ftp = self._ensure()
        try:
            ftp.delete(normalize_remote(path))
        except ftplib.error_perm as exc:
            raise BambuFtpError(self._explain(exc)) from exc

    def remove_tree(self, path: str, on_item=None) -> int:
        """递归删除目录，返回删除的文件数量。"""
        path = normalize_remote(path)
        count = 0
        for entry in self.list_dir(path):
            if entry.is_dir:
                count += self.remove_tree(entry.path, on_item)
            else:
                self.delete_file(entry.path)
                count += 1
                if on_item:
                    on_item(count)
        try:
            ftp = self._ensure()
            ftp.rmd(path)
        except ftplib.error_perm as exc:
            raise BambuFtpError(self._explain(exc)) from exc
        return count

    def remove_path(self, path: str, is_dir: bool, on_item=None) -> int:
        if is_dir:
            return self.remove_tree(path, on_item)
        self.delete_file(path)
        if on_item:
            on_item(1)
        return 1

    # ------------------------------------------------------------------ 传输

    @retry_connection
    def upload_file(self, local_path: str, remote_path: str, on_progress=None) -> int:
        """上传单个文件，返回字节数。"""
        ftp = self._ensure()
        remote_path = normalize_remote(remote_path)
        total = os.path.getsize(local_path)
        sent = 0

        def callback(block: bytes) -> None:
            nonlocal sent
            sent += len(block)
            if on_progress:
                on_progress(len(block), sent, total)

        try:
            with open(local_path, 'rb') as handle:
                ftp.storbinary(f'STOR {remote_path}', handle, blocksize=BLOCK_SIZE, callback=callback)
        except ftplib.error_perm as exc:
            raise BambuFtpError(self._explain(exc)) from exc
        return total

    @retry_connection
    def download_file(self, remote_path: str, local_path: str, on_progress=None, total_hint: int | None = None) -> int:
        """下载单个文件到本地路径，返回字节数。"""
        ftp = self._ensure()
        remote_path = normalize_remote(remote_path)
        total = total_hint if total_hint is not None else (self._size_once(remote_path) or 0)
        received = 0
        os.makedirs(os.path.dirname(os.path.abspath(local_path)) or '.', exist_ok=True)

        def callback(block: bytes) -> None:
            nonlocal received
            handle.write(block)
            received += len(block)
            if on_progress:
                on_progress(len(block), received, total)

        tmp_path = local_path + '.part'
        try:
            with open(tmp_path, 'wb') as handle:
                ftp.retrbinary(f'RETR {remote_path}', callback, blocksize=BLOCK_SIZE)
            os.replace(tmp_path, local_path)
        except ftplib.error_perm as exc:
            _remove_if_exists(tmp_path)
            raise BambuFtpError(self._explain(exc)) from exc
        except Exception:
            _remove_if_exists(tmp_path)
            raise
        return received

    @retry_connection
    def size_of(self, path: str) -> int | None:
        return self._size_once(path)

    def _size_once(self, path: str) -> int | None:
        ftp = self._ensure()
        try:
            return ftp.size(normalize_remote(path))
        except (ftplib.Error, OSError) as exc:
            if is_disconnect(exc):
                raise
            return None

    def walk_remote(self, path: str, limit: int = 50000) -> list[RemoteEntry]:
        """递归收集目录下所有文件（不含目录本身）。"""
        files: list[RemoteEntry] = []
        stack = [normalize_remote(path)]
        while stack:
            current = stack.pop()
            for entry in self.list_dir(current):
                if entry.is_dir:
                    stack.append(entry.path)
                else:
                    files.append(entry)
                if len(files) > limit:
                    raise BambuFtpError(f'目录内文件超过 {limit} 个，请分批下载')
        return files


def _to_int(value) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _remove_if_exists(path: str) -> None:
    try:
        os.remove(path)
    except OSError:
        pass


def _sort_entries(entries: list[RemoteEntry]) -> list[RemoteEntry]:
    """目录在前，其余按名称不区分大小写排序。"""
    return sorted(entries, key=lambda item: (not item.is_dir, item.name.lower()))
