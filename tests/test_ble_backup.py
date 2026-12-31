"""Offline tests with synthetic identity, pages and updater responses."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

import ble_backup as backup
from ble_reader import read_twice


ADDRESS = bytes.fromhex('02 11 22 33 44 55')
KEY = bytes(range(32))
INFO = (b'Device: BLE113-A-M256K\r\nAddress: 02:11:22:33:44:55\r\n'
        b'Serial number: SAMPLE123456\r\nLicense key: ' + KEY.hex().encode() + b'\r\n')
IMAGE = (ADDRESS[::-1] + KEY).ljust(backup.SIZE, b'\xff')


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        self.api.BleFlash.enum_ebs.return_value = [
            SimpleNamespace(ebStr='CC Debugger', chipStr='CC2541')]
        self.unit = self.api.BleFlash.return_value
        self.unit.is_debug_locked.return_value = False
        self.chip = self.unit.chip
        self.chip.GetFlashPageCount.return_value = 128
        self.chip.GetFlashPageSize.return_value = 2048
        self.chip.ReadFlashPageStr.side_effect = self.page

    @staticmethod
    def page(index):
        return IMAGE[index * 2048:(index + 1) * 2048]

    def test_all_pages_read_twice_in_one_connection(self):
        self.assertEqual(read_twice(self.api), IMAGE)
        self.assertEqual(self.chip.method_calls,
                         [call.GetFlashPageCount(), call.GetFlashPageSize()] +
                         [call.ReadFlashPageStr(i) for i in range(128)] * 2)
        self.unit.connect.assert_called_once()
        self.unit.disconnect.assert_called_once()

    def test_ambiguous_or_wrong_target(self):
        for devices in ([], [Mock(), Mock()], [SimpleNamespace(ebStr='CC Debugger', chipStr='CC2540')]):
            self.api.BleFlash.enum_ebs.return_value = devices
            with self.assertRaises(RuntimeError):
                read_twice(self.api)
        self.unit.connect.assert_not_called()

    def test_locked_or_wrong_size(self):
        self.unit.is_debug_locked.return_value = True
        with self.assertRaisesRegex(RuntimeError, 'protection'):
            read_twice(self.api)
        self.unit.is_debug_locked.return_value = False
        self.chip.GetFlashPageCount.return_value = 64
        with self.assertRaisesRegex(RuntimeError, '256 KiB'):
            read_twice(self.api)
        self.chip.ReadFlashPageStr.assert_not_called()
        self.assertEqual(self.unit.disconnect.call_count, 2)

    def test_short_or_inconsistent_read(self):
        self.chip.ReadFlashPageStr.side_effect = [b'bad']
        with self.assertRaisesRegex(RuntimeError, 'Short read'):
            read_twice(self.api)
        self.chip.ReadFlashPageStr.side_effect = [self.page(i) for i in range(128)] + [b'x' * 2048]
        with self.assertRaisesRegex(RuntimeError, 'differs'):
            read_twice(self.api)
        self.assertEqual(self.unit.disconnect.call_count, 2)


class BackupTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cli = self.root / 'test-cli'
        self.cli.write_bytes(b'test')
        self.parent = self.root / 'backups'
        self.enterContext(patch.object(backup, 'CLI_SHA256', backup.digest(b'test')))
        self.info = self.enterContext(patch.object(backup, 'info', return_value=INFO))
        self.reader = self.enterContext(patch.object(
            backup, 'read_flash', side_effect=lambda cli, path: path.write_bytes(IMAGE)))

    def test_capture_then_verify_offline(self):
        first = backup.backup(self.cli, self.parent)
        second = backup.backup(self.cli, self.parent)
        self.assertNotEqual(first, second)
        self.assertEqual(backup.verify(first), backup.digest(IMAGE))
        self.assertEqual(self.info.call_count, 4)
        self.assertEqual(self.reader.call_count, 2)
        (first / 'ble-flash.bin').write_bytes(IMAGE[:-1] + b'x')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            backup.verify(first)
        (second / 'ble-identity.txt').write_bytes(INFO.replace(b'SAMPLE', b'MODIFY'))
        with self.assertRaisesRegex(ValueError, 'checksum'):
            backup.verify(second)

    def test_target_swap_or_missing_identity_in_image_leaves_no_backup(self):
        self.info.side_effect = [INFO, INFO.replace(b'SAMPLE', b'SWITCH')]
        with self.assertRaisesRegex(ValueError, 'changed'):
            backup.backup(self.cli, self.parent)
        self.info.side_effect = None
        self.reader.side_effect = lambda cli, path: path.write_bytes(b'\xff' * backup.SIZE)
        with self.assertRaisesRegex(ValueError, 'identity'):
            backup.backup(self.cli, self.parent)
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_rejects_bad_identity(self):
        for bad in (INFO.replace(b'M256K', b'M128K'), INFO.split(b'License')[0],
                    INFO + INFO, INFO.replace(KEY.hex().encode(), b'f' * 64)):
            with self.assertRaises(ValueError):
                backup.validate_identity(bad)

    def test_refuses_other_runtime_and_output_inside_checkout(self):
        with self.assertRaises(ValueError):
            backup.backup(self.cli, backup.HERE / 'private')
        self.cli.write_bytes(b'unexpected')
        with self.assertRaises(ValueError):
            backup.backup(self.cli, self.parent)
        self.info.assert_not_called()
        self.reader.assert_not_called()
