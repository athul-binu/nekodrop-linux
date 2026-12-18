// SPDX-License-Identifier: GPL-2.0-only
use nekodrop_airdrop::{
    cpio::{FILE_MODE, Writer},
    dvzip::Encoder,
    extract::Extractor,
};
use std::fs;

fn archive(name: &str) -> Vec<u8> {
    let mut raw = Vec::new();
    let mut writer = Writer::new();
    writer.member(&mut raw, name, FILE_MODE, 3, 0).unwrap();
    raw.extend(b"new");
    writer.finish(&mut raw).unwrap();
    let mut out = Vec::new();
    let mut encoder = Encoder::new();
    encoder.push(&raw, &mut out);
    encoder.finish(&mut out);
    out
}

#[test]
fn traversal_and_existing_symlink_do_not_escape() {
    let d = tempfile::tempdir().unwrap();
    let inbox = d.path().join("inbox");
    fs::create_dir(&inbox).unwrap();
    let protected = d.path().join("photo");
    fs::write(&protected, b"old").unwrap();
    std::os::unix::fs::symlink(&protected, inbox.join("photo")).unwrap();
    let mut rx = Extractor::new(&inbox, 8192, false);
    rx.feed(&archive("../photo")).unwrap();
    let stored = rx.finish().unwrap();
    assert_eq!(stored[0].name, "photo-1");
    assert_eq!(fs::read(&protected).unwrap(), b"old");
    assert_eq!(fs::read(inbox.join("photo-1")).unwrap(), b"new");
}

#[test]
fn cancelled_extraction_and_limits_leave_no_files() {
    let d = tempfile::tempdir().unwrap();
    let blob = archive("photo");
    let mut rx = Extractor::new(d.path(), 8192, false);
    rx.feed(&blob).unwrap();
    drop(rx);
    assert_eq!(fs::read_dir(d.path()).unwrap().count(), 0);
    let mut rx = Extractor::new(d.path(), 2, false);
    assert!(rx.feed(&blob).is_err());
    drop(rx);
    assert_eq!(fs::read_dir(d.path()).unwrap().count(), 0);
}
