# NekoDrop for Linux

Send and receive files through the iPhone's built-in AirDrop sheet from a GTK 4 desktop. No companion app or Apple account is required. This experimental Linux port combines the [NekoDrop Rust engine](https://github.com/zheznanohana/nekodrop/tree/19b3ea963768f4f4d0f11d39a0e69640b9566ef2) with a separate [Owly](https://github.com/t4t5/owly) radio service.

**Can I keep using Wi-Fi?** On one Intel AX201 laptop, Wi-Fi stayed connected during three measured iPhone transfers. All 143 router checks succeeded across two runs with the current build. The tester monitored YouTube during the second run and reported continuous playback. Router latency still rose by about 48–55 ms at the 95th percentile. The regular radio mode can interrupt Wi-Fi. The experimental concurrent mode is limited to the [tested configuration](#experimental-ax201-mode).

![NekoDrop showing the nearby devices radar, Start AirDrop and file tray](evidence/desktop.png)

## What has been tested

| Scenario | Result |
| --- | --- |
| iPhone → Linux on the AX201 | [3,083,147-byte photo received](TESTING.md#first-iphone-receive) using exclusive mode. Three [concurrent transfers](TESTING.md#ax201-concurrent-receive) succeeded with Wi-Fi connected, including [two 253,167-byte files on the Graviola build](TESTING.md#graviola-on-a-physical-iphone). |
| Current Linux build | [Bidirectional transfers](TESTING.md#tls-migration) verified on localhost against an independent Owly peer. GTK consent, cancellation, storage and device selection tested. |
| Linux → physical iPhone | The bundled text file [arrived and opened on an iPhone](TESTING.md#linux-to-iphone-send) in **Keep Wi-Fi on** mode. Pairing codes and Contacts Only are unsupported. |

Treat device names as unverified, accept only expected transfers and use non-sensitive test files.

## Build from source

The reference system is **Ubuntu 24.04 x86-64**. Use Rust 1.93 or newer with Cargo, a C toolchain, Git and Python 3. The desktop needs GTK 4.10+, libadwaita 1.5+, PyGObject and Cairo. On Ubuntu the relevant packages include `build-essential`, `git`, `python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-4.0` and `gir1.2-adw-1`.

The [TLS provider](LICENSING.md) requires a recent CPU. On x86-64 the client checks AES, SSSE3, AVX, AVX2, BMI1, BMI2, ADX and PCLMULQDQ. The untested AArch64 path checks NEON, AES, SHA2 and PMULL. Other architectures are unsupported.

From the repository root, run as your regular user. The build runs tests, checks the compiled dependencies and stages the client in `dist/`. These diagnostics leave the radio alone.

```sh
./scripts/build.sh
(cd dist && sha256sum -c client.sha256)
./dist/nekodrop-linux check
./dist/nekodrop-linux doctor
```

Expect `loopback_passed` from the IPv6 localhost exchange. A missing Owly service is expected before installation. To preview the desktop directly, run `/usr/bin/python3 -Es desktop/nekodrop.py`. To add an app menu entry, run `./scripts/install-desktop.sh`. The launcher uses this checkout, so keep it in place.

## Set up the radio service

Physical transfers need compatible hardware, BlueZ, NetworkManager, systemd, D-Bus, polkit and Owly. [Check hardware support](HARDWARE_COMPATIBILITY.md) before installing anything. If you already have the compatible Owly service, skip the package build and installation and run `owly doctor`.

On Ubuntu amd64, build the pinned Owly 0.5.0 package with Git, Cargo, `tar` and `dpkg-dev`. Inspect the unsigned package before installing.

```sh
python3 scripts/owly.py package
dpkg-deb -c dist/owly_0.5.0-1_amd64.deb
```

Installation adds a privileged radio service, a CLI, D-Bus and polkit rules, a NetworkManager exclusion for virtual interfaces and an awdl0 link rule. It reloads configuration. Use a local console and save online work first. Never run the client or desktop as root.

```sh
sudo apt install --no-install-recommends ./dist/owly_0.5.0-1_amd64.deb
owly doctor
```

### Experimental AX201 mode

**Keep Wi-Fi on** is opt-in. It requires the installed Owly service and a matching `iwlwifi` AX201 (`8086:06f0`, subsystem `8086:0074`, station `wlo1`). All three measured sessions used the same laptop and a 5 GHz Wi-Fi connection on channel 157 with AirDrop on channel 6. Expect possible slowdown or stalls.

```sh
python3 scripts/owly.py ax201
python3 tests/ax201.py
```

The build stages a separate client and patched Owly helper. On session start Ubuntu may request authorization to run that helper as a temporary system service. Only authorize code you trust from a checkout other users cannot modify. It temporarily replaces the idle service and refuses to fall back to exclusive mode. See the [test and recovery instructions](TESTING.md#ax201-concurrent-receive).

## Use the desktop app

Press **Super**, search for **NekoDrop** and open it. Opening the app or adding files leaves Wi-Fi alone.

1. Choose **Start AirDrop**. On a supported AX201 test setup choose **Keep Wi-Fi on** and authorize the temporary helper in Ubuntu if prompted. Wait for the session countdown. **Pause Wi-Fi…** asks separately before using the regular exclusive mode, which can interrupt internet access for up to ten minutes.
2. **Receive** by selecting a file on the iPhone and choosing **Share → AirDrop → NekoDrop**. Check the name and files on the laptop, then choose **Accept** or **Decline**. **Open folder** shows `~/Downloads/NekoDrop`. The app never opens a received file.
3. **Send** by enabling **Everyone for 10 Minutes** in the iPhone's AirDrop settings and keeping the phone awake. Drag one or more files onto the window or use **Add files**. Choose the phone in Radar or List, confirm the files and press **Send**. Accept on the iPhone. You can also drop files onto a device. Verify the recipient, since device names are unverified. If a code is required, cancel. Pairing codes are unsupported.
4. Choose **Stop AirDrop** to release the adapter early. Check Wi-Fi after the session. The engine checks the original NetworkManager profile after the session. See [recovery](TESTING.md#recovery) if it cannot reconnect.

The clock button opens history. Settings let you switch to receive-only mode, toggle desktop notifications and keep an active session running when the window closes. Reopen NekoDrop from the app menu or a supported system tray. The session still expires. Settings and the last 100 transfer entries stay in memory until quit. **Ctrl+O** adds files, **Ctrl+H** opens history and **Ctrl+,** opens settings.

## Optional command-line session

If the probe reports a missing requirement, resolve it before starting. To allow a Wi-Fi pause, run this as your desktop user from a local terminal.

```sh
./dist/nekodrop-linux session --allow-wifi-pause ./test-file.txt
```

1. On iPhone, turn on Wi-Fi and Bluetooth, turn off Personal Hotspot and choose **Settings → General → AirDrop → Everyone for 10 Minutes**. Keep the phone awake and unlocked.
2. Open **Photos → a small, non-sensitive photo → Share → AirDrop**. Look for **NekoDrop**. Select it. Check the offer in the terminal and type `yes r1` using the actual ID shown. Use `no r1` to reject. Check `~/Downloads/NekoDrop/` and the printed SHA-256.
3. On Linux, wait for a numbered receiver. Type `look` to request discovery again. Verify the device, then type `send 1` using its actual number. Accept on iPhone and save the text file to Files. If iOS demands a code, cancel and record the iOS version and prompt. Code pairing is unsupported.
4. Share that unchanged text file back from Files. Compare it with the original using [the test checklist](TESTING.md#iphone-acceptance-test). A photo may have been converted by iOS.
5. Type `quit` and wait for the profile check. Confirm Wi-Fi works. The lease expires after ten minutes even if you forget. See [recovery](TESTING.md#recovery) if reconnecting fails. Return AirDrop to your usual receiving setting.

| Command during a session | Effect |
| --- | --- |
| `yes r1`, `no r1` | Decide on one incoming offer |
| `look` | Start or refresh device discovery |
| `send 1` | Offer all files selected at launch to device 1 |
| `cancel s1`, `cancel r1` | Cancel a send, decline a pending offer or stop an active upload |
| `quit` or Ctrl+C | Stop, release the radio and check the previous NetworkManager profile |

For receive-only use, omit the file argument. To send multiple files, supply multiple regular paths at startup. Names on the radio are unverified. Only accept an offer you are expecting. Avoid confidential material and do not automatically open received files.

## Removal

To remove the launcher, delete only `io.github.nekodrop.Linux.desktop` under `~/.local/share/applications` and `io.github.nekodrop.Linux.png` under `~/.local/share/icons/hicolor/512x512/apps` (or the corresponding XDG data directory).

To remove an installed helper, quit all sessions first, then use `sudo apt remove owly`. Removing the package leaves received files and the private local certificate in place. The NekoDrop CLI runs directly from this directory.

[Research](RESEARCH.md) · [Hardware](HARDWARE_COMPATIBILITY.md) · [Architecture](ARCHITECTURE.md) · [Tests](TESTING.md) · [Known issues](KNOWN_ISSUES.md) · [Roadmap](ROADMAP.md) · [Maintainer guide](AGENTS.md)

## License

[GPL-2.0-only](LICENSE). See [licensing and credits](LICENSING.md) and the [Linux dependency inventory](DEPENDENCIES.md). This is an independent source distribution.
