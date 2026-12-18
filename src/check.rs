// SPDX-License-Identifier: GPL-2.0-only
//! End-to-end transfer on IPv6 localhost, with independent TLS identities.
//! No advertiser, Apple device, Wi-Fi, D-Bus daemon or elevated rights involved.
use crate::engine::{Engine, Folders, Transport, hash, private_dir};
use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value, json};
use std::{fs, path::Path, time::Duration};
use tokio::time::timeout;

fn folders(root: &Path) -> Result<Folders> {
    let f = Folders {
        inbox: root.join("inbox"),
        keys: root.join("keys"),
    };
    private_dir(&f.inbox)?;
    private_dir(&f.keys)?;
    Ok(f)
}

async fn event(engine: &mut Engine, wanted: &str) -> Result<Value> {
    loop {
        let e = engine.events.recv().await.context("Engine closed")?;
        if e["event"] == wanted {
            return Ok(e);
        }
        if e["event"] == "lost" || e["state"] == "failed" {
            bail!("Transfer error: {e}")
        }
    }
}

async fn terminal(sender: &mut Engine) -> Result<Value> {
    loop {
        let e = event(sender, "send").await?;
        match e["state"].as_str() {
            Some("asking" | "sending" | "finishing") => continue,
            _ => return Ok(e),
        }
    }
}

async fn exchange() -> Result<Value> {
    let root = tempfile::tempdir()?;
    let rx = folders(&root.path().join("receiver"))?;
    let tx = folders(&root.path().join("sender"))?;
    let name = "loopback.bin";
    let path = root.path().join(name);
    let second = root.path().join("hello.txt");
    let payload: Vec<u8> = (0..262_177u32)
        .map(|i| ((i * 31) ^ (i >> 8)) as u8)
        .collect();
    fs::write(&path, &payload)?;
    fs::write(&second, b"NekoDrop Linux\n")?;
    fs::write(rx.inbox.join(name), b"preserve me")?;
    let files = vec![
        path.to_string_lossy().into_owned(),
        second.to_string_lossy().into_owned(),
    ];
    let mut receiver = Engine::start(&rx, Transport::Loopback { peer_port: None }).await?;
    let port = event(&mut receiver, "receiving").await?["port"]
        .as_u64()
        .context("Missing port")? as u16;
    let mut sender = Engine::start(
        &tx,
        Transport::Loopback {
            peer_port: Some(port),
        },
    )
    .await?;
    sender.looking.lock().await.look(true).await;
    let peer = event(&mut sender, "peer").await?;
    let key = peer["targetId"]
        .as_str()
        .context("No peer selection token")?;
    sender.send("s1", key, files.clone()).await;
    let ask = event(&mut receiver, "asked").await?;
    ensure!(
        receiver
            .incoming
            .answer(ask["id"].as_str().unwrap_or(""), false),
        "No pending offer"
    );
    let status = terminal(&mut sender).await?;
    ensure!(
        status["state"] == "declined",
        "Expected rejection, got {status}"
    );
    ensure!(
        fs::read_dir(&rx.inbox)?.count() == 1,
        "Files appeared after rejection"
    );

    // Abort a live /Ask while the receiver is still deciding.
    sender.send("cancel-me", key, files.clone()).await;
    let _ = event(&mut receiver, "asked").await?;
    sender.sending.cancel("cancel-me");
    ensure!(
        terminal(&mut sender).await?["state"] == "cancelled",
        "Sender did not cancel"
    );
    ensure!(
        fs::read_dir(&rx.inbox)?.count() == 1,
        "Files appeared after cancellation"
    );
    sender.send("s2", key, files).await;
    let ask = event(&mut receiver, "asked").await?;
    ensure!(
        ask["waits"] == true && ask["files"].as_array().is_some_and(|f| f.len() == 2),
        "Unexpected offer"
    );
    ensure!(
        receiver
            .incoming
            .answer(ask["id"].as_str().unwrap_or(""), true),
        "Offer expired"
    );
    let (stored, status) = tokio::try_join!(event(&mut receiver, "stored"), terminal(&mut sender))?;
    ensure!(status["state"] == "sent", "Incomplete transfer: {status}");
    let sha = hash(&path)?;
    ensure!(
        fs::read(rx.inbox.join(name))? == b"preserve me",
        "Overwritten file"
    );
    ensure!(
        hash(&rx.inbox.join("loopback-1.bin"))? == sha
            && hash(&rx.inbox.join("hello.txt"))? == hash(&second)?,
        "Received data did not match"
    );
    sender.stop().await;
    receiver.stop().await;
    Ok(
        json!({"event":"loopback_passed","transport":"IPv6 ::1 / TLS","sha256_binary":sha,
        "files":stored["names"],"rejection":true,"cancelled_before_upload":true,"collision_preserved":true,"apple_device_tested":false}),
    )
}

pub async fn run() -> Result<Value> {
    timeout(Duration::from_secs(30), exchange())
        .await
        .context("Timed out during loopback exchange")?
}
