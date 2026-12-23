import ftplib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from src.core.ftp_client import BambuFtpClient, BambuFtpError, RetryExhausted, TransferCancelled
from src.core.printer import PrinterMonitor
from src.core.transfer import TransferManager, TransferTask


class RetryTests(unittest.TestCase):
    def setUp(self):
        factory = patch('src.core.ftp_client.ImplicitFTP_TLS')
        self.ftp = factory.start()
        self.addCleanup(factory.stop)
        self.client = BambuFtpClient('printer', 'test')
        self.client.cancel.wait = Mock(return_value=False)

    def test_refused(self):
        self.ftp.return_value.connect.side_effect = ConnectionRefusedError(10061, 'refused')
        with self.assertRaisesRegex(RetryExhausted, '重试 3 次'):
            self.client.connect()
        self.assertEqual(self.ftp.call_count, 4)
        self.assertEqual(self.client.cancel.wait.call_args_list, [call(2), call(5), call(10)])
        self.assertFalse(self.client.connected)

    def test_bad_access_code(self):
        self.ftp.return_value.login.side_effect = ftplib.error_perm('530 denied')
        with self.assertRaisesRegex(BambuFtpError, '访问码'):
            self.client.connect()
        self.client.cancel.wait.assert_not_called()

    def test_list_wrapped_reset(self):
        old, new = Mock(), Mock()
        self.ftp.side_effect = [old, new]
        old.mlsd.side_effect = ftplib.error_perm('502 unsupported')
        old.retrlines.side_effect = OSError(10054, 'reset')
        new.mlsd.return_value = [('song', {})]
        self.assertEqual(self.client.list_dir('/MIDI音乐')[0].name, 'song')
        old.close.assert_called_once()
        new.mlsd.assert_called_once_with('/MIDI音乐')

    def test_cancel_wait(self):
        self.ftp.return_value.voidcmd.side_effect = EOFError
        self.client.cancel.wait.return_value = True
        with self.assertRaises(TransferCancelled):
            self.client.check_connection()
        self.assertEqual(self.ftp.call_count, 1)

    def test_heartbeat_budget_includes_failed_reconnects(self):
        self.ftp.return_value.voidcmd.side_effect = EOFError
        self.ftp.return_value.connect.side_effect = [None, ConnectionRefusedError, EOFError, TimeoutError]
        with self.assertRaises(RetryExhausted):
            self.client.check_connection()
        self.assertEqual(self.ftp.call_count, 4)

    def test_download(self):
        def partial(command, callback, **kwargs):
            callback(b'ab')
            raise EOFError

        old, new = Mock(), Mock()
        self.ftp.side_effect = [old, new]
        old.retrbinary.side_effect = partial
        new.retrbinary.side_effect = lambda cmd, cb, **kw: cb(b'abc')
        task = TransferTask(1, 'download', 'test', '/test', 'test', done=10)
        progress = TransferManager._progress_cb(Mock(), task)
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'test'
            self.client.download_file('/test', str(target), progress, 3)
            self.assertEqual(target.read_bytes(), b'abc')
            self.assertEqual(task.done, 13)

    def test_upload(self):
        old, new = Mock(), Mock()
        self.ftp.side_effect = [old, new]
        old.storbinary.side_effect = EOFError
        new.storbinary.side_effect = lambda cmd, stream, **kw: self.assertEqual(stream.read(), b'abc')
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'test'
            source.write_bytes(b'abc')
            self.assertEqual(self.client.upload_file(str(source), '/test'), 3)
        new.storbinary.assert_called_once()

    def test_mqtt_warns_once_per_outage(self):
        monitor = PrinterMonitor()
        client = monitor._client = Mock()
        warnings = []
        monitor.retryFailed.connect(warnings.append)
        for count in (1, 2):
            monitor._on_connect(client, None, None, 0)
            monitor._on_disconnect(client, None, None, 1)
            for _ in range(2):
                monitor._on_connect_fail(client, None)
            self.assertEqual(len(warnings), count - 1)
            for _ in range(3):
                monitor._on_connect_fail(client, None)
            self.assertEqual(len(warnings), count)
