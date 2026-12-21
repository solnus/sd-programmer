"""Interactive first-use setup for the BLE firmware picker."""
from pathlib import Path

from PyQt5.QtCore import QThread, QTimer, Qt, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QLabel,
                             QMessageBox, QProgressDialog, QVBoxLayout)

import ble_tool


class UpdaterSetup(QThread):
    def __init__(self, installer):
        super().__init__()
        self.installer = installer
        self.path = None
        self.error = None

    def run(self):
        try:
            self.path = ble_tool.ensure_updater(self.installer)
        except Exception as error:
            # Qt must display errors on the GUI thread.
            self.error = error


def browser_installer(parent):
    search = ble_tool.InstallerSearch()
    existing = search.find()
    if existing:
        return existing

    if not QDesktopServices.openUrl(QUrl(ble_tool.SDK_URL)):
        QMessageBox.warning(parent, 'Download unavailable',
                            'Could not open the browser. Select a saved copy of the SDK.')
        return pick_file(parent)

    dialog = QDialog(parent)
    dialog.setWindowTitle('Silicon Labs download')
    layout = QVBoxLayout(dialog)
    message = QLabel(
        'Waiting for ' + ble_tool.SDK_NAME + '\n\n'
        'Complete the download in your browser. Setup will continue automatically '
        'when the verified installer appears in:\n\n' + '\n'.join(map(str, search.folders))
        + '\n\nIf you saved it elsewhere, choose the file manually.')
    message.setTextFormat(Qt.PlainText)
    message.setWordWrap(True)
    message.setMinimumWidth(380)
    layout.addWidget(message)
    buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
    buttons.addButton('Choose file…', QDialogButtonBox.AcceptRole)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    found = None

    def check_download():
        nonlocal found
        found = search.find()
        if found:
            dialog.accept()

    timer = QTimer(dialog)
    timer.timeout.connect(check_download)
    timer.start(1000)
    accepted = dialog.exec_() == QDialog.Accepted
    timer.stop()
    dialog.deleteLater()
    if not accepted:
        return None
    return found or pick_file(parent)


def pick_file(parent):
    filename, _ = QFileDialog.getOpenFileName(
        parent, 'Select the downloaded SDK or an installed BLE updater',
        str(ble_tool.download_folders()[0]),
        'Bluegiga files (Bluegiga-ble-1.5.0-137*.exe bleupdate-cli.exe)')
    return Path(filename) if filename else None


def choose_updater(parent):
    existing = ble_tool.find_updater()
    if existing:
        return existing

    installer = browser_installer(parent)
    while installer:
        if installer.name.lower() == ble_tool.CLI:
            return installer
        progress = QProgressDialog('Setting up the Bluegiga BLE updater…', None, 0, 0, parent)
        progress.setWindowTitle('BLE programmer setup')
        progress.setWindowModality(Qt.ApplicationModal)
        progress.setWindowFlag(Qt.WindowCloseButtonHint, False)
        worker = UpdaterSetup(installer)
        worker.finished.connect(progress.accept)
        worker.start()
        progress.exec_()
        worker.wait()
        progress.deleteLater()
        if worker.path:
            return worker.path

        QMessageBox.warning(parent, 'BLE updater setup failed',
                            '{}\n\nSelect the original SDK or an installed bleupdate-cli.exe, '
                            'or cancel setup.'.format(worker.error))
        installer = pick_file(parent)
    return None
