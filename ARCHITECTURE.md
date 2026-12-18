# Linux design

Decision on 2026-12-17: embed the upstream Rust engine and lease only the radio from Owly 0.5.0. No setuid client, raw socket in the user process, hidden background installation, broad sudo wrapper or driver handoff.

```text
desktop user
  desktop/nekodrop.py (GTK 4) ── desktop/bridge.py ── private JSON pipes
  CLI or desktop child (dist/nekodrop-linux)
     ├── diagnostics.rs ─── sysfs, iw, nmcli, BlueZ properties
     ├── session.rs ─────── consent, selection, Ctrl+C, profile verification
     ├── engine.rs ──────── NekoDrop AirDrop + transfer crates
     │      ├── beacon/linux.rs ─── BlueZ D-Bus advertising manager
     │      ├── mDNS / DNS-SD ───── scoped IPv6, UDP 5353
     │      └── HTTPS transfer ──── scoped IPv6 on awdl0 → private inbox
     └── radio.rs ───────── system D-Bus, Owly Radio1
                              │ polkit
system service                ▼
  owlyd ── lease owner, journal, NetworkManager, nl80211
     └── owly-radio + owly-awdl ── monitor and TAP awdl0 ↔ Apple AWDL
```

## Lifecycle

1. `doctor` reads the host without an acquire call. `check` uses two identities, ::1, temporary folders and no beacon. Exclusive sessions require an explicit Wi-Fi pause flag. The AX201 trial has a separate concurrent-only handshake. Both reject root and detected SSH sessions. The CLI requires an interactive terminal. The desktop app spawns its child only after confirmation, with a second startup message over pipes. That message is an application protocol check. Local authorization remains with polkit.
2. Validate regular input files and duplicate names. Read the service's capability report, require a tested driver profile and no missing prerequisites. Record the active NetworkManager connection UUID in memory without printing it.
3. Ask `io.github.t4t5.Owly.Radio1` for a 600-second owner-bound lease. Its systemd service has CAP_NET_ADMIN and CAP_NET_RAW, a polkit gate, a restricted device policy and no access to users' home directories. The supplied package permits active local sessions to acquire. See the [service unit](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/packaging/owlyd.service) and [policy](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/packaging/io.github.t4t5.Owly.policy).
4. In exclusive mode the helper takes the station out of NetworkManager control temporarily, sets up the ad-hoc link and monitor, runs AWDL and creates a nonpersistent TAP. The client checks the returned name, interface index and link-local address against the kernel before serving. It repeats the check while active.
5. Bind a scoped TLS listener, start the mDNS responder and use the requested announcement bursts. Supplying files or entering `look` starts the browser and a BlueZ sender beacon. Failure to advertise leaves manual share-sheet discovery available. The client does not power on an adapter.
6. Expose only discovered AirDrop receivers. Use a session-local number tied to an opaque upstream target token. Never choose a receiver automatically. The TLS certificate associated with that selection is checked on delivery. Show each offer and require a matching decision. Progress and terminal events are newline-delimited JSON on stdout. Prompts and recovery diagnostics use stderr.
7. On quit, EOF, INT, TERM, HUP, link failure or timeout, stop the engine and release the lease. A local timeout starts cleanup at approximately 590 seconds. The independent service ends a lease on expiry, link loss or disappearance of its D-Bus owner. It [journals undo operations](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/crates/owly-radio/src/journal.rs) before changes under /run/owly and replays them in reverse on teardown or restart. The journal is volatile. If a connection existed, the CLI checks its original UUID and connected state after release. This does not test DNS or internet connectivity. The first live trial ended on owner loss. The station was connected afterward, with the prior profile match still unverified.

## Trust boundaries

- The privileged process owns the radio, low-level link and recovery state. It does not parse incoming AirDrop files. The application never accepts arbitrary shell commands from the bus or a phone.
- NekoDrop uses self-signed TLS and does not establish Apple identity. Names and offers are claims by a remote device. Approve expected transfers only. There is no automatic execution, file preview, or URL opening.
- The Linux client creates private directories for the inbox and keys. Existing aliases at those paths are rejected. The engine flattens incoming names, ignores archive links and non-file members, uses create-new with collision numbering and rolls back extraction failures. Linux preview writes are disabled. A hard crash can leave a partial file. A consent prompt covers the transfer, not a cryptographically bound archive manifest.
- TLS connection slots, event queue, mDNS caches, concurrent upload slots, metadata size, archive members and extraction size are bounded. The configured receive budget is 20% of free disk space per transfer with upstream reserve checks. Hashing is offloaded. A hash of the received file alone cannot establish sender integrity.
- The client is for one local interactive session. Peer and filename events may contain sensitive information. No transfer log or history is persisted automatically.

