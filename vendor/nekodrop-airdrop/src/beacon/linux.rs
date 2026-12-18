// SPDX-License-Identifier: GPL-2.0-only
// Linux port, 2026-12-17. Implement sender wake using BlueZ.
//! Linux sender wake. The beacon thread owns one short-lived system bus connection.
//! Do not power on, pair, change discoverability, or read other devices.
use super::{Arc, Duration, Publisher, APPLE_COMPANY_ID};
use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, Ordering};
use tokio::{runtime, time::timeout};
use zbus::{
    zvariant::{ObjectPath, Value},
    Connection,
};

const SERVICE: &str = "org.bluez";
const MANAGER: &str = "org.bluez.LEAdvertisingManager1";
const OBJECT: ObjectPath<'static> = ObjectPath::from_static_str_unchecked("/org/nekodrop/Wake");

struct Advertisement {
    active: Arc<AtomicBool>,
    tag: [u8; 3],
}

#[zbus::interface(name = "org.bluez.LEAdvertisement1")]
impl Advertisement {
    fn release(&self) {
        self.active.store(false, Ordering::Release);
    }
    #[zbus(property, name = "Type")]
    fn kind(&self) -> &str {
        "peripheral"
    }
    #[zbus(property)]
    fn manufacturer_data(&self) -> HashMap<u16, Value<'_>> {
        HashMap::from([(APPLE_COMPANY_ID, Value::from(anonymous(self.tag)))])
    }
    #[zbus(property)]
    fn min_interval(&self) -> u32 {
        100
    }
    #[zbus(property)]
    fn max_interval(&self) -> u32 {
        100
    }
}

// Anonymous v3 AirDrop TLV per Owly SPEC BLE-1..5. No contact identifiers.
fn anonymous(tag: [u8; 3]) -> Vec<u8> {
    let mut data = vec![0; 20];
    data[..3].copy_from_slice(&[5, 18, 0x40]);
    data[3..6].copy_from_slice(&tag);
    data[10] = 3;
    data
}

struct Registration {
    conn: Connection,
    adapter: String,
    active: Arc<AtomicBool>,
    runtime: runtime::Runtime,
}

impl Publisher for Registration {
    fn started(&self) -> bool {
        self.active.load(Ordering::Acquire)
    }
    fn stop(&self) {
        if self.active.swap(false, Ordering::AcqRel) {
            self.runtime.block_on(async {
                let _ = timeout(
                    Duration::from_secs(2),
                    self.conn.call_method(
                        Some(SERVICE),
                        self.adapter.as_str(),
                        Some(MANAGER),
                        "UnregisterAdvertisement",
                        &(OBJECT,),
                    ),
                )
                .await;
            });
        }
    }
}

pub(super) fn start(_: &Option<String>) -> Result<Box<dyn Publisher>, String> {
    let runtime = runtime::Builder::new_multi_thread()
        .worker_threads(1)
        .enable_all()
        .build()
        .map_err(|e| e.to_string())?;
    let active = Arc::new(AtomicBool::new(true));
    let ad = Advertisement {
        active: active.clone(),
        tag: rand::random(),
    };
    let (conn, adapter) = runtime
        .block_on(async { timeout(Duration::from_secs(5), register(ad)).await })
        .map_err(|_| "BlueZ registration timed out".to_owned())?
        .map_err(|e| e.to_string())?;
    Ok(Box::new(Registration {
        conn,
        adapter,
        active,
        runtime,
    }))
}

async fn register(ad: Advertisement) -> zbus::Result<(Connection, String)> {
    let conn = zbus::connection::Builder::system()?
        .serve_at(OBJECT, ad)?
        .build()
        .await?;
    let objects = zbus::fdo::ObjectManagerProxy::builder(&conn)
        .destination(SERVICE)?
        .path("/")?
        .build()
        .await?
        .get_managed_objects()
        .await?;
    let adapter = objects
        .into_iter()
        .filter(|(_, interfaces)| {
            interfaces.keys().any(|k| k.as_str() == MANAGER)
                && interfaces.iter().any(|(name, props)| {
                    name.as_str() == "org.bluez.Adapter1"
                        && props
                            .get("Powered")
                            .and_then(|v| v.downcast_ref::<bool>().ok())
                            == Some(true)
                })
        })
        .map(|(path, _)| path.to_string())
        .min()
        .ok_or_else(|| zbus::Error::Failure("No powered BlueZ LE advertiser".into()))?;
    let opts = HashMap::<&str, Value>::new();
    conn.call_method(
        Some(SERVICE),
        adapter.as_str(),
        Some(MANAGER),
        "RegisterAdvertisement",
        &(OBJECT, opts),
    )
    .await?;
    Ok((conn, adapter))
}

#[test]
fn v3_has_no_identifiers() {
    let data = anonymous([7, 8, 9]);
    assert_eq!(data.len(), 20);
    assert_eq!(&data[..11], &[5, 18, 64, 7, 8, 9, 0, 0, 0, 0, 3]);
    assert_eq!(&data[11..], &[0; 9]);
}
