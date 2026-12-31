"""Read-only worker for the 32-bit Python 2.7 runtime in BLE SW Update 1.3.8.

Loaded by ble_backup.py. Keep this file compatible with both Python 2.7 and
the Python 3 offline tests. The host supplies an exclusive temporary path.
"""
import sys


def read_twice(api):
    devices = api.BleFlash.enum_ebs()
    if len(devices) != 1 or devices[0].ebStr != 'CC Debugger':
        raise RuntimeError('Connect exactly one TI CC Debugger.')
    if devices[0].chipStr != 'CC2541':
        raise RuntimeError('Expected CC2541. Check target power, wiring and RESET.')
    radio = api.BleFlash(devices[0])
    radio.connect()
    try:
        radio.fail_if_chip_is_unresponsive()
        if radio.is_debug_locked():
            raise RuntimeError('Radio read protection is enabled. No backup made.')
        chip = radio.chip
        if (chip.GetFlashPageCount(), chip.GetFlashPageSize()) != (128, 2048):
            raise RuntimeError('Expected a 256 KiB radio.')

        def read_page(page):
            data = chip.ReadFlashPageStr(page)
            if len(data) != 2048:
                raise RuntimeError('Short read on page %d.' % page)
            return data

        pages = [read_page(i) for i in range(128)]
        for i, expected in enumerate(pages):
            if expected != read_page(i):
                raise RuntimeError('Second read differs on page %d.' % i)
        return b''.join(pages)
    finally:
        radio.disconnect()


def capture(destination):
    # The SDK ships its Python modules as a ZIP appended to the CLI.
    import imp
    sys.path[:] = ['bleupdate-cli.exe', '.']
    sys.modules['cebal.cebal_ext'] = imp.load_dynamic(
        'cebal_ext', './cebal.cebal_ext.pyd')
    import bleflash.bleflash as api
    image = read_twice(api)
    with open(destination, 'wb') as output:
        output.write(image)
