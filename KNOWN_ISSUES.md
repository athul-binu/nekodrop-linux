# Known issues and limits

| Symptom or risk | Current evidence | Next action |
| --- | --- | --- |
| ServiceUnknown for Owly | Expected until the local .deb is installed and D-Bus can activate the service | Review [installation](README.md). Avoid running the whole CLI as root |
| Higher latency in concurrent mode | One successful AX201 session increased gateway p95 by about 51 ms | Avoid critical calls while testing. Repeat under controlled load and on other channels. |
| Keep Wi-Fi on missing or fails to start | Requires the local trial binaries, matching AX201, idle service, working router ping and local authorization | See [trial steps](TESTING.md#ax201-concurrent-receive). The helper exits after 60 seconds if no lease starts. A failed trial never requests exclusive mode. |
| Internet unavailable during a session | AX201 maps to an exclusive channel 6 profile | Use a local console. Quit promptly. Check [recovery](TESTING.md#recovery) |
| No receiver in the share sheet | One real iPhone discovered NekoDrop. Repeatability is unknown | Check awdl0 address and the printed listener port. Check for lease loss, BLE errors and local firewall policy. No firewall changes are made automatically |
| AirDrop code or Contacts Only | Self-signed, anonymous transport. No Apple identity or code pairing flow | Use Everyone temporarily for an expected transfer. If prompted for a code, stop and record the versions |
| Slow or interrupted transfer | An iPhone may spend only a small fraction of its time on channel 6. The lease expires after ten minutes | Begin with a small test. Finish well before lease expiry. No resumable transfer yet |
| Stalled discovery or expired selection | mDNS cache and active peer lists are bounded. Changing certificates or link addresses can invalidate a selection | Use a new session after recovery and confirm the peer again |
| Unexpected file | A remote name is untrusted. An accepted archive can differ from the preview. Files are streamed to the private inbox, with rollback on normal errors | Never open an unsolicited file. Inspect the stored names and hashes. A hard kill or power failure can leave partial data |
| Cancellation timing | Sender pre-upload cancellation was verified. Incoming cancellation works at the decision and active upload stages. There is a gap after acceptance before upload begins | Use quit to end the session if necessary. Real phone cancellation and very large files remain untested |
| Packaging | Local unsigned x86-64 Ubuntu build, linked against this host's libc. Installation changes rules for Owly interfaces | Verify checksums and package contents. Only install with informed approval. Remove with apt after testing if unwanted |
| TLS migration | Graviola 0.3.4 needs a supported CPU. The live iPhone tests predate this change | [Check the CPU requirements](README.md#build-from-source) and repeat the iPhone test before a binary release. [Licensing notes](LICENSING.md) |

The GTK app completed [one concurrent receive](TESTING.md#ax201-concurrent-receive) on the AX201. Live iPhone sending, recovery from interrupted GUI shutdown, desktop notification delivery and tray behavior across GNOME and KDE still need hands-on verification. The tray needs a StatusNotifier host. Closing normally ends the session unless background mode is enabled. The app does not start on login. Settings and history reset on quit. Folder send, URL sharing and Apple account pairing are unavailable. Discovery names are self-reported. Use expected files between nearby devices in a trusted location.
