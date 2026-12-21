# SD Programmer

This repository contains the code for uploading bootloader and
firmware to a MX2+ system.

## Run on Windows

Install [Python 3.12](https://www.python.org/downloads/windows/) with the `python` command on PATH. From PowerShell, run

```powershell
git clone https://github.com/solnus/sd-programmer.git
cd sd-programmer
.\run.cmd
```

The launcher creates a local `.venv` and installs PyQt5 and pyserial when missing. The first launch needs internet access. Use `.\run.cmd --test` to run the offline tests in that environment without opening the wizard.

> [!WARNING]
> Selecting files prepares the tools. **Next starts bootloader programming and can erase the MCU flash.** The wizard can then advance automatically through the application and radio writes. Stay on the welcome page to check setup.

## BLE updater

Select a prebuilt SmartDrive **`.fw`** in the startup picker or with **Ctrl+B**. The [setup code](ble_tool.py) checks for `C:\Bluegiga\BleUpdate\bleupdate-cli.exe` first, then the per-user copy. Skipping the BLE picker avoids downloading the radio tools.

When the updater is missing, setup looks for `Bluegiga-ble-1.5.0-137.exe` in your Windows Downloads folder and in `\Downloads` on the programmer’s drive. Browser copies such as `Bluegiga-ble-1.5.0-137 (1).exe` work too.

If setup cannot find a verified copy, it opens the [Silicon Labs SDK download](https://www.silabs.com/documents/login/software/Bluegiga-ble-1.5.0-137.exe) in your default browser. Complete any browser prompts. Setup continues automatically when the installer finishes downloading. Use **Choose file** if you saved it elsewhere or want to select an installed `bleupdate-cli.exe`.

Setup downloads [innoextract 1.9](https://github.com/dscharrer/innoextract/releases/tag/1.9) and verifies both SHA-256 hashes before extracting only the BLE SW Update Tool 1.3.8 command-line runtime. It checks the CLI version and caches the runtime in `%LOCALAPPDATA%\sd-programmer\BleUpdate-1.3.8`. **Help → BLE Programmer Info** shows the active path. The [TI CC Debugger](https://www.ti.com/tool/CC-DEBUGGER) and its Windows driver are separate hardware requirements.

To prepare the updater without opening the wizard or talking to a device, run `python ble_tool.py`. It waits up to three minutes for a browser download. Press **Ctrl+C** to cancel or supply a saved installer directly.

```powershell
python ble_tool.py --sdk "$HOME\Downloads\Bluegiga-ble-1.5.0-137.exe"
```

The cached CLI works offline. The programmer invokes `list`, `get`, then `update` with the selected firmware. The setup checks do not establish that an image is compatible with your hardware.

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

## Build the Windows executable

After running `.\run.cmd --test`, build from the repository root.

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller==6.16.0
.\.venv\Scripts\python.exe -m PyInstaller programmer.spec
```

The resulting `dist\Programmer.exe` includes the LPC tools and the BLE setup code. It uses the same first-use download and per-user cache as the source version. The Bluegiga binaries stay off GitHub.
