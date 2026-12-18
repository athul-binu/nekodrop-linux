// SPDX-License-Identifier: GPL-2.0-only
use std::process::Command;
fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_nekodrop-linux"))
}

#[test]
fn no_implicit_wifi_pause() {
    for args in [
        vec!["session"],
        vec!["session", "--force"],
        vec!["desktop"],
        vec!["send", "photo.jpg"],
    ] {
        let result = cli().args(args).output().unwrap();
        assert!(!result.status.success());
        assert!(String::from_utf8_lossy(&result.stderr).contains("--allow-wifi-pause"));
    }
}

#[test]
fn desktop_requires_confirmation_before_probing_radio() {
    let result = cli()
        .args(["desktop", "--allow-wifi-pause"])
        .env_remove("SSH_CONNECTION")
        .output()
        .unwrap();
    assert!(!result.status.success());
    let err = String::from_utf8_lossy(&result.stderr);
    assert!(err.contains("confirmation") || err.contains("root"));
}

#[test]
fn check_never_advertises() {
    let result = cli()
        .arg("check")
        .env("NEKODROP_BLE_STANDBY", "1")
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert!(String::from_utf8_lossy(&result.stderr).contains("NEKODROP_BLE_STANDBY"));
}

#[test]
fn refuses_unattended_session() {
    let result = cli()
        .args(["session", "--allow-wifi-pause"])
        .output()
        .unwrap();
    assert!(!result.status.success());
    let error = String::from_utf8_lossy(&result.stderr);
    assert!(error.contains("interactive") || error.contains("root"));
}

#[test]
#[ignore = "needs IPv6 loopback sockets"]
fn tls_exchange() {
    let result = cli().arg("check").output().unwrap();
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    let report: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(report["event"], "loopback_passed");
    assert_eq!(report["apple_device_tested"], false);
    assert_eq!(
        report["sha256_binary"],
        "c3749a1521f76242e8fe308720b21749569eb8cb248402ba6861041cd099986a"
    );
}

#[test]
fn trial_rejects_wifi_pause_consent() {
    use std::io::Write;
    use std::process::Stdio;
    let mut child = cli()
        .args(["desktop", "--ax201-trial"])
        .env_remove("SSH_CONNECTION")
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(br#"{"do":"start","pauseWifi":true,"discover":false}"#)
        .unwrap();
    let result = child.wait_with_output().unwrap();
    let err = String::from_utf8_lossy(&result.stderr);
    assert!(
        !result.status.success() && (err.contains("confirmation") || err.contains("root")),
        "{err}"
    );
}
