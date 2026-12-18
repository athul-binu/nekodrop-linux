// SPDX-License-Identifier: GPL-2.0-only
//! Read-only. No SSIDs, station addresses, peripheral identifiers or profile UUIDs in output.
use crate::radio::Service;
use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value, json};
use std::{fs, path::Path, time::Duration};
use tokio::{
    process::Command,
    time::{sleep, timeout},
};

async fn run(args: &[&str]) -> Option<String> {
    let out = timeout(
        Duration::from_secs(5),
        Command::new(args[0])
            .args(&args[1..])
            .env("LC_ALL", "C")
            .env_remove("LD_LIBRARY_PATH")
            .kill_on_drop(true)
            .output(),
    )
    .await
    .ok()?
    .ok()?;
    out.status
        .success()
        .then(|| String::from_utf8_lossy(&out.stdout).trim().to_owned())
}

fn read(p: impl AsRef<Path>) -> Option<String> {
    Some(fs::read_to_string(p).ok()?.trim().to_owned())
}

fn names(dir: &str) -> Vec<String> {
    let mut names: Vec<_> = fs::read_dir(dir)
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|d| d.file_name().into_string().ok())
        .collect();
    names.sort();
    names
}

fn parse_modes(text: &str) -> Value {
    let modes: Vec<_> = text
        .lines()
        .skip_while(|l| l.trim() != "Supported interface modes:")
        .skip(1)
        .map(str::trim)
        .take_while(|s| s.starts_with("* "))
        .map(|s| &s[2..])
        .collect();
    let combos: Vec<_> = text
        .lines()
        .map(str::trim)
        .filter(|s| s.contains("#{") || s.contains("#channels"))
        .collect();
    let channels: Vec<_> = text
        .lines()
        .map(str::trim)
        .filter(|s| {
            ["MHz [6]", "MHz [44]", "MHz [149]"]
                .iter()
                .any(|ch| s.contains(ch))
        })
        .collect();
    json!({"monitor":(!modes.is_empty()).then(||modes.contains(&"monitor")),"modes":modes,"combinations":combos,"channels":channels})
}

async fn wifi(name: &str) -> Value {
    let dir = Path::new("/sys/class/net").join(name);
    let phy = read(dir.join("phy80211/name")).unwrap_or_default();
    let info = run(&["iw", "phy", &phy, "info"]).await;
    let id =
        |s: &str| read(dir.join("device").join(s)).map(|v| v.trim_start_matches("0x").to_owned());
    let driver = fs::read_link(dir.join("device/driver"))
        .ok()
        .and_then(|p| p.file_name().map(|v| v.to_string_lossy().into_owned()));
    let subsystem = id("subsystem_device");
    let profile = match (
        driver.as_deref(),
        id("vendor").as_deref(),
        id("device").as_deref(),
        subsystem.as_deref(),
    ) {
        (Some("iwlwifi"), Some("8086"), Some("06f0"), Some("0074")) => Some(
            "Intel AX201. Owly 0.5 default is exclusive on channel 6. Active Wi-Fi pauses. Live support unverified.",
        ),
        _ => None,
    };
    let pci = run(&[
        "lspci",
        "-nnk",
        "-s",
        &fs::canonicalize(dir.join("device"))
            .ok()
            .and_then(|p| p.file_name().map(|s| s.to_string_lossy().into_owned()))
            .unwrap_or_default(),
    ])
    .await;
    let fw = run(&["ethtool", "-i", name]).await;
    let state = run(&["iw", "dev", name, "info"]).await;
    json!({"interface":name,"driver":driver,"vendor":id("vendor"),"device":id("device"),
        "subsystem":subsystem,"pci":pci,"profile_note":profile,
        "channel":state.as_deref().and_then(|s|s.lines().map(str::trim).find(|l|l.starts_with("channel "))),
        "phy":phy,"capabilities":info.as_deref().map(parse_modes),
        "firmware":fw.as_deref().and_then(|s|s.lines().find_map(|l|l.strip_prefix("firmware-version: "))),
        "network_manager":run(&["nmcli","-g","GENERAL.STATE","device","show",name]).await})
}

