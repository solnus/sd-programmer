"""Back up an unlocked BLE113-A-M256K on an isolated Windows service bench."""
import argparse
from datetime import datetime
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import ble_tool

HERE = Path(__file__).resolve().parent
SIZE = 128 * 2048
CLI_SHA256 = '5cad5fbedc9db37d1d83ff50f7e65ce148bead0ae599e47e23bddd9ee3edaf0a'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def validate_identity(data):
    def field(name, pattern):
        matches = re.findall(r'(?im)^[ \t]*' + name + r'[ \t]*:[ \t]*(' +
                             pattern + r')[ \t]*\r?$', data.decode('ascii', 'replace'))
        if len(matches) != 1:
            raise ValueError('Missing or invalid {} in Bluegiga output.'.format(name))
        return matches[0]

    field('Device', 'BLE113-A-M256K')
    address = field('Address', r'(?:[a-f0-9]{2}:){5}[a-f0-9]{2}').replace(':', '')
    serial = field('Serial number', r'[a-z0-9_-]+')
    license_key = field('License key', r'[a-f0-9]{64}')
    if any(value.lower().strip('0') == '' or value.lower().strip('f') == ''
           for value in (address, serial, license_key)):
        raise ValueError('Blank radio identity field.')
    return bytes.fromhex(address), serial, bytes.fromhex(license_key)


def info(cli):
    def run(verb):
        result = subprocess.run([str(cli), verb, '--no-color'], cwd=cli.parent,
                                capture_output=True, timeout=30, creationflags=ble_tool.NO_WINDOW)
        if result.returncode:
            raise RuntimeError('Bluegiga {} failed. Check for a green debugger LED.'.format(verb))
        return result.stdout

    if run('list').count(b'CC Debugger') != 1:
        raise RuntimeError('Connect exactly one TI CC Debugger.')
    data = run('get')
    validate_identity(data)
    return data


def read_flash(cli, destination):
    compiler = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework/v4.0.30319/csc.exe'
    if not compiler.is_file():
        raise RuntimeError('The .NET Framework 4 C# compiler is required.')
    host = destination.parent / 'BleReader.exe'
    subprocess.run([str(compiler), '/nologo', '/platform:x86', '/out:' + str(host),
                    str(HERE / 'BleReader.cs')], cwd=destination.parent, check=True,
                   timeout=45, creationflags=ble_tool.NO_WINDOW)
    # Escape paths as Unicode literals for the SDK's Python 2.7 interpreter.
    code = 'execfile(u{})\ncapture(u{})'.format(
        ascii(str(HERE / 'ble_reader.py')), ascii(str(destination)))
    subprocess.run([str(host), code], cwd=cli.parent, timeout=300, check=True)


def verify(folder):
    data = (folder / 'ble-flash.bin').read_bytes()
    identity = (folder / 'ble-identity.txt').read_bytes()
    if len(data) != SIZE:
        raise ValueError('Expected exactly 262144 radio bytes.')
    address, _, key = validate_identity(identity)
    for value in (address, key):
        if value not in data and value[::-1] not in data:
            raise ValueError('Saved identity does not match flash.')
    expected = checksums(data, identity)
    if (folder / 'SHA256SUMS').read_text(encoding='ascii') != expected:
        raise ValueError('Backup checksum mismatch.')
    return digest(data)


def checksums(data, identity):
    return '{}  ble-flash.bin\n{}  ble-identity.txt\n'.format(digest(data), digest(identity))


def backup(cli, parent):
    if digest(cli.read_bytes()) != CLI_SHA256:
        raise ValueError('Expected the BLE SW Update 1.3.8 CLI from ble_tool.py.')
    parent = parent.resolve()
    if parent == HERE or HERE in parent.parents:
        raise ValueError('Choose a private backup directory outside this checkout.')
    parent.mkdir(parents=True, exist_ok=True)
    folder = parent / datetime.now().strftime('BLE113-%Y%m%d-%H%M%S-%f')
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        work = Path(temp)
        identity = info(cli)
        print('BLE113-A-M256K detected. Reading all 128 pages twice. Keep power on.', flush=True)
        pending = work / 'capture'
        pending.mkdir()
        raw = work / 'read.bin'
        read_flash(cli, raw)
        if validate_identity(info(cli)) != validate_identity(identity):
            raise ValueError('Radio identity changed during backup.')
        data = raw.read_bytes()
        raw.rename(pending / 'ble-flash.bin')
        (pending / 'ble-identity.txt').write_bytes(identity)
        (pending / 'SHA256SUMS').write_text(checksums(data, identity), encoding='ascii')
        verify(pending)
        pending.rename(folder)
    return folder


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--verify', type=Path, metavar='FOLDER', help='Check a saved backup offline.')
    group.add_argument('--output', type=Path, metavar='PARENT', help='Private parent for a new backup.')
    args = parser.parse_args()
    folder = args.verify
    if folder is None:
        if sys.platform != 'win32':
            raise RuntimeError('Hardware capture requires Windows.')
        cli = ble_tool.find_updater()
        if cli is None:
            raise RuntimeError('Run python ble_tool.py first.')
        parent = args.output or Path(os.environ['LOCALAPPDATA']) / 'SmartDrive' / 'Backups'
        folder = backup(cli, parent)
    checksum = verify(folder)
    print('Verified', folder)
    print('BLE flash SHA-256', checksum)
    print('Keep this folder private. It contains the device address and license.')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        raise SystemExit('Backup failed. ' + str(exc))
