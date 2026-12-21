"""Discover USB UART adapters without opening or toggling any port."""

from PyQt5.QtCore import QSignalBlocker, pyqtSignal, pyqtSlot
from PyQt5.QtWidgets import QComboBox
from serial.tools import list_ports


# These IDs identify the bridge chip. They cannot tell us the logic voltage
# or whether the connected device is a SmartDrive.
ADAPTERS = {
    (0x0403, 0x6001): "FTDI",
    (0x10C4, 0xEA60): "CP210x",  # Adafruit 954
    (0x067B, 0x2303): "PL2303",  # earlier Adafruit 954 cables
}


def adapter_name(port):
    if port.vid is not None and port.pid is not None:
        return ADAPTERS.get((port.vid, port.pid))

    # Some drivers expose only the product or Windows friendly name.
    name = "{} {}".format(port.description or "", port.product or "").lower()
    if "cp210" in name:
        return "CP210x"
    if "pl2303" in name:
        return "PL2303"
    if "ttl232r-3v3" in name or "ttl-232r-3v3" in name or "ft232r" in name:
        return "FTDI"
    if "usb serial port" in name:
        return "USB Serial"
    return None


class SerialPortSelector(QComboBox):
    # Always send the raw port name to pyserial and lpc21isp.
    deviceChanged = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.refresh()
        self.currentIndexChanged.connect(self._selection_changed)

    @property
    def device(self):
        selection = self.currentData()
        return selection[0] if selection else ""

    def _selection_changed(self):
        self.deviceChanged.emit(self.device)

    @pyqtSlot()
    def refresh(self):
        previous = self.currentData()
        initial = self.count() == 0
        # Never send a temporary selection to the worker while rebuilding the list.
        with QSignalBlocker(self):
            self.clear()
            self.addItem("Select adapter")
            selected = 0
            for port in sorted(list_ports.comports()):
                name = adapter_name(port)
                if not name:
                    continue
                identity = (port.device, name, port.serial_number)
                self.addItem("{} ({})".format(port.device, name), identity)
                if identity == previous:
                    selected = self.count() - 1
            if self.count() == 1:
                self.setItemText(0, "No adapter (Ctrl+R)")
            elif initial and self.count() == 2:
                selected = 1
            self.setCurrentIndex(selected)
        if previous != self.currentData():
            self._selection_changed()
