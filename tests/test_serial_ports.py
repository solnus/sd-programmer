"""Run with python -m unittest discover -s tests. No USB hardware required."""

import os
import sys
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtCore import QProcess
from PyQt5.QtWidgets import QApplication
from serial.tools.list_ports_common import ListPortInfo

from serial_ports import SerialPortSelector, adapter_name
from smartdrive import SmartDrive


def port(device, vid=None, pid=None, description=None, serial_number=None):
    # Checking whether a synthetic COM name is a link can block on a real Windows port.
    info = ListPortInfo(device, skip_link_detection=True)
    info.vid, info.pid = vid, pid
    info.description = description
    info.serial_number = serial_number
    return info


class SerialPortTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.ftdi = port("COM3", 0x0403, 0x6001)
        self.adafruit = port("COM17", 0x10C4, 0xEA60, serial_number="A")
        self.ports = [self.adafruit, self.ftdi]
        scan = patch("serial.tools.list_ports.comports", return_value=self.ports)
        scan.start()
        self.addCleanup(scan.stop)
        transport = patch("serial.Serial")
        self.serial = transport.start()
        self.addCleanup(transport.stop)

    def test_driver_names_and_usb_ids(self):
        for description, expected in [
            ("USB Serial Port (COM4)", "USB Serial"),
            ("TTL232R-3V3", "FTDI"),
            ("Silicon Labs CP210x USB to UART Bridge (COM17)", "CP210x"),
            ("Prolific PL2303 USB-to-Serial Comm Port", "PL2303"),
            ("Bluetooth Serial Port", None),
            (None, None),
        ]:
            with self.subTest(description=description):
                self.assertEqual(adapter_name(port("COM4", description=description)), expected)
        self.assertEqual(adapter_name(port("COM6", 0x067B, 0x2303)), "PL2303")
        self.assertIsNone(adapter_name(port("COM8", 0x1234, 0x5678, "USB Serial Port")))

    def test_refresh_keeps_the_same_adapter_or_clears_selection(self):
        picker = SerialPortSelector()
        worker = SmartDrive(picker.device)
        picker.deviceChanged.connect(worker.onPortSelected)
        changes = []
        picker.deviceChanged.connect(changes.append)
        self.assertFalse(worker.checkPort()[0])
        self.assertEqual(picker.itemText(1), "COM3 (FTDI)")
        self.assertEqual(picker.itemText(2), "COM17 (CP210x)")
        picker.setCurrentIndex(2)
        self.assertEqual(worker.portName, "COM17")
        self.ports.remove(self.ftdi)
        picker.refresh()
        self.assertEqual(picker.device, "COM17")
        self.ports[:] = [port("COM17", 0x10C4, 0xEA60, serial_number="B")]
        picker.refresh()
        self.assertEqual(worker.portName, "")
        self.assertEqual(changes, ["COM17", ""])
        self.ports.clear()
        picker.refresh()
        self.assertEqual(picker.device, "")
        self.serial.assert_not_called()

    def test_both_bridges_pass_raw_port_to_isp_and_uart(self):
        for info in self.ports.copy():
            with self.subTest(device=info.device), patch.object(QProcess, "start") as launch:
                self.ports[:] = [info]
                self.serial.reset_mock()
                picker = SerialPortSelector()
                self.assertEqual(picker.device, info.device)
                self.serial.assert_not_called()
                worker = SmartDrive(picker.device, transmitDelay=0)
                worker.programBootloader()
                isp_port = launch.call_args[0][1][2]
                expected = "\\\\.\\" + info.device if sys.platform == "win32" else info.device
                self.assertEqual(isp_port, expected)
                self.assertEqual(self.serial.call_args[1]["baudrate"], 38400)
                worker.lpc21ispOutput = "Sector 1: " + "." * 287 + "\n"
                self.assertEqual(worker.parseLPC21ISPOutput()[0], 50)

                self.serial.return_value.read.return_value = bytes.fromhex("fe 02 0d 00 ff ef")
                worker.fw = bytes(range(33))
                progress = []
                worker.firmwareStatus.connect(lambda percent, _: progress.append(percent))
                worker.programFirmware()
                self.assertEqual(self.serial.call_args[1]["port"], info.device)
                self.assertEqual(self.serial.call_args[1]["baudrate"], 115200)
                self.assertEqual(progress, [0, 0, 0, 48, 96, 100])