pub async fn report() -> Value {
    let mut adapters = Vec::new();
    for name in names("/sys/class/net") {
        if Path::new("/sys/class/net")
            .join(&name)
            .join("phy80211")
            .exists()
        {
            adapters.push(wifi(&name).await);
        }
    }
    let mut bluetooth = Vec::new();
    for hci in names("/sys/class/bluetooth")
        .into_iter()
        .filter(|n| n.starts_with("hci") && !n.contains(':'))
    {
        let usb = Path::new("/sys/class/bluetooth")
            .join(&hci)
            .join("device/..");
        let vendor = read(usb.join("idVendor"));
        let product = read(usb.join("idProduct"));
        let description = if let (Some(v), Some(p)) = (&vendor, &product) {
            run(&["lsusb", "-d", &format!("{v}:{p}")]).await
        } else {
            None
        };
        let obj = format!("/org/bluez/{hci}");
        let prop = async |iface: &str, field: &str| {
            run(&[
                "busctl",
                "--system",
                "get-property",
                "org.bluez",
                &obj,
                iface,
                field,
            ])
            .await
            .and_then(|s| s.split_once(' ').map(|(_, v)| v.to_owned()))
        };
        let manager = "org.bluez.LEAdvertisingManager1";
        let power = prop("org.bluez.Adapter1", "Powered").await;
        let slots = prop(manager, "SupportedInstances").await;
        let active = prop(manager, "ActiveInstances").await;
        bluetooth.push(
            json!({"controller":hci,"vendor":vendor,"product":product,"usb":description,
            "powered":power,"advertising_instances":slots,"active_instances":active}),
        );
    }
    let mut blocks = Vec::new();
    for rf in names("/sys/class/rfkill") {
        let d = Path::new("/sys/class/rfkill").join(rf);
        blocks.push(json!({"type":read(d.join("type")),"soft":read(d.join("soft")),"hard":read(d.join("hard"))}));
    }
    let os = read("/etc/os-release").unwrap_or_default();
    // Avoid D-Bus activation (and any startup journal recovery) in read-only diagnostics.
    let installed =
        Path::new("/usr/share/dbus-1/system-services/io.github.t4t5.Owly.service").is_file();
    let running = run(&["systemctl", "is-active", "owlyd.service"])
        .await
        .is_some();
    let service = if running {
        Service::probe().await.ok().map(|s| s.report)
    } else {
        None
    };
    json!({"event":"diagnostics","model":read("/sys/class/dmi/id/product_name"),
        "os":os.lines().find_map(|l|l.strip_prefix("PRETTY_NAME=")).map(|s|s.trim_matches('"')),
        "kernel":read("/proc/sys/kernel/osrelease"), "wifi":adapters, "bluetooth":bluetooth, "rfkill":blocks,
        "tun":Path::new("/dev/net/tun").exists(), "owly_service_file":installed,"owly_running":running,"owly_probe":service,
        "airdrop_verified":false})
}

pub struct Connection {
    station: String,
    uuid: Option<String>,
}

impl Connection {
    pub async fn snapshot(station: &str) -> Result<Self> {
        let value = run(&["nmcli", "-g", "GENERAL.CON-UUID", "device", "show", station])
            .await
            .context("Cannot read NetworkManager connection ID. Refusing to start")?;
        let uuid = if value.is_empty() || value == "--" {
            None
        } else {
            ensure!(
                value.len() == 36 && value.chars().all(|c| c.is_ascii_hexdigit() || c == '-'),
                "Unrecognized NetworkManager connection ID"
            );
            Some(value)
        };
        Ok(Self {
            station: station.into(),
            uuid,
        })
    }

    pub async fn verify(&self) -> Result<()> {
        let Some(id) = &self.uuid else { return Ok(()) };
        for _ in 0..15 {
            if let Ok(after) = Self::snapshot(&self.station).await
                && after.uuid.as_ref() == Some(id)
                && run(&[
                    "nmcli",
                    "-g",
                    "GENERAL.STATE",
                    "device",
                    "show",
                    &self.station,
                ])
                .await
                .is_some_and(|s| s.starts_with("100 "))
            {
                eprintln!("The original NetworkManager profile is connected again.");
                return Ok(());
            }
            sleep(Duration::from_secs(1)).await;
        }
        bail!(
            "Could not verify the original Wi-Fi profile on {}. Check NetworkManager and reconnect to it manually.",
            self.station
        )
    }
}

#[test]
fn missing_is_unknown() {
    assert!(parse_modes("")["monitor"].is_null());
    let parsed = parse_modes(
        "Supported interface modes:\n  * managed\n  * monitor\nBand 1:\n * 2437.0 MHz [6] (no IR)",
    );
    assert_eq!(parsed["monitor"], true);
    assert_eq!(parsed["channels"][0], "* 2437.0 MHz [6] (no IR)");
}