## Upstream boundary

The import is based on NekoDrop 19b3ea963768f4f4d0f11d39a0e69640b9566ef2. Only two crates were copied. Cargo workspace metadata was reduced and an example referencing the absent Windows tree was excluded. Compare the vendored directories with [the original crates](https://github.com/zheznanohana/nekodrop/tree/19b3ea963768f4f4d0f11d39a0e69640b9566ef2/rust/crates). The Linux integration dates from 17 December 2026 and the TLS migration from 18 December.

| File under vendor/nekodrop-airdrop | Linux changes |
| --- | --- |
| Cargo.toml, src/beacon.rs, src/beacon/linux.rs | Linux zbus dependency and BlueZ registration behind the publisher boundary |
| src/engine.rs | Bounded event channel, omit preview data, saturate announced totals |
| src/receiver.rs | Bind scoped address or localhost, honor ephemeral port, cap connections, preflight mDNS, disable preview files, accept lease timing |
| src/mdns.rs | Bounded caches and query sets, lease-aware repeat timing |
| src/looking.rs | Merge live radio peer addresses into scoped discovery, still require /Discover |
| src/extract.rs | Guard the extraction limit against overflow |
| Cargo.toml, src/identity.rs, src/identity_key.rs | Use Graviola for the rustls provider and P-256 signer, guard CPU features and preserve existing PKCS#8 identities. Remove the Windows key generator. See [licensing](LICENSING.md). |
| src/cli.rs | Update the self-test description for the new key generator |

The transfer crate source is unchanged. Interop tests run an independent upstream Owly peer in a separate process.

## Desktop integration

The original GPUI crate depends directly on the Windows shell and platform crates, Windows APIs and a Windows resources build step. This build uses PyGObject, GTK 4 and libadwaita, retaining the original radar, list, file tray and inbox workflow. The upstream icon and cat mark are from [NekoDrop 19b3ea9](https://github.com/zheznanohana/nekodrop/tree/19b3ea963768f4f4d0f11d39a0e69640b9566ef2/app/assets). The Cairo laptop adapts the projection, keyboard and pointer-controlled hinge from [Lucas Marques's Hairline](https://github.com/lucasmarkes/hairline/blob/main/packages/hairline/src/figures/laptop.ts) with the [MIT notice](desktop/assets/HAIRLINE-LICENSE). There is no embedded browser.

GTK owns the dialogs, in-memory history and optional StatusNotifierItem. The tray exposes only a window activation action. The child process accepts JSON messages on inherited stdin and emits one JSON event per line. It has no desktop command socket. It matches each selected target to the current discovery token, revalidates every input batch and only answers a pending request ID. Incoming links are declined before a prompt. Reader and writer threads keep pipes off the GTK thread. Session exit clears all peer tokens. Closing normally waits for release and verification. Unexpected window exit closes the pipes and Owly independently tracks D-Bus ownership.


## AX201 trial

The optional GUI route starts `scripts/ax201-trial.py --desktop` after a user choice. The supervisor checks for an idle Owly service, the selected AX201, a connected station, an unused secondary interface and no pending recovery journal. A transient systemd unit temporarily conflicts with the packaged daemon. Only the radio helper runs with network administration and raw socket capabilities. Ubuntu authorization is required. No package, network profile or persistent unit file is changed.

The temporary daemon owns the usual bus name. It accepts only a timed `AcquireConcurrent`, with the same polkit action and lease ownership rules. The client checks the exact untested profile and requires a concurrent response. A mode change between probe and startup causes a refusal. The radio library rechecks the physical card, permitted channel and interface availability. Recovery records interface indices. A gateway watchdog, expiry, owner loss or explicit release ends the session. The helper exits after one session, with a startup timeout if no lease is acquired. The packaged service is D-Bus activatable afterward.

The diagnostic `--start` path uses a separate development window and samples station continuity and gateway latency. Normal NekoDrop uses the same GTK window for its guarded session. The privileged process never receives file contents or consent decisions.
