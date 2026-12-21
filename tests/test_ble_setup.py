"""Offline tests. Never run a real updater or connect a debugger."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PyQt5.QtCore import QProcess
from PyQt5.QtWidgets import QApplication, QMessageBox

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
        for name, path in [('SYSTEM', self.root / 'system.exe'),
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

    def test_login_page_and_wrong_local_installer_rejected_before_extraction(self):
        with patch.object(tool.sys, 'platform', 'win32'), patch.object(tool, 'extract_cli') as extract:
            def login(url, dest, limit):
                self.assertEqual(url, tool.SDK_URL)
                dest.write_bytes(b'<html>sign in</html>')

            with patch.object(tool, 'download', login), self.assertRaises(tool.InstallerNeeded):
                tool.ensure_updater()
            wrong = self.root / tool.SDK_NAME
            wrong.write_bytes(b'not the installer')
            with self.assertRaises(tool.InstallerNeeded):
                tool.ensure_updater(wrong)
            extract.assert_not_called()
            self.assertFalse(tool.LOCAL.exists())

    def test_verify_extractor_archive_before_launch(self):
        def download(url, dest, limit):
            dest.write_bytes(b'sdk' if url == tool.SDK_URL else b'tampered zip')

        with patch.object(tool.sys, 'platform', 'win32'), \
                patch.object(tool, 'SDK_SHA256', hashlib.sha256(b'sdk').hexdigest()), \
                patch.object(tool, 'download', download), patch.object(tool.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'innoextract'):
                tool.ensure_updater()
            self.assertFalse(tool.LOCAL.exists())
            run.assert_not_called()

    def test_browser_login_returns_to_setup_with_selected_file(self):
        chosen = self.root / tool.SDK_NAME
        with patch.object(tool, 'ensure_updater', side_effect=[
                tool.InstallerNeeded('Sign in'), tool.SYSTEM]) as install, \
                patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes), \
                patch.object(ble_setup.QDesktopServices, 'openUrl') as browser, \
                patch.object(ble_setup.QFileDialog, 'getOpenFileName', return_value=(str(chosen), '')):
            self.assertEqual(ble_setup.choose_updater(None), tool.SYSTEM)
            self.assertEqual(browser.call_args[0][0].toString(), tool.SDK_URL)
            self.assertEqual([a[0][0] for a in install.call_args_list], [None, chosen])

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
