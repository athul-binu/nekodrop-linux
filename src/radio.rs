// SPDX-License-Identifier: GPL-2.0-only
//! Small client of the Owly Radio1 interface. The lease belongs to this
//! dedicated D-Bus connection. Never acquire a detached or indefinite lease.
use anyhow::{Context, Result, bail, ensure};
use nekodrop_airdrop::{mdns::Burst, netif};
use serde_json::Value;
use std::{collections::HashMap, net::Ipv6Addr, time::Duration};
use tokio::time::timeout;
use zbus::{Connection, zvariant::OwnedValue};

type Fields = HashMap<String, OwnedValue>;
pub const TTL: u32 = 600;
const SHORT: Duration = Duration::from_secs(5);

#[zbus::proxy(
    interface = "io.github.t4t5.Owly.Radio1",
    default_service = "io.github.t4t5.Owly",
    default_path = "/io/github/t4t5/Owly"
)]
trait Radio {
    fn probe(&self) -> zbus::Result<String>;
    fn acquire(&self, duration: u32) -> zbus::Result<(u64, Fields)>;
    fn acquire_concurrent(&self, duration: u32) -> zbus::Result<(u64, Fields)>;
    fn release(&self, lease: u64) -> zbus::Result<()>;
    #[zbus(property)]
    fn lease(&self) -> zbus::Result<u64>;
    #[zbus(property)]
    fn peers(&self) -> zbus::Result<Vec<Fields>>;
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Policy {
    AllowPause,
    Ax201Trial,
}

impl Policy {
    fn validate(self, r: &Value) -> Result<&str> {
        ensure!(
            r["missing"].as_array().is_some_and(Vec::is_empty),
            "Owly prerequisites missing: {}",
            r["missing"]
        );
        ensure!(r["hardware"] == true, "No Owly radio available");
        match self {
            Self::AllowPause => ensure!(
                r["status"] == "tested",
                "Owly has no tested profile for this driver"
            ),
            Self::Ax201Trial => ensure!(
                r["station"] == "wlo1"
                    && r["driver"] == "iwlwifi"
                    && r["device"] == "8086:06f0"
                    && r["status"] == "untested"
                    && r["mode"] == "concurrent"
                    && r["channel"] == 6
                    && r["card"]["go_beside_station"] == true
                    && r["card"]["monitor_beside_station"] == true,
                "The AX201 test helper is unavailable or Wi-Fi is disconnected. No Wi-Fi pause was requested."
            ),
        }
        r["station"].as_str().context("No Wi-Fi station selected")
    }
}

pub struct Service {
    proxy: RadioProxy<'static>,
    pub report: Value,
}

impl Service {
    pub async fn probe() -> Result<Self> {
        timeout(SHORT, async {
            let conn = Connection::system().await?;
            let proxy = RadioProxy::builder(&conn)
                .cache_properties(zbus::proxy::CacheProperties::No)
                .build()
                .await?;
            let report = serde_json::from_str(&proxy.probe().await?)?;
            Ok::<_, anyhow::Error>(Self { proxy, report })
        })
        .await
        .context("Owly probe timed out")?
        .context("Owly Radio1 unavailable. See README.md for local package setup")
    }

    pub fn station(&self, policy: Policy) -> Result<&str> {
        policy.validate(&self.report)
    }

    pub async fn acquire(self, policy: Policy) -> Result<Lease> {
        self.station(policy)?;
        let (id, fields) = timeout(Duration::from_secs(65), async {
            match policy {
                Policy::AllowPause => self.proxy.acquire(TTL).await,
                Policy::Ax201Trial => self.proxy.acquire_concurrent(TTL).await,
            }
        })
        .await
        .context("Owly did not finish acquiring the radio")??;
        if policy == Policy::Ax201Trial
            && fields
                .get("mode")
                .and_then(|v| v.downcast_ref::<String>().ok())
                .as_deref()
                != Some("concurrent")
        {
            let _ = timeout(SHORT, self.proxy.release(id)).await;
            bail!("The radio did not confirm concurrent mode.");
        }
        let lease = Lease {
            id,
            fields,
            proxy: self.proxy,
        };
        Ok(lease)
    }
}

pub struct Lease {
    id: u64,
    fields: Fields,
    proxy: RadioProxy<'static>,
}

pub struct Link {
    pub index: u32,
    pub address: Ipv6Addr,
    pub burst: Option<Burst>,
}

impl Link {
    pub fn validate(&self) -> Result<()> {
        ensure!(
            self.index > 0 && netif::interface_index("awdl0") == Some(self.index),
            "Owly's awdl0 interface is missing or changed"
        );
        ensure!(
            self.address.is_unicast_link_local()
                && netif::link_local_address(self.index) == Some(self.address),
            "awdl0 has no matching IPv6 link-local address"
        );
        Ok(())
    }
}

impl Lease {
    pub fn link(&self) -> Result<Link> {
        let link = self.parse_link()?;
        link.validate()?;
        Ok(link)
    }

