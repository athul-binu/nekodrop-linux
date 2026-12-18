# Roadmap and release criteria

## Stage 1 — local protocol proof

- [x] Inspect the actual laptop and independently query Owly without acquiring the radio.
- [x] Import a minimal NekoDrop engine, add scoped Linux I/O, BlueZ advertising, a bounded lease and terminal approval.
- [x] Build a separate Ubuntu helper package and a release CLI. Exercise a private D-Bus contract, including owner loss.
- [x] Exchange real payloads on IPv6 loopback between NekoDrop and an independent Owly implementation. Compare SHA-256 and test cancellation, refusal, cleanup and collision handling.

## Stage 2 — physical milestone

Follow [the iPhone procedure](TESTING.md#iphone-acceptance-test). Record the phone model, iOS build, kernel, firmware, observed channel, failures, latency and restored state. Do not mark a step complete using localhost results.

- [x] Confirm installed Owly service and live awdl0 on channel 6.
- [x] Observe NekoDrop in the iPhone's native AirDrop sheet.
- [x] Receive a real photo and check the saved size and hash against the receiver log. See the [field report](TESTING.md#first-iphone-receive).
- [x] Receive one iPhone file on the AX201 with Wi-Fi associated, YouTube playing and the temporary interfaces cleaned up. [Results](TESTING.md#ax201-concurrent-receive)
- [x] Receive files from a physical iPhone on two separate Graviola sessions in the [instrumented AX201 window](TESTING.md#graviola-on-a-physical-iphone). Confirm Wi-Fi association and service restoration in both sessions and continuous YouTube playback in the second.
- [ ] Repeat with instrumentation through the regular GTK shortcut and investigate the latency increase. Compare idle, streaming-only and transfer runs over ten minutes, then measure larger files and both directions over multiple leases.
- [ ] Confirm a refusal saves nothing in a live session.
- [x] [Send the supplied file to the iPhone](TESTING.md#linux-to-iphone-send) and verify that it opens.
- [ ] Compare a copy returned from the iPhone byte for byte.
- [ ] Verify original NetworkManager profile, internet access, disappearance of transient interfaces and no active beacon after quit and Ctrl+C.
- [ ] Repeat small transfers on at least three fresh leases with the same build. Two Graviola receives and one send passed on separate leases. Test code-required iOS behavior separately. Record actual throughput and failure causes before changing timing.

## Stage 3 — reliability and release engineering

- Validate partial/cancelled large transfers, disk pressure, Unicode, Live Photos, malicious archive layouts and mismatched offer metadata. Add atomic publication and explicit incomplete-file tracking across power loss.
- Add structured diagnostics for each stage without logging peer identity by default, progress rate, grace before expiry and coordinated shutdown of active sends. Test suspend, service crash, interrupted acquisition and journal replay on approved hardware.
- Test other driver profiles independently. Pursue concurrent operation only with positive evidence on the specific device and a controlled restoration test. Keep the built-in adapter first. No firmware, kernel or regulatory changes by default.
- Review anonymous identity, consent, polkit scope, dependency licenses and supply-chain security. Review the provider pin for security updates and verify corresponding source and notices before binary releases. Test a clean Ubuntu package install and removal before promising other distributions.

## Stage 4 — desktop

- [x] Add a native GTK 4 radar and list, file selection and drop targets, explicit device choice, accept and decline, progress, speed, cancel and in-memory history. Keep radio control with Owly.
- [x] Add desktop registration, optional background reception, discovery controls, a session countdown, notifications, a StatusNotifier menu and recovery error feedback.
- [x] Verify two GTK clients over IPv6 localhost with actual transfers and verify tray activation on a private bus.
- [x] Check both directions on a physical iPhone from the GUI.
- [ ] Check normal and interrupted recovery, notification delivery and the visible tray menu on GNOME and KDE. Investigate configurable duration within the lease limit.
