# Maintaining NekoDrop Linux

The project is a standalone local Git repository. Keep generated binaries in dist/ and Cargo output in target/ or a scratch target directory. Never commit local keys, phone identifiers, SSIDs, raw network traces or sample user files.

- Preserve GPL-2.0-only notices. Keep the Owly MIT notice with any helper build. See LICENSING.md before changing dependencies or considering publication. No remote push without explicit permission.
- Keep upstream edits small. Compare the two vendored crates with NekoDrop 19b3ea9 under rust/crates. Document changes and dates in the files and ARCHITECTURE.md. Keep Cargo.lock and the Owly commit pin in scripts/owly.py in sync with the research log.
- Run cargo test --locked --workspace, then the isolated tests in TESTING.md when local sockets are available. Check formatting of src, tests and new adapter files. Do not bulk reformat upstream. Keep code in src free of unsafe Rust. Run Clippy on the Linux package.
- Diagnostics and loopback tests must never acquire the system radio. Keep isolated test peers on ::1 and D-Bus fixtures on a private socket. Never turn fake peers into user-facing discovery results.
- Require the user's explicit authorization before package installation, network interruptions, physical radio tests, configuration changes, kernel or firmware work. Never run the file receiver or UI as root. Do not modify system packages or network profiles as part of a build.
- Keep sender selection explicit and incoming prompts fail-closed. Treat file names, metadata, sizes, URLs and peer identities as untrusted. Test symlinks, collisions, traversal and cancellation after storage changes.
- Update the evidence, limitations and roadmap after each hardware test. Separate source inspection, external reports, local socket results, test doubles and real Apple device observations.
