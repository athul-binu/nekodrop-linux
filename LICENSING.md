# Licensing and attribution

NekoDrop for Linux is an independent port distributed under the [GNU General Public License, version 2 only](LICENSE) (`GPL-2.0-only`). The upstream license and file headers remain in force. This repository is prepared for source distribution. It contains no installer, radio firmware, identity files or prebuilt releases.

## What came from upstream

| Component | Origin and terms | Changes in this port |
| --- | --- | --- |
| AirDrop engine and transfer library | [NekoDrop, revision 19b3ea9](https://github.com/zheznanohana/nekodrop/tree/19b3ea963768f4f4d0f11d39a0e69640b9566ef2/rust/crates) · GPL-2.0-only | Imported on 17 December 2026. The [change inventory](ARCHITECTURE.md#upstream-boundary) covers the manifests, BlueZ, discovery, storage, listener and 18 December TLS changes. Modified files carry dates. |
| App icon and cat mark | [NekoDrop assets at the same revision](https://github.com/zheznanohana/nekodrop/tree/19b3ea963768f4f4d0f11d39a0e69640b9566ef2/app/assets) | Reused in the GTK desktop client. See the [original credits](vendor/CREDITS.md), which also describe components of the Windows distribution absent here. |
| Laptop illustration | [Lucas Marques, Hairline](https://github.com/lucasmarkes/hairline/blob/main/packages/hairline/src/figures/laptop.ts) · [MIT notice](desktop/assets/HAIRLINE-LICENSE) | Adapted to Cairo in the Linux desktop app. |
| Radio service and test peer | [T4T5, Owly at b611c30](https://github.com/t4t5/owly/tree/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2) · [MIT notice](interop/OWLY-LICENSE) | Fetched separately. The [AX201 patch](interop/ax201.patch) targets this exact revision. The [interoperability peer](interop/peer.rs) builds as an MIT example inside Owly. Keep the MIT notice with the helper. |

The Linux client talks to the radio service over D-Bus. The independent test peer talks to the engine over IPv6 loopback. Neither executable links into the Linux client. Their own dependency trees are outside the client inventory. MultiDrop, OWL and OpenDrop code is outside this source tree.

## TLS change on 18 December 2026

The former build used [ring 0.17.14](https://docs.rs/crate/ring/0.17.14/source/LICENSE) for rustls and certificate creation. It requires Apache-2.0 **and** ISC terms. [Apache's compatibility guidance](https://www.apache.org/licenses/GPL-compatibility.html) describes the GPLv2 conflict. An alternative license on rustls alone would leave that dependency in place.

Both TLS endpoints now use `rustls-graviola`. The local P-256 key and certificate signer uses `graviola` directly through rcgen's signing interface. Both provider crates are pinned to 0.3.4 under the [ISC option](https://github.com/ctz/graviola/blob/38a5e5ace4fd808ee49825b3bc2129d85a3542eb/LICENSE). Keep the [ISC text and assembly attribution](licenses/GRAVIOLA-ISC). Review individual source headers before upgrades. For example, the [Keccak implementation in 0.4.6](https://github.com/ctz/graviola/blob/8e9010ad7c46e36ef7c3226edefd2db7920ca94b/graviola/src/low/x86_64/sha3_keccak_f1600.rs#L5-L7) carries an Apache-only header. That release is excluded.

Cargo.lock still records an optional `ring` dependency of rustls-webpki. The locked Linux build does not compile it. The separate Owly test executable can use its own provider.

## Reproduce the dependency review

Run `python3 scripts/check-licenses.py` on native Linux. It builds the locked release workspace, checks Cargo compiler artifacts including macros and build tools, compares them with [DEPENDENCIES.md](DEPENDENCIES.md) and writes `dist/THIRD-PARTY-NOTICES.txt` for the Rust dependencies. The check rejects ring, unreviewed package license expressions and unexpected provider versions. It also checks explicit SPDX headers in common source files under each crate's `src/`.

When updating dependencies, inspect the lockfile diff, upstream license files and individual source exceptions. After review, use `python3 scripts/check-licenses.py --write` and inspect the inventory diff. Automated checks cannot identify every embedded work or evaluate all license conditions. The inventory excludes the OS, Python/GTK runtime, Rust toolchain and separately built Owly programs.

## Before distributing binaries

Keep [LICENSE](LICENSE), the credits, dated changes and applicable third-party notices with the release. Provide complete corresponding source for the exact build, including dependency sources, build scripts and patches as required by [GPLv2 section 3](LICENSE). Review any separately bundled programs and their notices. A lockfile or a generated list of crate names alone is insufficient. Never publish the older local binaries built with ring.
