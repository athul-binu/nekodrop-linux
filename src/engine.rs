// SPDX-License-Identifier: GPL-2.0-only
//! Application-facing adapter for upstream NekoDrop. Both the radio session
//! and the loopback check use exactly the same sender/receiver implementation.
use crate::radio::Link;
use anyhow::{Context, Result, bail, ensure};
use nekodrop_airdrop::{
    engine::{Events, Incoming, SettingsData},
    identity,
    looking::{Looking, Sending},
    receiver::{self, Receiving},
};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    fs::{DirBuilder, File},
    io::{BufReader, Read},
    net::Ipv6Addr,
    os::unix::fs::{DirBuilderExt, MetadataExt},
    path::{Path, PathBuf},
    sync::{Arc, Mutex, atomic::Ordering},
};
use tokio::sync::{Mutex as AsyncMutex, mpsc};

pub fn private_dir(path: &Path) -> Result<()> {
    DirBuilder::new().recursive(true).mode(0o700).create(path)?;
    let meta = path.symlink_metadata()?;
    ensure!(
        meta.is_dir()
            && meta.uid() == nix::unistd::Uid::effective().as_raw()
            && meta.mode() & 0o077 == 0,
        "Expected a private directory owned by this user (0700) at {}",
        path.display()
    );
    Ok(())
}

pub struct Folders {
    pub inbox: PathBuf,
    pub keys: PathBuf,
}

impl Folders {
    pub fn user() -> Result<Self> {
        let home = PathBuf::from(std::env::var_os("HOME").context("HOME not set")?);
        ensure!(home.is_absolute(), "Expected an absolute home directory");
        let keys = home.join(".local/state/nekodrop-linux/keys");
        let inbox = home.join("Downloads/NekoDrop");
        private_dir(&inbox)?;
        private_dir(&keys)?;
        for file in ["key.self-signed.pem", "certificate.self-signed.pem"] {
            match keys.join(file).symlink_metadata() {
                Ok(m) => ensure!(
                    m.is_file()
                        && m.nlink() == 1
                        && m.uid() == nix::unistd::Uid::effective().as_raw(),
                    "Invalid identity file"
                ),
                Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
                Err(e) => return Err(e.into()),
            }
        }
        Ok(Self { inbox, keys })
    }
}

pub fn hash(path: &Path) -> Result<String> {
    ensure!(
        path.symlink_metadata()?.is_file(),
        "Expected a regular file"
    );
    let mut src = BufReader::new(File::open(path)?);
    let mut sha = Sha256::new();
    let mut buf = [0; 65536];
    loop {
        let n = src.read(&mut buf)?;
        if n == 0 {
            break;
        }
        sha.update(&buf[..n]);
    }
    Ok(format!("{:x}", sha.finalize()))
}

pub struct Engine {
    pub events: mpsc::Receiver<Value>,
    pub incoming: Arc<Incoming>,
    pub looking: Arc<AsyncMutex<Looking>>,
    pub sending: Sending,
    receiver: Receiving,
    pub index: u32,
    pub inbox: PathBuf,
}

pub enum Transport<'a> {
    Radio(&'a Link),
    Loopback { peer_port: Option<u16> },
}

impl Engine {
    pub async fn start(folders: &Folders, transport: Transport<'_>) -> Result<Self> {
        let (index, address, port, burst, peers) = match transport {
            Transport::Radio(link) => {
                link.validate()?;
                (
                    link.index,
                    link.address,
                    receiver::DEFAULT_PORT,
                    link.burst,
                    None,
                )
            }
            Transport::Loopback { peer_port } => {
                let mut targets = HashMap::new();
                if let Some(port) = peer_port {
                    targets.insert("loopback".to_owned(), (Ipv6Addr::LOCALHOST, port));
                }
                (0, Ipv6Addr::LOCALHOST, 0, None, Some(targets))
            }
        };
        let (tx, events) = Events::channel();
        let settings = Arc::new(Mutex::new(SettingsData {
            name: "NekoDrop".into(),
            model: receiver::DEFAULT_MODEL.into(),
            dest: folders.inbox.clone(),
            ask: true,
            port,
            flags: 0x089,
            max_receive_percent: 20,
            interface_index: index,
            preserve_timestamps: false,
            original_media: false,
        }));
        let server = identity::server_config(&folders.keys)
            .map_err(|e| anyhow::anyhow!("TLS identity: {e}"))?;
        let client = identity::client_config();
        let incoming = Incoming::new(tx.clone(), settings.clone());
        let mut receiver = Receiving::new(
            tx.clone(),
            settings.clone(),
            incoming.clone(),
            server,
            index == 0,
        );
        receiver.burst = burst;
        let looking = Arc::new(AsyncMutex::new(Looking::new(
            tx.clone(),
            client.clone(),
            incoming.clone(),
            peers,
        )));
        let sending = Sending::new(tx, settings, looking.clone(), client);
        let mut engine = Self {
            incoming,
            events,
            looking,
            sending,
            receiver,
            index,
            inbox: folders.inbox.clone(),
        };
        if !engine.receiver.start(index, address) {
            let failure = engine.events.try_recv().ok();
            bail!("Could not start AirDrop listener: {failure:?}")
        }
        engine.looking.lock().await.link(Some(index)).await;
        Ok(engine)
    }

    pub fn healthy(&self) -> bool {
        !self.incoming.events.closed.load(Ordering::Acquire)
    }

    pub async fn send(&self, id: &str, peer: &str, files: Vec<String>) {
        self.sending
            .start(id.into(), peer.into(), files, Some(self.index), None, None)
            .await;
    }

    pub async fn stop(&mut self) {
        self.looking.lock().await.look(false).await;
        self.receiver.stop(None).await;
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn private_inbox_rejects_symlinks() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let path = dir.path().join("alias");
        std::os::unix::fs::symlink(dir.path(), &path)?;
        assert!(private_dir(&path).is_err());
        Ok(())
    }
    #[test]
    fn known_sha256() -> Result<()> {
        let dir = tempfile::tempdir()?;
        let p = dir.path().join("f");
        std::fs::write(&p, b"abc")?;
        assert_eq!(
            hash(&p)?,
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
        Ok(())
    }
}
