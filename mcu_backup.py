"""Read an unlocked LPC2148 through ROM ISP. No flash erase or program commands."""
import binascii
import hashlib
import struct
import time

import serial
from serial.tools import list_ports

SIZE = 0x7D000
RAM = 0x40001000
# ARM code from mcu_vectors.s, assembled with arm-none-eabi-as, then
# arm-none-eabi-objcopy -O binary -j .text. No compiler needed for backup.
READER = bytes.fromhex(
    '00000fe1 c00080e3 00f021e1 38109fe5 0100a0e3 000081e5 30109fe5 '
    '0350a0e3 0020a0e3 0130d2e4 1440d1e5 200014e3 fcffff0a 0030c1e5 '
    '800052e3 f8ffff3a 015055e2 f5ffff1a feffffea 40c01fe0 00c000e0')
FILES = ('isp-readback.bin', 'vectors.bin', 'mcu-flash.bin', 'adapter.txt')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def adapter():
    from serial_ports import ADAPTERS
    ports = [p for p in list_ports.comports() if (p.vid, p.pid) in ADAPTERS]
    require(len(ports) == 1, 'Connect only the USB serial adapter for this board.')
    port = ports[0]
    print('Serial adapter', port.device, ADAPTERS[port.vid, port.pid])
    identity = (port.device, port.vid, port.pid, port.serial_number)
    return port.device, repr(identity).encode('ascii', 'backslashreplace')


def open_port(port, baud):
    uart = serial.Serial(None, baud, timeout=2, write_timeout=3)
    uart.dtr = uart.rts = False
    uart.port = port
    uart.open()
    return uart


class ISP:
    """NXP UM10139 chapter 21. Preserve buffered data when switching to raw bytes."""

    def __init__(self, uart):
        self.uart = uart
        self.buffer = b''

    def line(self):
        while b'\n' not in self.buffer:
            data = self.uart.read(max(1, self.uart.in_waiting))
            require(data and len(self.buffer) < 128, 'Incomplete ISP reply. Check S3 and power-cycle.')
            self.buffer += data
        line, self.buffer = self.buffer.split(b'\n', 1)
        return line.rstrip(b'\r')

    def send(self, data):
        require(self.uart.write(data) == len(data), 'Short ISP write.')

    def command(self, text, expected=b'0'):
        raw = text.encode('ascii')
        self.send(raw + b'\r\n')
        reply = self.line()
        if reply == raw:
            reply = self.line()
        require(reply == expected, f'ISP refused {text.split()[0]}. Stop and check the board.')

    def connect(self):
        time.sleep(.3)
        require(not self.uart.in_waiting, 'Serial traffic present. Check S3 and power-cycle.')
        self.send(b'?')
        require(self.line() == b'Synchronized', 'ROM ISP did not synchronize.')
        self.command('Synchronized', b'OK')
        self.command('12000', b'OK')
        self.command('A 0')
        self.command('J')
        require(int(self.line()) in (0x0402FF25, 196389), 'Expected an LPC2148.')
        print('LPC2148 detected.')

    def read(self, address, size):
        self.command(f'R {address} {size}')
        result = bytearray()
        while len(result) < size:
            for attempt in range(3):
                chunk = bytearray()
                for _ in range(20):
                    row = self.line()
                    n = row[0] - 32 if row else 0
                    groups = (n + 2) // 3
                    require(0 < n <= 45 and len(row) == 1 + 4 * groups
                            and all(32 <= v <= 96 for v in row[1:]), 'Invalid ISP data.')
                    # Some ROMs send nonzero padding bits in the final group.
                    chunk += binascii.a2b_uu(bytes([32 + 3 * groups]) + row[1:])[:n]
                    if len(result) + len(chunk) >= size:
                        break
                if int(self.line()) == sum(chunk):
                    self.send(b'OK\r\n')
                    result += chunk
                    break
                self.send(b'RESEND\r\n')
            else:
                raise ValueError('ISP read checksum failed.')
        require(len(result) == size, 'Unexpected read length.')
        return bytes(result)

    def vectors(self):
        # The ROM maps itself over the first 64 bytes. Read real vectors only
        # after a successful normal ISP dump. U authorizes Go (RAM only here).
        self.command(f'W {RAM} {len(READER)}')
        for i in range(0, len(READER), 45):
            self.send(binascii.b2a_uu(READER[i:i+45], backtick=True)[:-1] + b'\r\n')
            time.sleep(.05)
        self.command(str(sum(READER)), b'OK')
        require(self.read(RAM, len(READER)) == READER, 'RAM reader verification failed.')
        self.command('U 23130')
        self.command(f'G {RAM} A')
        require(len(self.buffer) <= 384, 'Unexpected reader output.')
        data = self.buffer + self.uart.read(384 - len(self.buffer))
        require(len(data) == 384 and data[:128] == data[128:256] == data[256:],
                'Vector reads disagree or are incomplete.')
        return data[:128]


def combine(raw, vectors):
    require(len(raw) == SIZE and len(vectors) == 128 and vectors[64:] == raw[64:128],
            'Invalid MCU backup length or vector overlap.')
    require(sum(struct.unpack_from('<8I', vectors)) % (1 << 32) == 0
            and vectors[:32] != bytes(32), 'Invalid LPC2148 vector checksum.')
    return vectors[:64] + raw[64:]


def checksums(folder):
    return ''.join(hashlib.sha256((folder / name).read_bytes()).hexdigest() + '  ' + name + '\n'
                   for name in FILES)


def verify(folder):
    raw, vectors, image, identity = [(folder / name).read_bytes() for name in FILES]
    require(image == combine(raw, vectors), 'MCU backup does not match the source reads.')
    require((folder / 'SHA256SUMS').read_text('ascii') == checksums(folder),
            'MCU backup checksum failed.')
    return identity


def backup(folder):
    port, identity = adapter()
    folder.mkdir(parents=True, exist_ok=False)
    (folder / 'adapter.txt').write_bytes(identity)
    with open_port(port, 38400) as uart:
        isp = ISP(uart)
        isp.connect()
        raw = bytearray()
        while len(raw) < SIZE:
            raw.extend(isp.read(len(raw), min(16384, SIZE - len(raw))))
            print(f'Read {len(raw) // 1024} / {SIZE // 1024} KiB')
        (folder / 'isp-readback.bin').write_bytes(raw)
        for address in (0x40, 0x8000, 0x40000, SIZE - 128):
            require(isp.read(address, 128) == raw[address:address + 128], 'MCU sample mismatch.')
        vectors = isp.vectors()
    (folder / 'vectors.bin').write_bytes(vectors)
    (folder / 'mcu-flash.bin').write_bytes(combine(raw, vectors))
    (folder / 'SHA256SUMS').write_text(checksums(folder), encoding='ascii')
    verify(folder)
