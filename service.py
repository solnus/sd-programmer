"""One explicit, verified SmartDrive bench operation per invocation."""
import argparse
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time

import ble_backup
import ble_tool
import mcu_backup
from mcu_backup import require
from packet import Packet

HERE = Path(__file__).resolve().parent
LOADER = HERE / 'firmwares/ota-bootloader.hex'
MCU = HERE / 'firmwares/SmartDriveMCU.3.3.ota'
BLE = HERE / 'firmwares/SmartDriveBluetooth.2.0.fw'
ISP = HERE / 'exes/lpc21isp.exe'
SHA256 = {
    LOADER: '19f724d5fe4c797d6e2be834354bc232a8c6fe1c9fdef8e08ade1ac1f6fb85ce',
    MCU: 'd4e69a4cfa51991cd2cd6f0c0cbab2251a3f710c8b62c0b086c6cea757db3566',
    BLE: '174a7df5490441ae6fca8c72138f2388bf0b3b89e126e9661283ffc8127e91bf',
    ISP: 'e83e1a5a27a780375a806917e8c3452fc9d6c43e7111307274f396da4820caa8',
}


def verified(path):
    data = path.read_bytes()
    require(ble_backup.digest(data) == SHA256[path], f'Wrong or damaged {path.name}.')
    return data


def radio_image():
    """The pinned Bluegiga image consists of four complete linear HEX banks."""
    bank = None
    raw = bytearray()
    for line in verified(BLE).splitlines():
        rec = bytes.fromhex(line[1:].decode('ascii'))
        require(line[:1] == b':' and len(rec) == rec[0] + 5 and sum(rec) % 256 == 0,
                'Bad BLE HEX record.')
        kind, data = rec[3], rec[4:-1]
        if kind == 4:
            bank = int.from_bytes(data, 'big') << 16
        elif kind == 0:
            require(bank is not None and bank + int.from_bytes(rec[1:3], 'big') == len(raw),
                    'Non-contiguous BLE image.')
            raw.extend(data)
        elif kind == 1:
            break
        else:
            raise ValueError('Unexpected BLE HEX record type.')
    require(len(raw) == ble_backup.SIZE, 'Incomplete BLE image.')
    return bytes(raw)


def application():
    fw = verified(MCU)
    checksum = ~sum(fw[16:]) & 0xffffffff
    require(struct.unpack_from('<4I', fw) == (0x33, checksum, 0, 0), 'Bad MCU header.')
    frames = [bytes(Packet(Packet.ota, Packet.smartDrive, fw[i:i+16]).data)
              for i in range(0, len(fw), 16)]
    require(b''.join(f[3:-3] for f in frames) == fw and
            all(Packet(data=f).isValid(Type=4, SubType=0) for f in frames), 'Bad MCU frames.')
    return frames, struct.pack('>III', checksum, checksum, len(fw) - 16)


def updater():
    cli = ble_tool.find_updater()
    require(cli and ble_backup.digest(cli.read_bytes()) == ble_backup.CLI_SHA256,
            'Run service.cmd setup to prepare Bluegiga 1.3.8.')
    return cli


def setup():
    verified(LOADER)
    verified(ISP)
    radio_image()
    application()
    ble_tool.ensure_updater()
    updater()
    compiler = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework/v4.0.30319/csc.exe'
    require(compiler.is_file(), 'Install the .NET Framework 4 compiler for BLE backup.')
    print('Tools and firmware verified.')


def saved_radio(job, phase):
    folders = list((job / phase).glob('BLE113-*'))
    require(len(folders) == 1, f'Expected one verified {phase} backup.')
    folder = folders[0]
    ble_backup.verify(folder)
    return folder


def radio_id(folder):
    return ble_backup.validate_identity((folder / 'ble-identity.txt').read_bytes())


def check_radio(job):
    before = saved_radio(job, 'ble-before')
    after = saved_radio(job, 'ble-after')
    require(radio_id(before) == radio_id(after), 'Radio identity changed.')
    raw = (after / 'ble-flash.bin').read_bytes()
    image = radio_image()
    # Skip mutable staging, private storage and the hardware configuration page.
    for p in [*range(48), 126]:
        page = slice(p * 2048, (p + 1) * 2048)
        require(raw[page] == image[page], f'BLE readback differs on page {p}.')


