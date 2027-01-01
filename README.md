# SD Programmer

All SmartDrive MX2 and MX2+ control boards use the same
[wired programming procedure](https://github.com/solnus/SmartDrive-MX2-Control-Board/blob/main/firmware/programming/README.md).
Use the USB serial adapter for the MCU bootloader and application, and the
TI CC Debugger for the BLE radio. Connect one USB tool at a time.

## Wired service commands

Use the [step-by-step guide and S3 diagrams](https://github.com/solnus/SmartDrive-MX2-Control-Board/blob/main/firmware/programming/README.md) with [service.cmd](service.cmd) on Windows. These commands stop after each step. Keep the wizard closed.

Run `.\service.cmd setup` to prepare the Python environment, the Bluegiga 1.3.8 updater and the bundled files. This step opens no hardware. Each write checks its file against the pinned SHA-256 in [service.py](service.py).

| Image | Command | Automatic checkpoint |
| --- | --- | --- |
| [BLE 2.0 programmer image](firmwares/SmartDriveBluetooth.2.0.fw) | `.\service.cmd flash-ble $job` | Matching radio identity and readback of all 49 firmware pages |
| [MCU bootloader 1.0](firmwares/ota-bootloader.hex) | `.\service.cmd flash-loader $job` | **Erases MCU user flash.** Requires lpc21isp verification before returning success |
| [MCU 3.3 application](firmwares/SmartDriveMCU.3.3.ota) | `.\service.cmd flash-mcu $job` | Loader Ready, payload length, both checksums and version 3.3 after restart |

The [control board build](https://github.com/solnus/SmartDrive-MX2-Control-Board/blob/main/BUILD.md) reproduces these files with `python build.py reference ble-fw`. The BLE 2.0 update preserves the radio bootloader and hardware defaults from the BLE 1.6 programmer image. The radio bootloader’s version is unknown. The separate `ota-bootloader.hex` file contains MCU bootloader 1.0 for the LPC2148.

The wired BLE image contains no unit-specific backup. Older firmware remains available for the original wizard.

### Backups and verification

The guide creates a timestamp with `$job = Get-Date -Format yyyyMMdd-HHmmss`. Keep the same ID, board, adapter and USB port for the whole procedure. The commands require one recognized serial adapter for MCU steps. They can identify the adapter but cannot detect a board swap on the same cable.

1. `.\service.cmd backup-mcu $job` reads the LPC2148 into a **new** folder, checks the ROM's transfer checksums and repeats sample reads. [mcu_backup.py](mcu_backup.py) uses a [temporary RAM program](mcu_vectors.s) to read the reset vectors hidden by the ROM. It checks three reads, overlap and the vector checksum. It never programs or erases flash. Power off after success to exit the reader.
2. `.\service.cmd backup-ble $job` runs the [BLE reader](#back-up-a-ble113-a-m256k) and keeps its verified result under `ble-before`. The BLE write saves a separate readback under `ble-after` and compares pages 0–47 and 126 with the decoded programmer image. Both original backups must verify before the first write.

Keep `%LOCALAPPDATA%\SmartDrive\Backups\<job>` private. The MCU image is `mcu\mcu-flash.bin` (500 KiB). The original ROM read, vector sample and checksums stay alongside it. The external EEPROM is outside this backup. Restoring the dumps is untested.

### MCU transfer diagnostics

The [ROM ISP protocol](https://www.nxp.com/docs/en/user-guide/UM10139.pdf#page=305) uses 38,400 baud. The service loader uses 115,200 baud on UART0. The application sender waits for Ready, sends the original header first and keeps the port open through reset. A timeout can occur during copying. Leave power on until the board finishes and investigate before attempting another write.

| MCU 3.3 phase | Expected reply in hex |
| --- | --- |
| Ready | `FE 02 0D 00 FF EF` |
| Calculated checksum, header checksum and payload length | `FF 3F 5D D9 FF 3F 5D D9 00 01 BC A4` |
| Installed and staged versions after restart | `33 33` |

Run `.\run.cmd --test` for offline tests with simulated devices.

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

## Back up a BLE113-A-M256K

Run [ble_backup.py](ble_backup.py) **before** programming to preserve the existing
radio flash. The standalone reader resets the radio, which interrupts Bluetooth.
It issues no erase or flash programming commands. Keep the wizard closed.

1. On 64-bit Windows, prepare the [BLE updater](#ble-updater) with
   `python ble_tool.py`. Install the [TI CC Debugger driver](https://www.ti.com/tool/CC-DEBUGGER).
   The reader uses the exact Bluegiga 1.3.8 CLI from that SDK, its embedded runtime
   and the .NET Framework 4 compiler. No separate Python 2 or SmartRF installation
   is needed.
2. Secure the unoccupied drive and isolate the motor. With the board off and
   USB disconnected, verify the radio model and the
   [U$14 harness wiring](https://github.com/solnus/SmartDrive-MX2-Control-Board/blob/main/firmware/programming/HARNESS.md#harness-wiring-diagram).
   Leave the USB serial adapter disconnected. Use the board's own supply.
   CC pin 2 senses target voltage. Leave CC pin 9 isolated.
3. Connect one CC Debugger, power the board, wait for startup, then press
   **RESET on the debugger**. Continue only on solid green.
   [TI's LED guide](https://www.ti.com/lit/ug/swru197h/swru197h.pdf#page=13)
   explains a red light. Close other programs using the debugger.
4. From the checkout, run the command below. Keep power steady until it exits.

```powershell
python ble_backup.py
```

The command checks the model and identity, reads the CC2541's 128 pages twice in
one connection, compares every byte, then rechecks the identity. A locked chip,
wrong size, missing identity or mismatch stops the backup. A verified capture
appears in a new timestamped folder under `%LOCALAPPDATA%\SmartDrive\Backups`.
Use `--output "D:\Private\Backups"` to select another parent outside this checkout.

**Keep the entire folder private.** `ble-flash.bin` holds 262,144 raw bytes,
including device-specific data. `ble-identity.txt` includes the address, serial
and license. `SHA256SUMS` covers both files. Pass the printed folder path to
verify those files offline, even without a debugger or SDK.

```powershell
python ble_backup.py --verify "D:\Private\Backups\BLE113-YYYYMMDD-HHMMSS-ffffff"
```

This captures main radio flash only. The separate chip information page,
LPC2148 firmware and external EEPROM are outside the capture. The raw file
cannot be selected as a Bluegiga `.fw` update. Restoration is untested.
When finished, power off and disconnect USB before removing the harness
and restoring the original BMS lead and run switches.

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
