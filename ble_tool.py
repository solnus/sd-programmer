"""Prepare the Bluegiga BLE updater on Windows without flashing a device."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import webbrowser
from urllib.request import urlopen
from zipfile import ZipFile

SDK_NAME = 'Bluegiga-ble-1.5.0-137.exe'
SDK_URL = 'https://www.silabs.com/documents/login/software/' + SDK_NAME
SDK_SIZE = 34_834_416
SDK_SHA256 = '5e825b3081416948a66d8cb5dd12e43ec6d1c048142a6de192f80355b0a45ea1'
EXTRACT_URL = 'https://github.com/dscharrer/innoextract/releases/download/1.9/innoextract-1.9-windows.zip'
EXTRACT_SHA256 = '6989342c9b026a00a72a38f23b62a8e6a22cc5de69805cf47d68ac2fec993065'
CLI = 'bleupdate-cli.exe'
SYSTEM = Path(os.environ.get('SYSTEMDRIVE', 'C:') + '/') / 'Bluegiga' / 'BleUpdate' / CLI
LOCAL = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'sd-programmer' / 'BleUpdate-1.3.8'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

# The SDK contains a nested Inno Setup installer. The CLI uses its own Python
# runtime, Cebal interface and two CRTs. Leave out the GUI and driver installers.
RUNTIME = (
    CLI, 'python27.dll', 'cebal.cebal_ext.pyd', 'CebalDll_vc12.dll',
    'Microsoft.VC90.CRT/Microsoft.VC90.CRT.manifest',
    'Microsoft.VC90.CRT/msvcm90.dll', 'Microsoft.VC90.CRT/msvcp90.dll',
    'Microsoft.VC90.CRT/msvcr90.dll',
    'Microsoft.VC120.CRT/msvcp120.dll', 'Microsoft.VC120.CRT/msvcr120.dll',
    'bz2.pyd', 'pyexpat.pyd', 'select.pyd', 'unicodedata.pyd',
    '_ctypes.pyd', '_hashlib.pyd', '_socket.pyd', '_ssl.pyd',
)


class InstallerNeeded(RuntimeError):
    """The installer could not be obtained or verified."""


def find_updater():
    if SYSTEM.is_file():
        return SYSTEM
    if (LOCAL / CLI).is_file():
        return LOCAL / CLI
    return None


def version(exe):
    proc = subprocess.run([str(exe), '--version'], cwd=str(exe.parent),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          creationflags=NO_WINDOW, timeout=15)
    text = proc.stdout.decode('utf-8', errors='replace').strip()
    if proc.returncode or 'Bluegiga BLE SW Update Tool' not in text:
        raise RuntimeError('Unable to run {}. {}'.format(exe, text))
    return text


def download(url, path, limit):
    with urlopen(url, timeout=30) as response, path.open('wb') as output:
        while True:
            chunk = response.read(256 * 1024)
            if not chunk:
                return
            if output.tell() + len(chunk) > limit:
                raise ValueError('Unexpected download size for ' + url)
            output.write(chunk)


def download_folders():
    """Windows can redirect Downloads independently of the user profile."""
    downloads = Path.home() / 'Downloads'
    if sys.platform == 'win32':
        import winreg
        key = r'Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders'
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as folder:
                value, _ = winreg.QueryValueEx(folder, '{374DE290-123F-4565-9164-39C4925E467B}')
            downloads = Path(os.path.expandvars(value))
        except OSError:
            pass
    program = sys.executable if getattr(sys, 'frozen', False) else __file__
    drive = Path(program).resolve().anchor
    return tuple(dict.fromkeys([downloads, Path(drive) / 'Downloads']))


class InstallerSearch:
    """Look only for completed SDK files, including numbered browser copies."""

    def __init__(self):
        self.folders = download_folders()
        self.rejected = {}

    def find(self):
        for folder in self.folders:
            for path in folder.glob(SDK_NAME[:-4] + '*.exe'):
                try:
                    info = path.stat()
                    if info.st_size != SDK_SIZE or self.rejected.get(path) == info.st_mtime_ns:
                        continue
                    if hashlib.sha256(path.read_bytes()).hexdigest() == SDK_SHA256:
                        return path
                    self.rejected[path] = info.st_mtime_ns
                except OSError:
                    # The browser may still hold or rename the file.
                    continue
        return None


def browser_installer():
    """Standalone setup uses the default browser, just like the Qt picker."""
    search = InstallerSearch()
    existing = search.find()
    if existing:
        return existing
    print('Opening the Silicon Labs download in your default browser.', flush=True)
    if not webbrowser.open(SDK_URL):
        raise InstallerNeeded('Could not open the default browser.')
    print('Waiting for {} in {}. Use Ctrl+C to cancel.'.format(
        SDK_NAME, ' or '.join(map(str, search.folders))), flush=True)
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        installer = search.find()
        if installer:
            return installer
        time.sleep(1)
    raise InstallerNeeded('Timed out waiting for a verified SDK download.')


def get_installer(folder, installer):
    # Verify the private copy as well, in case the original was replaced.
    path = folder / SDK_NAME
    shutil.copyfile(str(installer), str(path))
    if hashlib.sha256(path.read_bytes()).hexdigest() != SDK_SHA256:
        raise InstallerNeeded('Expected the original Silicon Labs {}. SHA-256 mismatch.'.format(SDK_NAME))
    return path


def extract_cli(folder, installer):
    archive = folder / 'innoextract.zip'
    download(EXTRACT_URL, archive, 2 * 1024 * 1024)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != EXTRACT_SHA256:
        raise ValueError('innoextract 1.9 SHA-256 mismatch')
    tool = folder / 'innoextract.exe'
    with ZipFile(archive) as z:
        tool.write_bytes(z.read('innoextract.exe'))

    def extract(source, paths):
        args = [str(tool), '--silent']
        for name in paths:
            args.extend(['--include', str(Path(name))])
        subprocess.run(args + [str(source)], cwd=str(folder), check=True,
                       creationflags=NO_WINDOW, timeout=60)

    extract(installer, ['tmp/bleupdate.exe'])
    extract(folder / 'tmp' / 'bleupdate.exe', ['app/' + name for name in RUNTIME])
    runtime = folder / 'app'
    for name in RUNTIME:
        if not (runtime / name).is_file():
            raise FileNotFoundError('Missing updater dependency ' + name)
    # Cebal loads these DLLs from the application directory.
    for dll in ('msvcp120.dll', 'msvcr120.dll'):
        (runtime / 'Microsoft.VC120.CRT' / dll).rename(runtime / dll)
    (runtime / 'Microsoft.VC120.CRT').rmdir()
    if 'v1.3.8' not in version(runtime / CLI):
        raise RuntimeError('Unexpected BLE updater version in SDK')
    return runtime


def ensure_updater(installer=None):
    existing = find_updater()
    if existing:
        return existing
    if sys.platform != 'win32':
        raise RuntimeError('The BLE SW Update Tool requires Windows.')
    if installer is None:
        installer = browser_installer()
    LOCAL.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=str(LOCAL.parent)) as work:
        folder = Path(work)
        sdk = get_installer(folder, installer)
        runtime = extract_cli(folder, sdk)
        runtime.rename(LOCAL)
    return LOCAL / CLI


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sdk', type=Path, help='Use a downloaded copy of ' + SDK_NAME)
    args = parser.parse_args()
    try:
        path = ensure_updater(args.sdk)
        print(version(path), 'at', path)
    except KeyboardInterrupt:
        raise SystemExit('Setup cancelled.')
    except InstallerNeeded as error:
        raise SystemExit('{}\nDownload {} and rerun with --sdk PATH'.format(error, SDK_URL))
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        raise SystemExit(str(error))