    fn parse_link(&self) -> Result<Link> {
        let string = |k: &str| {
            self.fields
                .get(k)
                .and_then(|v| v.downcast_ref::<String>().ok())
        };
        ensure!(
            string("interface").as_deref() == Some("awdl0"),
            "Unexpected Owly interface"
        );
        let index = self
            .fields
            .get("index")
            .and_then(|v| v.downcast_ref::<u32>().ok())
            .context("Missing link index")?;
        let address = string("address").context("Missing link address")?.parse()?;
        let burst = self
            .fields
            .get("announce")
            .map(|v| -> Result<_> {
                let (copies, interval, pause) = <(u32, u32, u32)>::try_from(v.try_clone()?)?;
                ensure!(
                    (1..=64).contains(&copies) && interval >= 10_000 && pause >= 500_000,
                    "Unexpected Owly timing"
                );
                Ok(Burst {
                    copies,
                    interval: Duration::from_micros(interval.into()),
                    pause: Duration::from_micros(pause.into()),
                })
            })
            .transpose()?;
        Ok(Link {
            index,
            address,
            burst,
        })
    }

    pub async fn peers(&self) -> Result<Vec<Ipv6Addr>> {
        if timeout(SHORT, self.proxy.lease()).await?? != self.id {
            bail!("The radio lease ended");
        }
        let peers = timeout(SHORT, self.proxy.peers()).await??;
        Ok(peers
            .iter()
            .filter_map(|p| mac_address(&p.get("mac")?.downcast_ref::<String>().ok()?))
            .take(16)
            .collect())
    }

