# Verification log and iPhone procedure

## TLS migration

**18 December 2026** · After switching both TLS and local key generation to Graviola 0.3.4, 57 workspace tests passed. The three ignored fixtures were exercised separately through the TLS exchange, private D-Bus contract (including the concurrent path) and GTK driver. The GTK test covered cancellation, rejection, device expiry and byte equality. The independent Owly peer sent gzip and DVZip and received a file in return. SHA-256 matched in each direction.

A temporary P-256 identity made with rcgen 0.13.2 and ring 0.17.14 was loaded by the new release engine. A Python TLS client trusted that test certificate and negotiated TLS 1.2 and 1.3 on IPv6 loopback. Both PEM files stayed byte-for-byte identical. The locked release check reviewed 115 external Rust packages on Linux x86-64 and found no compiled ring artifact.

The new build also received two files from a physical iPhone in the [instrumented tests](#graviola-on-a-physical-iphone). The [outbound test](#linux-to-iphone-send) also passed with a physical iPhone.

## AX201 concurrent receive

### Graviola on a physical iPhone

**18 December 2026 · iPhone → Linux, revision `2bf8f18`**. The instrumented GTK window ran the new Graviola 0.3.4 client. Its SHA-256 matched the audited release client. All application code, build scripts and manifests matched the publication branch. See the [sanitized trial output](evidence/ax201-graviola.txt).

The user accepted both offers in GTK. The receiver reported storage twice and the inbox contained two separate files of 253,167 bytes each. No sender digest was available for either file. The station stayed on channel 157 with AirDrop on channel 6.

| Observation | First session | Second session |
| --- | --- | --- |
| YouTube playback | User did not check | User reported continuous playback |
| Baseline gateway replies and p95 | 12/12, 4.803 ms | 12/12, 3.746 ms |
| Active gateway replies and p95 | 94/94, 59.467 ms | 49/49, 51.886 ms |
| Increase in p95 | 54.664 ms | 48.140 ms |
| Wi-Fi samples matching the initial connection | 100/100 | 58/58 |
| Approximate radio lease duration | 94 seconds | 50 seconds |
| Temporary interfaces removed, packaged Owly active and idle | Yes | Yes |

All 158 station samples matched the initial access point, gateway, carrier change count, NetworkManager profile, channel and interface index for their session. Each run ended with a separate read-only check of the channel and service state. Lease times include discovery, approval and the shutdown delay.

The first run exceeded the 50 ms investigation threshold. The second came close. Gateway probes measure only the local path and YouTube can buffer ahead. Longer tests and unbuffered calls are still needed to assess the impact on other internet activity.

### Earlier TLS implementation

**18 December 2026 · First measured iPhone → Linux transfer**. Ubuntu 24.04.4, kernel `7.0.0-44-generic`, Intel AX201 `8086:06f0`, subsystem `8086:0074`, `iwlwifi` firmware `77.b405f9d4.0`. The user kept YouTube playing, sent a file from the iPhone, approved it in GTK and reported continuous playback. The phone model and iOS version were not recorded.

| Measurement | Observation |
| --- | --- |
| Real radio | Managed station on 157 at 5785 MHz, secondary P2P group owner on 6 at 2437 MHz, monitor and awdl0 present |
| AirDrop | One offer, accepted, incoming data, stored event. Exactly one new regular file in the inbox during the measured window, 292,682 bytes. No sender hash available. |
| Station | 56 samples across setup, use and release. No observed changes to the access point, gateway, carrier change counter, NetworkManager profile, channel or interface index |
| Local gateway | Baseline 12/12 replies, p95 2.981 ms. During the lease 49/49 replies, p95 53.715 ms. Increase of 50.734 ms exceeds the proposed 50 ms investigation threshold. This short run cannot establish the cause. |
| Release | Lease lasted about 48 s including wait and cleanup delay. The helper exited successfully, all three temporary interfaces disappeared and packaged Owly was active again. |

This establishes a first successful concurrent receive. YouTube can buffer ahead. These measurements do not rule out short internet stalls or qualify video calls. No speed estimate should be inferred from lease duration or a throttled progress event. See [sanitized evidence](evidence/ax201-concurrent.txt).

### Repeat from the desktop

1. Reopen NekoDrop. Select **Start AirDrop → Keep Wi-Fi on** and authenticate in Ubuntu if prompted. This test build uses an experimental helper for a single session. Wait for AirDrop to be ready.
2. With YouTube playing, share a small, non-sensitive file using the iPhone AirDrop sheet. Choose **NekoDrop**. Verify the request and press **Accept** on Linux. Check the inbox, then press **Stop AirDrop**.
3. Verify that the stream continued, the prior connection is intact and the temporary interfaces are gone. If startup fails, the app will not request a Wi-Fi pause automatically. **Pause Wi-Fi…** is a separate opt-in.

All three instrumented tests used the dedicated trial window, with discovery of send targets off and automatic teardown 15 seconds after storage. The regular start-dialog shortcut, the idle startup deadline and its error handling were added afterward. The shortcut keeps the normal discovery preference and supports multiple transfers until stopped or timed out. The user also reported the regular shortcut working. The regular shortcut has no recorded gateway and latency measurements.

### Build and reproduce

Requires the pinned Owly source, the normal installed service and its D-Bus and polkit policies. Build as a normal user. The build writes two test executables and the MIT notice to `dist/`. No system files are replaced.

```sh
python3 scripts/owly.py ax201
python3 tests/ax201.py
python3 scripts/ax201-trial.py --check
```

Pass `--source /path/to/owly` to the build to use a Git clone with the pinned revision. To repeat the instrumented live trial explicitly, run `python3 scripts/ax201-trial.py --start` from a local desktop terminal after saving work. The helper needs Ubuntu authorization and probes the local router. Close any earlier test window first. The diagnostic version reports counters only. The desktop receiver always runs as the signed-in user. The radio profile remains untested upstream.

## Recorded on 2026-12-17

| Check | Observed result |
| --- | --- |
| Host inspection | Found actual AX201 Wi-Fi and Bluetooth, channel, firmware, interface combinations and D-Bus advertiser slots. [Details](HARDWARE_COMPATIBILITY.md) |
| Rust 1.93.0 build | Debug and optimized client, upstream engine test binary, independent Owly peer, release owlyd and owly CLI built. The .deb was built twice locally. No installation |
| Workspace | 53 passed in the desktop build. The private service and localhost tests run separately. The desktop fixture requires the GTK test driver. [Test names](evidence/suite.txt) |
| Clippy and formatting | Client and test targets passed Clippy with warnings denied and no dependency linting. New Rust files formatted. Imported source kept close to upstream |
| Owly | 35 AWDL library tests and 28 injection-backend tests passed. The latter use fake system operations, including setup failure and journal recovery. No live injection was attempted |
| D-Bus | A private bus and owlyd's test backend verified RPC signatures, link metadata, peer address conversion, explicit release and owner disappearance. No real interface was created |
| NekoDrop self-check | Two listeners bound to IPv6 localhost, separate certificates. Rejection, cancellation during /Ask, acceptance, two files, collision preservation and hashes passed. [Release output](evidence/loopback.json) |
| Independent interop | Owly to NekoDrop via gzip and DVZip, then NekoDrop to Owly. Every 208,981-byte random payload matched its source. [SHA-256 log](evidence/interop.txt). Loopback does not exercise BLE, multicast or the radio |
| Storage | Nested traversal name plus an existing symlink, cancelled extraction, over-budget payload, existing file and SHA-256 known-answer checks passed |
| Package checks | Inspected contents and maintainer scripts, checked libraries with ldd and simulated apt resolution with recommendations disabled. Only owly would be installed, no removals or upgrades. No install was run |
| Physical phone | Native AirDrop visibility and one photo received successfully. Reverse transfer pending |

### First iPhone receive

The user confirmed NekoDrop appeared on the iPhone. The supplied progress log ended with a stored event and SHA-256. The file on disk was a regular JPEG with exactly 3,083,147 bytes, matching the announced total. A separate sha256sum matched the receiver digest. The final progress update was 3,031,191 bytes. Progress is throttled, so the stored event and file checks are the completion evidence. No source-side hash was supplied.

The host reported Owly 0.5.0-1 installed. The service journal showed channel 6, awdl0 up and termination on loss of the client connection (owner-gone). Afterward wlo1 was connected according to NetworkManager and no awdl0 or Owly interface remained. The original connection UUID was not independently compared, and no internet or BLE wake test was performed. This run does not establish simultaneous Wi-Fi support or phone receive capability. No photo, file hash or phone identifier was added to Git.

### Desktop checks

On this Ubuntu desktop, the personal launcher passed `desktop-file-validate`. The app acquired its application ID and exported the NekoDrop tray title. The first launcher test ended with the automation process. Starting the same window independently as a transient user process kept it open. The Rust radio child was absent and NetworkManager reported the existing Wi-Fi connection active. No live phone transfer or Wi-Fi pause was attempted in the desktop test.

The GTK integration test launches two independent instances of the Rust test binary. Its test-only entry point uses the private desktop protocol and binds exclusively to IPv6 localhost with separate identities and temporary inboxes. It cannot request an Owly lease. The GTK driver exercises native chooser cancellation, Wi-Fi prompt cancellation without spawning a process, regular file checks, the file drop handler, removal and deduplication, discovery, background hiding and reopening, stale target rejection, decline, send cancellation, accepted multi-file transfer and cleanup. It compares the received files with their sources byte for byte. The tray test reads the exported properties and menu and invokes the show action on a private session bus. These tests do not establish live iPhone compatibility or behavior of the desktop shell.

Run `scripts/test-desktop.sh` with the same Cargo environment and Xvfb available. Set `NEKODROP_CAPTURE=1` to capture the test windows with ImageMagick. The virtual display has no desktop portal. Proxy errors from the isolated picker and graphics acceleration warnings can appear in that environment. The desktop screenshot in the README shows the idle window.

### Failures and limitations observed during development

- Sandbox access to netlink, device nodes, D-Bus, registry DNS, local IP and Unix sockets was restricted. Host read-only probes and isolated socket tests worked outside that sandbox. Unsetting a conflicting LD_LIBRARY_PATH for subprocesses fixed git and bluetoothctl symbol errors.
- A missing channel field in an upstream test and a borrowed async closure failed compilation during integration. Both were corrected before the final suite. The installed toolchain lacked rustfmt and Clippy. Matching archives were verified against the local Rust manifest and run from the scratch directory.
- dpkg-shlibdeps warned about Ubuntu's merged-/usr dynamic loader diversion. Both unpacked binaries resolved their libraries and apt simulation succeeded. A later host check confirmed the package and active service.
- Before installation the Owly probe could not reach io.github.t4t5.Owly. It fell back to local hardware inspection. The current machine remained connected to Wi-Fi before and after these checks. That does not establish restoration.

## Reproduce locally

Run from the project root as a regular user. The first checksum verifies the text fixture. The second checks the locally built executable. The helper script fetches a pinned revision unless given `--source /path/to/owly`.

```sh
sha256sum -c SHA256SUMS
./scripts/build.sh
(cd dist && sha256sum -c client.sha256)
./dist/nekodrop-linux doctor
./dist/nekodrop-linux check
python3 tests/ax201.py
./scripts/test-desktop.sh
cargo clippy --locked -p nekodrop-linux --all-targets --no-deps -- -D warnings
cargo test --locked --test cli tls_exchange -- --ignored
python3 scripts/owly.py interop
```

The desktop test uses Xvfb, xauth, dbus-run-session and the GTK runtime. The optional Clippy command needs the matching Rust component. To repeat the private-bus test with your own build of the pinned helper, use a fresh output directory or the default Cargo target directory.

```sh
python3 scripts/owly.py package
OWLYD_TEST_BIN="$PWD/target/release/owlyd" cargo test --locked -p nekodrop-linux private_bus_contract -- --ignored
```

To repeat upstream checks in an Owly checkout at b611c30, run `cargo test --locked -p owly-awdl --lib` and `cargo test --locked -p owly-radio --test injection`. The test backend is confined to tests. The production CLI accepts only the system service.

## Linux to iPhone send

**18 December 2026** · The audited Graviola 0.3.4 build sent the bundled 165-byte `test-file.txt` using the regular GTK **Keep Wi-Fi on** flow on the Intel AX201. The test launcher preselected the fixture and logged transfer state. The user chose their iPhone and approved the send.

The client reported **Sent**. The user confirmed that the file arrived and opened on the iPhone. During the session a read-only check observed the station on channel 157, the concurrent group on channel 6 and the AirDrop interface up. This was a functional send check. A returned copy for a byte-for-byte comparison and continuous Wi-Fi measurements remain open.

## iPhone acceptance test

Run after accepting the package and Wi-Fi effects described in [README](README.md). Use a local console. Close network-dependent work. Keep a second terminal open. Do not start a separate Owly lease.

1. Record iOS version, device model, current Wi-Fi status and start time. Check `nmcli -f DEVICE,TYPE,STATE device status` and `owly doctor`. If the latter lists missing requirements, stop before the lease.
2. Turn on iPhone Wi-Fi and Bluetooth. Turn off Personal Hotspot. Set **Settings → General → AirDrop → Everyone for 10 Minutes**. Unlock both devices. Use a small photo and the bundled text file.
3. Run `./dist/nekodrop-linux session --allow-wifi-pause ./test-file.txt`. Watch for a receiving event and check `ip -6 addr show dev awdl0` in the other terminal. Expect a link-local IPv6 address during the lease only. If this fails, quit and check recovery.
4. In Photos choose **Share → AirDrop**. Wait up to 60 seconds. Record whether **NekoDrop** appears. Select it and first try `no r1` with the actual request ID. Verify the Linux inbox gained no file. Repeat and answer `yes r2`, substituting the displayed ID. Wait for a stored event and SHA-256. Check the saved photo. iOS may convert photos or supply associated files.
5. On Linux select the correct numbered iPhone with `send 1`. Use `look` if needed, and leave the share sheet open for discovery if BLE wake failed. Accept the file and save it in Files. Cancel if a code is required. Do not enter Apple credentials into this program.
6. In Files, share the unmodified test-file.txt back to NekoDrop. Approve the matching request. Compare the returned bytes using the actual saved name from the stored event if it was numbered.

```sh
sha256sum test-file.txt "$HOME/Downloads/NekoDrop/test-file.txt"
cmp test-file.txt "$HOME/Downloads/NekoDrop/test-file.txt" && echo 'Round trip matches'
```

Expected digest of the supplied text file is `25d026c79fe48a13e8fb00e21e4ac58e7c1f613a8e88ca5b1f81cd7b9ffe767b`. This verifies an unchanged round trip. For a photo, compute a source digest on the original representation before sharing if possible. A visual check alone does not prove identical bytes.

7. Type `quit`. Confirm the original Wi-Fi profile, normal traffic and disappearance of temporary interfaces. Restore your usual AirDrop receiving preference. Repeat once with Ctrl+C when idle only after normal cleanup has succeeded.

## Recovery

Allow the daemon time to give the station back. Inspect first. These commands make no network changes.

```sh
nmcli -f DEVICE,TYPE,STATE device status
iw dev
ip link show dev awdl0
systemctl status owlyd.service --no-pager
journalctl -u owlyd.service -n 60 --no-pager
```

An absent awdl0 is expected after teardown. If interrupted, a lease ends on owner loss or expiry. If the service crashed, systemd should restart it and replay its journal. If it is stopped with recovery pending, starting the installed helper with `sudo systemctl start owlyd.service` is an explicit administrator recovery action. Do not delete the journal. If Wi-Fi remains disconnected, reconnect to the original network from the desktop Wi-Fi menu. Do not unload iwlwifi or reset all networking. Redact identifiers in logs before sharing.
