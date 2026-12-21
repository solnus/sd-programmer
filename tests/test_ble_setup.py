"""Offline tests. Never run a real updater or connect a debugger."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QProcess, QTimer
from PyQt5.QtWidgets import QApplication, QDialogButtonBox

import ble_tool as tool
import ble_setup
from smartdrivebluetooth import SmartDriveBluetooth


class UpdaterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        folders = patch.object(tool, 'download_folders', return_value=[self.root])
        folders.start()
        self.addCleanup(folders.stop)
        for name, path in [('SDK_SIZE', 3), ('SDK_SHA256', hashlib.sha256(b'sdk').hexdigest()),
                           ('SYSTEM', self.root / 'system.exe'),
                           ('LOCAL', self.root / 'user cache')]:
            override = patch.object(tool, name, path)
            override.start()
            self.addCleanup(override.stop)

    def test_use_system_or_cached_cli_without_download(self):
        tool.LOCAL.mkdir()
        local = tool.LOCAL / tool.CLI
        local.touch()
        with patch.object(tool, 'download') as download:
            self.assertEqual(tool.ensure_updater(), local)
            tool.SYSTEM.touch()
            self.assertEqual(tool.ensure_updater(), tool.SYSTEM)
            download.assert_not_called()

    def test_wrong_local_installer_rejected_before_extraction(self):
        wrong = self.root / tool.SDK_NAME
        wrong.write_bytes(b'not the installer')
        with patch.object(tool.sys, 'platform', 'win32'), patch.object(tool, 'extract_cli') as extract, \
                patch.object(tool.webbrowser, 'open') as browser:
            with self.assertRaises(tool.InstallerNeeded):
                tool.ensure_updater(wrong)
            browser.assert_not_called()
            extract.assert_not_called()
            self.assertFalse(tool.LOCAL.exists())

    def test_verify_extractor_archive_before_launch(self):
        def download(url, dest, limit):
            self.assertEqual(url, tool.EXTRACT_URL)
            dest.write_bytes(b'tampered zip')

        sdk = self.root / tool.SDK_NAME
        sdk.write_bytes(b'sdk')
        with patch.object(tool.sys, 'platform', 'win32'), \
                patch.object(tool, 'download', download), patch.object(tool.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'innoextract'):
                tool.ensure_updater()
            self.assertFalse(tool.LOCAL.exists())
            run.assert_not_called()

    def test_discovery_ignores_incomplete_wrong_and_unrelated_files(self):
        download = self.root / tool.SDK_NAME
        download.write_bytes(b'bad')
        (self.root / (tool.SDK_NAME + '.crdownload')).write_bytes(b'sdk')
        (self.root / 'unrelated.exe').write_bytes(b'sdk')
        search = tool.InstallerSearch()
        self.assertIsNone(search.find())
        copy = self.root / (download.stem + ' (2).exe')
        copy.write_bytes(b's')
        self.assertIsNone(search.find())
        copy.write_bytes(b'sdk')
        self.assertEqual(search.find(), copy)

    def test_existing_sdk_skips_browser_and_picker(self):
        sdk = self.root / tool.SDK_NAME
        sdk.write_bytes(b'sdk')
        with patch.object(ble_setup.QDesktopServices, 'openUrl') as browser, \
                patch.object(ble_setup, 'pick_file') as pick, \
                patch.object(tool.webbrowser, 'open') as command_browser:
            self.assertEqual(ble_setup.browser_installer(None), sdk)
            self.assertEqual(tool.browser_installer(), sdk)
            browser.assert_not_called()
            command_browser.assert_not_called()
            pick.assert_not_called()

    @patch('builtins.print')
    def test_cli_waits_for_browser_or_times_out(self, _print):
        sdk = self.root / tool.SDK_NAME
        with patch.object(tool.webbrowser, 'open', return_value=True) as browser, \
                patch.object(tool.time, 'sleep', side_effect=lambda _: sdk.write_bytes(b'sdk')):
            self.assertEqual(tool.browser_installer(), sdk)
            browser.assert_called_once_with(tool.SDK_URL)
        with patch.object(tool, 'download_folders', return_value=[]), \
                patch.object(tool.webbrowser, 'open', return_value=True), \
                patch.object(tool.time, 'monotonic', side_effect=[0, 181]):
            with self.assertRaisesRegex(tool.InstallerNeeded, 'Timed out'):
                tool.browser_installer()

    def test_no_default_browser_offers_a_saved_copy(self):
        sdk = self.root / 'elsewhere' / tool.SDK_NAME
        with patch.object(ble_setup.QDesktopServices, 'openUrl', return_value=False), \
                patch.object(ble_setup.QMessageBox, 'warning'), \
                patch.object(ble_setup, 'pick_file', return_value=sdk) as pick:
            self.assertEqual(ble_setup.browser_installer(None), sdk)
            pick.assert_called_once_with(None)
        with patch.object(tool.webbrowser, 'open', return_value=False), patch('builtins.print'):
            with self.assertRaisesRegex(tool.InstallerNeeded, 'default browser'):
                tool.browser_installer()

    def test_browser_download_continues_without_a_file_picker(self):
        chosen = self.root / tool.SDK_NAME

        def open_url(url):
            self.assertEqual(url.toString(), tool.SDK_URL)
            QTimer.singleShot(30, lambda: chosen.write_bytes(b'sdk'))
            return True

        timeout = QTimer()
        timeout.timeout.connect(lambda: QApplication.activeModalWidget().reject())
        timeout.start(4000)
        self.addCleanup(timeout.stop)
        with patch.object(tool, 'ensure_updater', return_value=tool.SYSTEM) as install, \
                patch.object(ble_setup.QDesktopServices, 'openUrl', side_effect=open_url), \
                patch.object(ble_setup, 'pick_file') as picker:
            self.assertEqual(ble_setup.choose_updater(None), tool.SYSTEM)
            install.assert_called_once_with(chosen)
            picker.assert_not_called()

    def test_choose_custom_file_and_cancel(self):
        chosen = self.root / 'custom name.exe'

        def click(role):
            box = QApplication.activeModalWidget().findChild(QDialogButtonBox)
            next(b for b in box.buttons() if box.buttonRole(b) == role).click()

        with patch.object(ble_setup.QDesktopServices, 'openUrl', return_value=True), \
                patch.object(ble_setup.QFileDialog, 'getOpenFileName', return_value=(str(chosen), '')) as picker, \
                patch.object(tool, 'ensure_updater', return_value=tool.SYSTEM) as install:
            QTimer.singleShot(20, lambda: click(QDialogButtonBox.RejectRole))
            self.assertIsNone(ble_setup.choose_updater(None))
            picker.assert_not_called()
            install.assert_not_called()
            QTimer.singleShot(20, lambda: click(QDialogButtonBox.AcceptRole))
            self.assertEqual(ble_setup.choose_updater(None), tool.SYSTEM)
            install.assert_called_once_with(chosen)

    def test_missing_cli_or_firmware_never_starts_a_process(self):
        with patch.object(QProcess, 'start') as launch:
            worker = SmartDriveBluetooth('radio.fw')
            worker.start()
            tool.SYSTEM.touch()
            SmartDriveBluetooth().start()
            launch.assert_not_called()

    def test_same_cli_for_all_three_commands(self):
        tool.SYSTEM.touch()
        image = str(self.root / 'radio.fw')
        with patch.object(QProcess, 'start') as launch:
            worker = SmartDriveBluetooth(image)
            worker.start()
            worker.getDeviceInfo()
            worker.programFirmware()
            self.assertEqual([a[0] for a in launch.call_args_list], [
                (str(tool.SYSTEM), ['list']),
                (str(tool.SYSTEM), ['get']),
                (str(tool.SYSTEM), ['update', image])])
