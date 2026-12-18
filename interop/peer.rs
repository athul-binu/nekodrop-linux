// SPDX-License-Identifier: MIT
//! Separate conformance peer, compiled only as an example inside Owly.
//! Accepts a single transfer on IPv6 loopback to a caller-provided test folder.
use owly_airdrop::{
    driver::{
        receiver::{Options, Receiver, ReceiverEvent},
        sender::{Payload, Sender},
        tls::Identity,
    },
    proto::{mdns, receiver, sender},
};
use std::{
    env,
    net::{Ipv6Addr, SocketAddrV6},
    path::PathBuf,
};

#[tokio::main]
async fn main() -> std::io::Result<()> {
    rustls::crypto::ring::default_provider()
        .install_default()
        .unwrap();
    let mut args = env::args().skip(1);
    let path = PathBuf::from(args.next().unwrap());
    let endpoint = |port| SocketAddrV6::new(Ipv6Addr::LOCALHOST, port, 0, 0);
    if let Some(port) = args.next() {
        let target = endpoint(port.parse().unwrap());
        let client = Sender::new(sender::Config::new("Owly interop", "001122334455"))?;
        assert!(client.discover(target).await?.is_some());
        let flags = if args.next().is_some() {
            mdns::SUPPORTS_DVZIP
        } else {
            mdns::RECEIVER_FLAGS
        };
        let status = client
            .send(target, &Payload::Files(vec![path]), flags, None)
            .await?;
        assert_eq!(status, sender::Outcome::Delivered);
    } else {
        let opts = Options::new(receiver::Config::new("Owly interop"), path);
        let (server, mut rx) = Receiver::bind(endpoint(0), &Identity::generate()?, opts).await?;
        println!("{}", server.local_addr()?.port());
        tokio::spawn(server.run());
        while let Some(e) = rx.recv().await {
            match e {
                ReceiverEvent::Request(ask) => ask.accept(),
                ReceiverEvent::Received { .. } => return Ok(()),
                ReceiverEvent::Failed { reason, .. } => panic!("{reason}"),
                _ => {}
            }
        }
        panic!("Receiver closed");
    }
    Ok(())
}
