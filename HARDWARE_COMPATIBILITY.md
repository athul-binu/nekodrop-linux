# Hardware observations

Pre-installation read-only snapshot of the actual laptop on 2026-12-17, local time. The raw reports omit the SSID, MACs, paired device list and saved network identifiers. See [NekoDrop doctor](evidence/hardware.json) and [Owly probe](evidence/owly-probe.json).

| Item | Observed |
| --- | --- |
| DMI / CPU | ASUS TUF Gaming F15 FX506LH_FX566LH, Intel Core i5-10300H |
| OS | Ubuntu 24.04.4 LTS x86_64, kernel 7.0.0-44-generic |
| Wi-Fi | Intel AX201 160 MHz 2×2, PCI 0000:00:14.3, 8086:06f0, subsystem 8086:0074 |
| Driver / firmware | iwlwifi, 77.b405f9d4.0 QuZ-a0-hr-b0-77.u as reported by ethtool |
| Wi-Fi link | phy0, wlo1 managed and connected, channel 157 at 5785 MHz, 80 MHz wide. P2P-device present |
| Bluetooth | Intel AX201 USB 8087:0026, hci0, BlueZ 5.72, powered, central and peripheral roles. One of eleven LE advertising instances active during inspection, 1M and 2M secondary PHY reported |
| Radio blocks | No soft or hard blocks on WLAN or Bluetooth |
| Host support | /dev/net/tun present, NetworkManager 1.46 and Bluetooth services active, systemd 255.4 |
| Regulatory data | Global domain 00, self-managed phy reported US, channels 6, 44 and 149 shown without no-IR at the time. No region change requested. These readings can change on disassociation |
| Helper | Built locally, service absent. Its unprivileged fallback probe selected exclusive mode on channel 6. The sole missing item it reported was its service |

## What the kernel actually reports

Managed, IBSS, AP, AP/VLAN, monitor, P2P-client, P2P-GO and P2P-device are listed. Monitor also appears under software interfaces. The advertised combinations are

- Up to one managed, one P2P client or GO and one P2P device, total three over at most two channels.
- Up to one managed, one AP or P2P client or GO and one P2P device, total three on one channel.

The Owly probe reports monitor and GO beside the station, IBSS on its own, no IBSS beside the station and no active monitor. Linux software monitor support does not establish transmit reliability, reception of AWDL traffic, firmware acknowledgements or independent channel time. These are separate constraints.

## Compatibility assessment

**Evidence for trying the built-in card first.** Owly has an [AX201 field report](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/hardware/reports/owly-test-iwlwifi-1792590102.json) with both directions in exclusive mode. That NUC used 8086:02f0 and kernel 6.18.55 and lacked a baseline route. It does not establish recovery or throughput here. Owly's [driver policy](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/crates/owly-radio/drivers.toml) distinguishes a particular AX211 8086:51f0 concurrent case. This laptop is 8086:06f0.

**Working hypothesis.** Start with an exclusive channel 6 lease on the existing driver. Current AP channel 157 is outside the usual AWDL social set. The firmware may filter traffic while associated. The packaged driver profile does not opt into concurrent operation. No driver or firmware modification has been shown necessary. The word “tested” in the probe is an upstream profile classification.

**Concurrent field results, 18 December 2026.** The [three instrumented AX201 sessions](TESTING.md#ax201-concurrent-receive) each received an iPhone file through GTK. The earlier client had 49/49 local gateway replies and the Graviola client had 94/94 and 49/49. Gateway p95 increased by about 51, 55 and 48 ms respectively. Scope is limited to this PCI device, subsystem, firmware, kernel and channel pair. The system package still selects exclusive mode by default.

**Earlier field result.** The built-in AX201 worked for iPhone discovery and one incoming JPEG over AirDrop. The [field report](TESTING.md#first-iphone-receive) records the checks following the live session. [Linux-to-iPhone sending](TESTING.md#linux-to-iphone-send) passed in the later Graviola test. Independent BLE wake and repeated recovery remain open. The original JSON probes above predate installation.

## Reproduce without requesting a radio session

```sh
lspci -nnk
lsusb
iw list
iw dev
iw reg get
rfkill list
uname -a
cat /etc/os-release
env -u LD_LIBRARY_PATH bluetoothctl show
nmcli device status
ethtool -i wlo1
ls -l /dev/net/tun
./dist/nekodrop-linux doctor
```

Review raw output for identifying details before sharing. The first sandbox view masked device nodes, blocked netlink, USB and D-Bus, and had an incompatible library path. Host-side read-only checks corrected those false negatives. The client returns unknown values for unavailable probes.
