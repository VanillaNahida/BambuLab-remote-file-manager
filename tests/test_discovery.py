import threading
import unittest
from unittest.mock import patch

from PyQt6.QtNetwork import QHostAddress

from src.core.certs import CertificateInfo
from src.core.discovery import _printer_hosts, discover


class DiscoveryTests(unittest.TestCase):
    @patch('src.core.discovery.QNetworkInterface')
    def test_mixed_network_interfaces(self, interfaces):
        interfaces.allAddresses.return_value = [QHostAddress('::1'), QHostAddress('10.1.2.4')]
        self.assertEqual(len(_printer_hosts('')), 253)

    @patch('src.core.discovery.local_ipv4_addresses', return_value=['10.1.2.4', '10.1.2.5', '127.0.0.1', '192.0.2.1'])
    def test_preferred_and_local_only(self, addresses):
        hosts = _printer_hosts('10.1.2.175')
        self.assertEqual(hosts[0], '10.1.2.175')
        self.assertEqual(len(hosts), 252)
        self.assertEqual(len(set(hosts)), 252)
        self.assertNotIn('10.1.2.4', hosts)
        self.assertNotIn('10.1.2.5', hosts)
        self.assertNotIn('192.0.2.2', _printer_hosts('192.0.2.2'))

    @patch('src.core.discovery._printer_hosts', return_value=['slow', 'printer', 'other', 'offline'])
    def test_first_printer_is_reported_before_completion(self, hosts):
        shown = threading.Event()
        seen = []

        def certificate(host, port, **kwargs):
            if host == 'slow':
                self.assertTrue(shown.wait(2))
                return CertificateInfo(serial='B', issuer='BBL CA')
            if host == 'offline':
                raise TimeoutError
            return CertificateInfo(serial='A', issuer='BBL CA' if host == 'printer' else 'Other')

        def found(printer):
            seen.append(printer.host)
            shown.set()

        with patch('src.core.discovery.probe_serial', side_effect=certificate) as probe:
            result = discover(on_found=found)
        self.assertEqual(seen, ['printer', 'slow'])
        self.assertEqual(list(result), seen)
        self.assertEqual(probe.call_count, 4)
        self.assertTrue(all(c.args[1] == 990 for c in probe.call_args_list))

    @patch('src.core.discovery._printer_hosts', return_value=['printer'])
    def test_cancel(self, hosts):
        with patch('src.core.discovery.probe_serial') as probe:
            self.assertEqual(discover(should_stop=lambda: True), {})
            probe.assert_not_called()
