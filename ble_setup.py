"""Interactive first-use setup for the BLE firmware picker."""
from pathlib import Path

from PyQt5.QtCore import QThread, Qt, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QFileDialog, QMessageBox, QProgressDialog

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


def choose_updater(parent):
    existing = ble_tool.find_updater()
    if existing:
        return existing

    installer = None
    while True:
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

        if isinstance(worker.error, ble_tool.InstallerNeeded):
            answer = QMessageBox.question(
                parent, 'Silicon Labs download',
                '{}\n\nSilicon Labs may require sign-in. Open the SDK download in your browser? '
                'Save {} and select it in the file picker. You can also select an existing '
                'download with No.'.format(worker.error, ble_tool.SDK_NAME),
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if answer == QMessageBox.Cancel:
                return None
            if answer == QMessageBox.Yes:
                QDesktopServices.openUrl(QUrl(ble_tool.SDK_URL))
        else:
            QMessageBox.warning(parent, 'BLE updater setup failed',
                                '{}\n\nSelect an installed bleupdate-cli.exe or cancel.'.format(worker.error))

        filename, _ = QFileDialog.getOpenFileName(
            parent, 'Select the downloaded SDK or an installed BLE updater', '',
            'Bluegiga files (Bluegiga-ble-1.5.0-137*.exe bleupdate-cli.exe)')
        if not filename:
            return None
        installer = Path(filename)
        if installer.name.lower() == ble_tool.CLI:
            return installer