def run_tool(args, success):
    # Bluegiga prints private identity fields. Never echo its output into shared logs.
    result = subprocess.run([str(x) for x in args], cwd=args[0].parent,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    require(result.returncode == 0 and success in result.stdout,
            f'{args[0].name} did not confirm completion (exit {result.returncode}). '
            'Stop and inspect the board before retrying.')


def flash_ble(job):
    before = saved_radio(job, 'ble-before')
    cli = updater()
    radio_image()
    require(ble_backup.validate_identity(ble_backup.info(cli)) == radio_id(before),
            'Connected radio does not match this backup.')
    print('Programming BLE 2.0. Keep board power and USB connected.')
    run_tool([cli, 'update', '--no-color', BLE], b'Update completed')
    print('Reading the radio back. Keep power on.')
    ble_backup.backup(cli, job / 'ble-after')
    check_radio(job)


def flash_loader(port):
    verified(ISP)
    verified(LOADER)
    application()
    print('Erasing MCU user flash and writing bootloader 1.0. Keep power on.')
    run_tool([ISP, '-wipe', '-verify', '-donotstart', LOADER, '\\\\.\\' + port, 38400, 12000],
             b'Download Finished and Verified correct')


def flash_mcu(port):
    frames, report = application()
    with mcu_backup.open_port(port, 115200) as uart:
        def send(data):
            require(uart.write(data) == len(data), 'Short serial write.')

        uart.timeout = .25
        require(not uart.read(64), 'Unexpected serial traffic. Check S3 and the loader.')
        send(bytes.fromhex('fe 02 0b 00 01 ff ef'))
        require(uart.read(6) == bytes.fromhex('fe 02 0d 00 ff ef') and not uart.read(1),
                'Missing or unexpected loader response. No firmware data sent.')
        print('Loader ready. Keep power on through both the transfer and restart.')
        for i, frame in enumerate(frames):
            send(frame)
            time.sleep(.020 if i and i % 16 == 0 else .004)
            require(not uart.in_waiting, 'Unexpected reply during MCU transfer.')
            if i % 1000 == 0:
                print(f'Sending frame {i+1} of {len(frames)}')
        time.sleep(.1)
        send(bytes.fromhex('fe 02 0c 00 01 ff ef'))
        uart.timeout = 8
        require(uart.read(12) == report, 'MCU transfer checksum or length not confirmed.')
        print('Transfer verified. Waiting for restart.')
        uart.timeout = 40
        require(uart.read(2) == b'\x33\x33', 'Installed MCU version not confirmed.')


def backup_mcu(job):
    job.mkdir(parents=True, exist_ok=False)
    print('Private backup folder:', job)
    mcu_backup.backup(job / 'mcu')


def backup_ble(job):
    require(not (job / 'ble-before').exists(), 'Original BLE backup already started.')
    ble_backup.backup(updater(), job / 'ble-before')
    saved_radio(job, 'ble-before')


# Each operation returns to the shell. Never start the next write automatically.
STEPS = {
    'backup-mcu': 'MCU backup verified.',
    'backup-ble': 'BLE backup verified.',
    'flash-ble': 'BLE 2.0 verified.',
    'flash-loader': 'Bootloader 1.0 verified.',
    'flash-mcu': 'MCU 3.3 verified. Wait for the LED sweep to finish.',
}


def operate(step, job):
    if step == 'backup-mcu':
        backup_mcu(job)
    else:
        identity = mcu_backup.verify(job / 'mcu')
        if step == 'backup-ble':
            backup_ble(job)
        elif step == 'flash-ble':
            require(not (job / 'ble-after').exists(), 'An update already ran for this job.')
            flash_ble(job)
        else:
            check_radio(job)
            port, current = mcu_backup.adapter()
            require(identity == current and re.fullmatch(r'COM[0-9]+', port),
                    'Use the same serial adapter and USB port as the MCU backup.')
            loader = job / 'loader-verified'
            if step == 'flash-loader':
                require(not loader.exists(), 'Loader already installed for this job.')
                flash_loader(port)
                loader.write_text(SHA256[LOADER], encoding='ascii')
            elif step == 'flash-mcu':
                require(loader.read_text('ascii') == SHA256[LOADER], 'Loader not verified.')
                require(not (job / 'mcu-verified').exists(), 'MCU already installed for this job.')
                flash_mcu(port)
                (job / 'mcu-verified').write_text(SHA256[MCU], encoding='ascii')
    print(STEPS[step])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('step', choices=['setup', *STEPS])
    parser.add_argument('job', nargs='?', help='Timestamp from the wired programming guide.')
    args = parser.parse_args()
    if sys.platform != 'win32':
        parser.error('Use Windows for wired service.')
    if args.step == 'setup':
        if args.job:
            parser.error('Setup takes no job ID.')
        setup()
    else:
        if not re.fullmatch(r'[0-9]{8}-[0-9]{6}', args.job or ''):
            parser.error('Specify the original job ID (yyyyMMdd-HHmmss).')
        parent = Path(os.environ['LOCALAPPDATA']) / 'SmartDrive/Backups'
        operate(args.step, parent / args.job)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit(f'STOP. {exc}')
