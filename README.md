# SD Programmer

This repository contains the code for uploading bootloader and
firmware to a MX2+ system.

## MCU serial adapter

Use the [Adafruit 954](https://www.digikey.com/en/products/detail/adafruit-industries-llc/954/7064488) for a new harness. Its individual leads splice directly to a verified board pigtail. The [FTDI TTL-232R-3V3](https://ftdichip.com/products/ttl-232r-3v3/) in the [original cable photo](images/cable.jpg) also works with this fork. Both use 3.3 V UART logic. The CC Debugger handles the BLE radio separately.

| Board signal | [Adafruit 954](https://www.adafruit.com/product/954) | [FTDI TTL-232R-3V3](https://ftdichip.com/Support/Documents/DataSheets/Cables/DS_TTL-232R_CABLES.pdf#page=11) |
| --- | --- | --- |
| Logic ground | Black | Pin 1, black |
| MCU RXD0 | Green (adapter TX) | Pin 4, orange |
| MCU TXD0 | White (adapter RX) | Pin 5, yellow |
| Leave isolated | Red (+5 V) | Pins 2, 3 (+5 V) and 6 |

Disconnect USB and board power before assembly. Verify the board connector and each signal by continuity. Splice only ground, TX and RX. Insulate each unused lead separately. Keep the drive on its own supply. The wire colors in the photo apply to the original adapter.

1. Install the [Silicon Labs CP210x driver](https://www.silabs.com/software-and-tools/usb-to-uart-bridge-vcp-drivers) or [FTDI VCP driver](https://ftdichip.com/drivers/vcp-drivers/) if Windows does not show a COM port. Older Adafruit 954 cables may use a Prolific PL2303.
2. Run this fork from source or rebuild the executable. Existing executables retain their original port filter.
3. Check **Serial Port** on the welcome page. The picker displays the COM port and USB bridge family. One detected adapter is selected at startup. If several are present, choose the correct one. A matching chip does not verify the cable voltage or the attached device.
4. Use **Ctrl+R** after plugging or unplugging a cable. Refresh does not open ports. If the selected adapter disappears, choose the intended port again. Close other programs using that port before programming.

> [!WARNING]
> **Next starts bootloader programming and can erase the MCU flash.** To check port detection, stay on the welcome page.

The adapter tests use simulated ports and mocked transfers. Run `python -m unittest discover -s tests` from the repository root with PyQt5 and pyserial installed. Hardware operation still needs bench verification.

## Creating the Executable

Since the programmer is written in python, which requires many
dependencies to be installed and is not easily packaged for other
people (and other platforms) to use, it must be converted into an
executable for whatever platforms are required. To perform this
conversion into an executable, the user needs to install the
`PyInstaller` library, which turns a python script into an executable
and set of libraries that can be packed into an installer or as a
simiple zip/archive that can be unpacked onto the target devices. The
steps for this creations are:

```bash
pip install pyInstaller
pyinstaller ./programmer.spec
```

This will install the `pyInstaller` library and then create a
`./programmer.exe`. The `./programmer.exe` can be redistributed
as a standalone executable with its required libraries.

## Execution with Python

From the repository root on Windows, use a virtual environment with Python 3.12 to run from source.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pyserial==3.5 PyQt5==5.15.11
.\.venv\Scripts\python.exe program.py
```

For the original Python 3.6 Pipenv environment, run

```bash
pipenv install
pipenv shell
python ./program.py
```
