"""Offline bench checkpoints with fake ROM, debugger and loader replies."""
import binascii
import hashlib
import io
from pathlib import Path
import struct
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import ble_backup
import mcu_backup as mcu
import service

# Synthetic data only. No hardware, persistent state or Bluegiga runtime.
VECTOR = struct.pack('<8I', 1, 2, 3, 4, 5, 6, 7, 2**32 - 28) + bytes(range(32, 128))
RAW = bytes([0xcc]) * 64 + VECTOR[64:] + bytes(range(256)) * 1999 + bytes(128)
ADDRESS = bytes.fromhex('02 11 22 33 44 55')
KEY = bytes(range(32))
IDENTITY = (b'Device: BLE113-A-M256K\r\nAddress: 02:11:22:33:44:55\r\n'
            b'Serial number: SAMPLE123456\r\nLicense key: ' + KEY.hex().encode() + b'\r\n')


def uu(data):
    return b''.join(binascii.b2a_uu(data[i:i+45], backtick=True)[:-1] + b'\r\n'
                    for i in range(0, len(data), 45))


class Rom:
    """Queue complete responses, including the binary output after Go."""

    def __init__(self):
        self.waiting = bytearray()
        self.commands = []
        self.chunks = []
        self.ram = bytearray()

    @property
    def in_waiting(self):
        return len(self.waiting)

    def read(self, n):
        n = min(n, 1300)
        data = bytes(self.waiting[:n])
        del self.waiting[:n]
        return data

    def write(self, data):
        msg = data.rstrip(b'\r\n')
        self.commands.append(msg)
        if msg == b'?':
            self.waiting += b'Synchronized\r\n'
        elif msg in (b'Synchronized', b'12000'):
            self.waiting += msg + b'\r\nOK\r\n'
        elif msg == b'A 0':
            self.waiting += b'A 0\r\n0\r\n'
        elif msg == b'J':
            self.waiting += b'0\r\n%d\r\n' % 0x0402ff25
        elif msg.startswith(b'R '):
            pos, size = map(int, msg.split()[1:])
            src = self.ram if pos == mcu.RAM else RAW[pos:pos+size]
            self.chunks = [src[i:i+900] for i in range(0, len(src), 900)]
            self.waiting += b'0\r\n'
            self.reply()
        elif msg == b'OK':
            if self.chunks:
                self.reply()
        elif msg == f'W {mcu.RAM} 84'.encode():
            self.waiting += b'0\r\n'
        elif self.commands[-2].startswith(b'W ') or 0 < len(self.ram) < len(mcu.READER):
            self.ram += binascii.a2b_uu(msg)
        elif msg == str(sum(mcu.READER)).encode() and self.ram == mcu.READER:
            self.waiting += b'OK\r\n'
        elif msg == b'U 23130':
            self.waiting += b'0\r\n'
        elif msg == f'G {mcu.RAM} A'.encode() and self.ram == mcu.READER:
            self.waiting += b'0\r\n' + VECTOR * 3
        else:
            raise AssertionError('Unexpected ROM command')
        return len(data)

    def reply(self):
        part = self.chunks.pop(0)
        self.waiting += uu(part) + b'%d\r\n' % sum(part)


def capture(cli, parent):
    folder = parent / 'BLE113-example'
    folder.mkdir(parents=True)
    image = bytearray(service.radio_image() if parent.name == 'ble-after'
                      else bytes(ble_backup.SIZE))
    image[-38:] = ADDRESS + KEY
    (folder / 'ble-flash.bin').write_bytes(image)
    (folder / 'ble-identity.txt').write_bytes(IDENTITY)
    (folder / 'SHA256SUMS').write_text(ble_backup.checksums(image, IDENTITY), encoding='ascii')
    return folder


class ServiceTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.job = Path(work.name) / '20261231-120000'
        self.rom = Rom()
        self.serial = MagicMock()
        self.serial.__enter__.return_value = self.rom
        self.loader = MagicMock()
        self.loader.in_waiting = 0
        self.loader.write.side_effect = len
        self.loader.read.side_effect = [b'', bytes.fromhex('fe020d00ffef'), b'',
                                        bytes.fromhex('ff3f5dd9ff3f5dd90001bca4'), b'33']
        self.port = SimpleNamespace(vid=0x10c4, pid=0xea60, device='COM5', serial_number='example')
        self.mock(mcu.list_ports, 'comports', return_value=[self.port])
        self.mock(mcu, 'open_port', return_value=self.serial)
        self.mock(service.time, 'sleep')
        self.mock(service, 'updater', return_value=Path('fake-cli'))
        self.info = self.mock(ble_backup, 'info', return_value=IDENTITY)
        self.mock(ble_backup, 'backup', side_effect=capture)
        self.external = self.mock(service.subprocess, 'run')
        self.external.return_value = SimpleNamespace(returncode=0, stdout=b'Update completed')
        self.mock(service.sys, 'stdout', new=io.StringIO())

    def mock(self, obj, name, **kwargs):
        p = patch.object(obj, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def run_steps(self, *steps):
        for step in steps:
            service.operate(step, self.job)

    def test_images_and_full_sequence(self):
        self.assertEqual(hashlib.sha256(mcu.READER).hexdigest(),
                         'b9fa88726040c807a8e78c2a36de7216ef3ddae21a77444416dfafe59f070e56')
        self.run_steps('backup-mcu')
        self.assertEqual((self.job / 'mcu/mcu-flash.bin').read_bytes(), VECTOR[:64] + RAW[64:])
        self.run_steps('backup-ble')
        self.external.assert_not_called()
        self.run_steps('flash-ble')
        self.assertEqual(self.external.call_args.args[0][1:],
                         ['update', '--no-color', str(service.BLE)])
        self.external.return_value.stdout = b'Download Finished and Verified correct...'
        self.run_steps('flash-loader')
        self.assertEqual(self.external.call_args.args[0][1:],
                         ['-wipe', '-verify', '-donotstart', str(service.LOADER),
                          '\\\\.\\COM5', '38400', '12000'])
        self.serial.__enter__.return_value = self.loader
        self.run_steps('flash-mcu')
        messages = [c.args[0] for c in self.loader.write.call_args_list]
        self.assertEqual(len(messages), 7118)
        self.assertEqual(b''.join(msg[3:-3] for msg in messages[1:-1]), service.MCU.read_bytes())
        self.assertEqual(self.external.call_count, 2)
        for step in service.STEPS:
            with self.assertRaises((ValueError, FileExistsError)):
                self.run_steps(step)
        self.assertEqual(self.external.call_count, 2)

    def test_ambiguous_adapter_stops(self):
        mcu.list_ports.comports.return_value = [self.port, self.port]
        with self.assertRaises(ValueError):
            self.run_steps('backup-mcu')
        mcu.open_port.assert_not_called()

    def test_missing_and_changed_backups(self):
        with self.assertRaises(FileNotFoundError):
            self.run_steps('flash-loader')
        self.run_steps('backup-mcu')
        with self.assertRaises(ValueError):
            self.run_steps('flash-ble')
        self.run_steps('backup-ble')
        (self.job / 'mcu/mcu-flash.bin').write_bytes(RAW)
        with self.assertRaises(ValueError):
            self.run_steps('flash-ble')
        self.external.assert_not_called()

    def test_bad_vectors_and_short_read(self):
        for v in (VECTOR[:64], bytes(32)+VECTOR[32:], VECTOR[:-1]+b'X', b'X'+VECTOR[1:]):
            with self.assertRaises(ValueError):
                mcu.combine(RAW, v)
        self.rom.waiting += b'0\r\n' + (uu(b'1234') + b'0\r\n') * 3
        with patch.object(self.rom, 'write', side_effect=len):
            with self.assertRaisesRegex(ValueError, 'checksum'):
                mcu.ISP(self.rom).read(0, 4)

    def test_wrong_radio_and_failed_updater(self):
        self.run_steps('backup-mcu', 'backup-ble')
        self.info.return_value = IDENTITY.replace(b'SAMPLE', b'OTHER')
        with self.assertRaisesRegex(ValueError, 'Connected radio'):
            self.run_steps('flash-ble')
        self.external.assert_not_called()
        self.info.return_value = IDENTITY
        self.external.return_value.stdout = b'No chip'
        with self.assertRaisesRegex(ValueError, 'completion'):
            self.run_steps('flash-ble')
        self.assertFalse((self.job / 'ble-after').exists())

    def test_wrong_readback_even_with_fresh_checksums(self):
        self.run_steps('backup-mcu', 'backup-ble', 'flash-ble')
        folder = service.saved_radio(self.job, 'ble-after')
        data = bytearray((folder / 'ble-flash.bin').read_bytes())
        data[126 * 2048] ^= 1
        (folder / 'ble-flash.bin').write_bytes(data)
        (folder / 'SHA256SUMS').write_text(ble_backup.checksums(data, IDENTITY), encoding='ascii')
        with self.assertRaisesRegex(ValueError, 'page 126'):
            self.run_steps('flash-loader')
        self.assertEqual(self.external.call_count, 1)

    def test_adapter_change_and_no_loader_receipt(self):
        self.run_steps('backup-mcu', 'backup-ble', 'flash-ble')
        self.port.device = 'COM7'
        with self.assertRaisesRegex(ValueError, 'same serial'):
            self.run_steps('flash-loader')
        self.port.device = 'COM5'
        with self.assertRaisesRegex(ValueError, 'completion'):
            self.run_steps('flash-loader')
        with self.assertRaises(FileNotFoundError):
            self.run_steps('flash-mcu')

    def test_wrong_ready_checksum_or_restart(self):
        self.serial.__enter__.return_value = self.loader
        start = [b'', bytes.fromhex('fe020d00ffef'), b'']
        for replies in ([b'', b''], start + [bytes(12)], start + [service.application()[1], b'']):
            self.loader.read.side_effect = replies
            self.loader.write.reset_mock()
            with self.assertRaises(ValueError):
                service.flash_mcu('COM5')
            if len(replies) == 2:
                self.assertEqual(self.loader.write.call_count, 1)