    pub async fn release(self) -> Result<()> {
        timeout(Duration::from_secs(60), self.proxy.release(self.id))
            .await
            .context("Timed out waiting for Owly teardown")??;
        Ok(())
    }
}

fn mac_address(mac: &str) -> Option<Ipv6Addr> {
    let mut octets = [0; 6];
    let mut fields = mac.split(':');
    for b in &mut octets {
        let field = fields.next()?;
        if field.len() != 2 {
            return None;
        }
        *b = u8::from_str_radix(field, 16).ok()?;
    }
    let [a, b, c, d, e, f] = octets;
    if fields.next().is_some() || a & 1 != 0 || octets == [0; 6] {
        return None;
    }
    Some(Ipv6Addr::from([
        0xfe,
        0x80,
        0,
        0,
        0,
        0,
        0,
        0,
        a ^ 2,
        b,
        c,
        0xff,
        0xfe,
        d,
        e,
        f,
    ]))
}

#[test]
fn valid_unicast_only() {
    assert_eq!(
        mac_address("02:11:22:33:44:55").unwrap().to_string(),
        "fe80::11:22ff:fe33:4455"
    );
    for bad in [
        "01:00:00:00:00:00",
        "00:00:00:00:00:00",
        "00:11",
        "garbage",
        "02:11:22:33:44:55:66",
    ] {
        assert!(mac_address(bad).is_none());
    }
}

#[test]
fn trial_requires_exact_profile() {
    let good = serde_json::json!({"hardware":true,"driver":"iwlwifi","device":"8086:06f0","station":"wlo1","status":"untested",
    "mode":"concurrent","channel":6,"missing":[],"card":{"go_beside_station":true,"monitor_beside_station":true}});
    assert!(Policy::AllowPause.validate(&good).is_err());
    assert_eq!(Policy::Ax201Trial.validate(&good).unwrap(), "wlo1");
    for (key, value) in good.as_object().unwrap() {
        let mut changed = good.clone();
        changed[key] = match key.as_str() {
            "mode" => "exclusive".into(),
            "status" => "tested".into(),
            "device" => "8086:51f0".into(),
            "channel" => 149.into(),
            _ => Value::Null,
        };
        assert!(
            Policy::Ax201Trial.validate(&changed).is_err(),
            "{key}={value}"
        );
    }
}

/// Contract test against upstream's radio test double, isolated from the system bus.
#[tokio::test]
#[ignore = "requires OWLYD_TEST_BIN and private D-Bus sockets"]
async fn private_bus_contract() -> Result<()> {
    use tokio::{process::Command, time::sleep};
    let daemon = std::env::var("OWLYD_TEST_BIN")?;
    let dir = tempfile::tempdir()?;
    let root = dir.path();
    let address = format!("unix:path={}", root.join("bus").display());
    let mut bus = Command::new("dbus-daemon")
        .args([
            "--session",
            "--nofork",
            "--nopidfile",
            &format!("--address={address}"),
        ])
        .kill_on_drop(true)
        .spawn()?;
    timeout(SHORT, async {
        while !root.join("bus").exists() {
            sleep(Duration::from_millis(20)).await
        }
    })
    .await?;
    let mut helper = Command::new(daemon)
        .args(["--bus", &address, "--fake"])
        .arg(root)
        .kill_on_drop(true)
        .spawn()?;
    let conn = zbus::connection::Builder::address(address.as_str())?
        .build()
        .await?;
    let proxy = RadioProxy::builder(&conn)
        .cache_properties(zbus::proxy::CacheProperties::No)
        .build()
        .await?;
    let raw = timeout(SHORT, async {
        loop {
            if let Ok(raw) = proxy.probe().await {
                break raw;
            }
            sleep(Duration::from_millis(30)).await;
        }
    })
    .await?;
    let report: Value = serde_json::from_str(&raw)?;
    ensure!(report["driver"] == "fake", "Unexpected test backend");
    std::fs::create_dir_all(root.join("owly-fake"))?;
    std::fs::write(root.join("owly-fake/peers"), "02:11:22:33:44:55\n")?;
    let (id, fields) = proxy.acquire(8).await?;
    let lease = Lease { id, fields, proxy };
    let link = lease.parse_link()?;
    assert_eq!(link.index, 99);
    assert_eq!(link.burst.unwrap().copies, 3);
    let peers = timeout(SHORT, async {
        loop {
            let p = lease.peers().await?;
            if !p.is_empty() {
                break Ok::<_, anyhow::Error>(p);
            }
            sleep(Duration::from_millis(25)).await;
        }
    })
    .await??;
    assert_eq!(peers[0].to_string(), "fe80::11:22ff:fe33:4455");
    lease.release().await?;
    assert_eq!(
        std::fs::read_to_string(root.join("owly-fake/calls"))?,
        "up\ndown\n"
    );
    // Losing the owner connection without sending Release must also trigger teardown.
    let other = zbus::connection::Builder::address(address.as_str())?
        .build()
        .await?;
    let orphan = RadioProxy::new(&other).await?;
    orphan.acquire(30).await?;
    drop(orphan);
    drop(other);
    timeout(SHORT, async {
        while std::fs::read_to_string(root.join("owly-fake/calls")).unwrap_or_default()
            != "up\ndown\nup\ndown\n"
        {
            sleep(Duration::from_millis(20)).await;
        }
    })
    .await?;
    if std::env::var_os("NEKODROP_TEST_AX201").is_some() {
        let trial = RadioProxy::new(&conn).await?;
        assert!(trial.acquire_concurrent(0).await.is_err());
        assert!(trial.acquire_concurrent(601).await.is_err());
        let (id, fields) = trial.acquire_concurrent(10).await?;
        assert_eq!(fields["mode"].downcast_ref::<String>()?, "concurrent");
        trial.release(id).await?;
    }
    helper.kill().await?;
    bus.kill().await?;
    Ok(())
}
