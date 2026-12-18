// SPDX-License-Identifier: GPL-2.0-only
use crate::{
    diagnostics::Connection,
    engine::{Engine, Folders, Transport, hash},
    radio::{Lease, Policy, Service, TTL},
};
use anyhow::{Context, Result, bail, ensure};
use serde_json::{Value, json};
use std::{
    collections::BTreeMap,
    io::{self, BufRead, IsTerminal},
    path::{Path, PathBuf},
    time::Duration,
};
use tokio::{
    signal::unix::{SignalKind, signal},
    sync::mpsc,
    time::{interval, sleep},
};

const HELP: &str = "Type yes r1 or no r1 for an incoming offer. Use look, send 1, cancel s1, cancel r1, or quit. Use the numbers shown.";
const NO_FILES: &str = "To send, start a session with file paths after --allow-wifi-pause.";

fn input() -> mpsc::Receiver<String> {
    let (tx, rx) = mpsc::channel(8);
    // Do not leave a Tokio blocking stdin read holding the process open on SIGTERM.
    std::thread::spawn(move || {
        for line in io::stdin().lock().lines().map_while(Result::ok) {
            if tx.blocking_send(line).is_err() {
                break;
            }
        }
    });
    rx
}

struct Peer {
    id: String,
    token: String,
}

#[derive(Default)]
struct Console {
    desktop: bool,
    peers: BTreeMap<u64, Peer>,
    next_peer: u64,
    next_send: u64,
    outgoing: Option<String>,
}

// JSON already escapes ASCII controls. Escape C1 and bidi controls too.
fn printable(value: &Value) -> String {
    use std::fmt::Write;
    let mut text = String::new();
    for c in value.to_string().chars() {
        if c.is_control() || matches!(c,'\u{2028}'..='\u{202e}' | '\u{2066}'..='\u{2069}') {
            let _ = write!(text, "\\u{:04x}", c as u32);
        } else {
            text.push(c);
        }
    }
    text
}

fn compact(value: &Value) -> String {
    // JSON quoting prevents terminal control sequences in peer-controlled strings.
    let s = printable(value);
    let mut v: String = s.chars().take(500).collect();
    if v.len() < s.len() {
        v.push('…')
    }
    v
}

impl Console {
    // The UI selects a discovery token, never an IP address, display name or
    // command line. Revalidate both the selection and the files on every send.
    async fn request(&mut self, msg: &Value, engine: &Engine) -> Result<bool> {
        let id = msg["id"].as_str().unwrap_or("");
        match msg["do"].as_str() {
            Some("quit") => return Ok(false),
            Some("look") => {
                let on = msg["on"].as_bool().context("Missing discovery setting")?;
                engine.looking.lock().await.look(on).await;
                if !on {
                    self.peers.clear();
                }
            }
            Some("answer") => {
                let accept = msg["accept"].as_bool().context("Missing decision")?;
                ensure!(
                    engine.incoming.answer(id, accept),
                    "This offer has expired."
                );
            }
            Some("cancel") => {
                if self.outgoing.as_deref() == Some(id) {
                    engine.sending.cancel(id);
                } else {
                    ensure!(engine.incoming.cancel(id), "Transfer is no longer active.");
                }
            }
            Some("send") => {
                ensure!(self.outgoing.is_none(), "A send is already in progress.");
                let token = msg["target"].as_str().context("Choose a device.")?;
                ensure!(
                    self.peers.values().any(|p| p.token == token),
                    "Device left. Select it again when it reappears."
                );
                let paths: Vec<String> = serde_json::from_value(msg["files"].clone())?;
                ensure!(!paths.is_empty(), "Choose files first.");
                let files = validated_files(&paths)?;
                self.next_send += 1;
                let id = format!("s{}", self.next_send);
                engine.send(&id, token, files).await;
                self.outgoing = Some(id);
            }
            _ => bail!("Unknown desktop request"),
        }
        Ok(true)
    }

    async fn command(&mut self, line: &str, engine: &Engine, files: &[String]) -> bool {
        if self.desktop {
            let Ok(msg) = serde_json::from_str::<Value>(line) else {
                return false;
            };
            return self.request(&msg, engine).await.unwrap_or_else(|err| {
                println!("{}", json!({"event":"rejected", "action":msg["do"], "id":msg["id"],"message":err.to_string()}));
                true
            });
        }
        let words: Vec<_> = line.split_whitespace().collect();
        match words.as_slice() {
            ["quit"] => return false,
            [action @ ("yes" | "no"), id] => {
                if !engine.incoming.answer(id, *action == "yes") {
                    eprintln!("That offer is no longer waiting.")
                }
            }
            ["look"] => engine.looking.lock().await.look(true).await,
            ["cancel", id] => {
                if self.outgoing.as_deref() == Some(*id) {
                    engine.sending.cancel(id)
                } else if !engine.incoming.cancel(id) {
                    eprintln!("No such active transfer.")
                }
            }
            ["send", _] if files.is_empty() => eprintln!("{NO_FILES}"),
            ["send", _] if self.outgoing.is_some() => {
                eprintln!("Wait for the current transfer or cancel it.")
            }
            ["send", number] => {
                if let Some(peer) = number.parse().ok().and_then(|n| self.peers.get(&n)) {
                    self.next_send += 1;
                    let id = format!("s{}", self.next_send);
                    engine.send(&id, &peer.token, files.to_owned()).await;
                    self.outgoing = Some(id);
                } else {
                    eprintln!("Choose a currently listed device.")
                }
            }
            [] => {}
            _ => eprintln!("{HELP}"),
        }
        true
    }

    fn event(&mut self, e: &Value, engine: &Engine) -> Result<()> {
        let id = e["id"].as_str().unwrap_or("");
        match e["event"].as_str() {
            Some("asked") => {
                if e["links"].as_u64().unwrap_or_default() != 0 {
                    engine.incoming.answer(id, false);
                    if self.desktop {
                        println!(
                            "{}",
                            json!({"event":"rejected","message":"Declined a link. NekoDrop only receives files."})
                        );
                    }
                    eprintln!("Declined a URL offer. This build receives files only.");
                    return Ok(());
                }
                if self.desktop {
                    println!(
                        "{}",
                        json!({"event":"asked","id":id,"sender":e["sender"],
                        "files":e["files"],"total":e["total"]})
                    );
                    return Ok(());
                }
                eprintln!(
                    "{} offers {}. Type yes {id} to accept or no {id} to decline.",
                    compact(&e["sender"]),
                    compact(&e["files"])
                );
            }
            Some("peer") => {
                self.peers.retain(|_, p| p.id != id);
                self.next_peer += 1;
                let n = self.next_peer;
                self.peers.insert(
                    n,
                    Peer {
                        id: id.into(),
                        token: e["targetId"]
                            .as_str()
                            .context("Missing receiver token")?
                            .into(),
                    },
                );
                if !self.desktop {
                    eprintln!(
                        "Device {n} • {} • {}. Type send {n} to send the selected files.",
                        compact(&e["name"]),
                        compact(&e["model"])
                    );
                }
            }
            Some("peer_gone") => self.peers.retain(|_, p| p.id != id),
            Some("looking") if e["on"] != true || e["beacon"] != true => {
                eprintln!(
                    "Discovery warning {}. Keep the iPhone's AirDrop sheet open.",
                    compact(&e["why"])
                );
            }
            Some("send")
                if matches!(
                    e["state"].as_str(),
                    Some("sent" | "failed" | "cancelled" | "declined" | "refused")
                ) =>
            {
                if self.outgoing.as_deref() == Some(id) {
                    self.outgoing = None;
                }
            }
            Some("stored") => {
                eprintln!(
                    "Saved under {:?}. Check the hash before opening.",
                    engine.inbox
                );
                for name in e["names"]
                    .as_array()
                    .into_iter()
                    .flatten()
                    .filter_map(Value::as_str)
                {
                    ensure!(
                        Path::new(name).file_name() == Some(name.as_ref()),
                        "Unsafe local filename"
                    );
                    let path = engine.inbox.join(name);
                    tokio::task::spawn_blocking(move || match hash(&path) {
                        Ok(s) => println!("{}", json!({"event":"hash","path":path,"sha256":s})),
                        Err(err) => eprintln!("Hash failed for {path:?}: {err}"),
                    });
                }
            }
            _ => {}
        }
        // Never dump the icon, links, or unrestricted file lists to stdout.
        if e["event"] != "asked" {
            println!("{}", printable(e));
        }
        Ok(())
    }
}

async fn interact(
    lease: &Lease,
    folders: &Folders,
    files: &[String],
    desktop: bool,
    discover: bool,
    stop: impl Future<Output = ()>,
) -> Result<()> {
    let link = lease.link()?;
    let mut engine = Engine::start(folders, Transport::Radio(&link)).await?;
    let mut lines = input();
    let mut console = Console {
        desktop,
        ..Console::default()
    };
    let result = async {
        if !desktop {
            eprintln!(
                "Receiving as NekoDrop for up to 10 minutes in {:?}. Peer names are unverified.",
                folders.inbox
            );
            eprintln!("{HELP}");
            if files.is_empty() {
                eprintln!("{NO_FILES}");
            }
        }
        if discover || !files.is_empty() {
            engine.looking.lock().await.look(true).await;
        }
        let mut tick = interval(Duration::from_secs(1));
        tick.set_missed_tick_behavior(tokio::time::MissedTickBehavior::Skip);
        tokio::pin!(stop);
        loop {
            tokio::select! {
                ()=&mut stop=>break,
                line=lines.recv()=>{
                    let Some(line)=line else {break};
                    if !console.command(&line,&engine,files).await {break}
                }
                event=engine.events.recv()=>{
                    let e=event.context("Engine stopped")?;
                    console.event(&e,&engine)?;
                }
                _=tick.tick()=>{
                    ensure!(engine.healthy(),"Event consumer fell behind");
                    link.validate()?;
                    let peers=lease.peers().await?;
                    engine.looking.lock().await.radio_peers(peers);
                }
            }
        }
        Ok(())
    }
    .await;
    if let Some(id) = console.outgoing {
        engine.sending.cancel(&id);
    }
    engine.stop().await;
    result
}

fn validated_files(paths: &[String]) -> Result<Vec<String>> {
    let mut files = Vec::new();
    for raw in paths {
        let path = PathBuf::from(raw);
        ensure!(
            path.symlink_metadata()
                .with_context(|| format!("Cannot read {path:?}"))?
                .is_file(),
            "Expected a regular file: {path:?}"
        );
        let full = path.canonicalize()?;
        files.push(full.to_str().context("File path must be UTF-8")?.to_owned());
    }
    if !files.is_empty() {
        nekodrop_airdrop::sender::outgoing(&files).map_err(|(_, msg)| anyhow::anyhow!("{msg}"))?;
    }
    Ok(files)
}

fn handshake(policy: Policy) -> Result<bool> {
    ensure!(
        !io::stdin().is_terminal() && !io::stdout().is_terminal(),
        "Use the NekoDrop desktop app."
    );
    let mut line = String::new();
    io::stdin().read_line(&mut line)?;
    let start: Value = serde_json::from_str(&line).context("Desktop confirmation required")?;
    ensure!(
        start["do"] == "start"
            && match policy {
                Policy::AllowPause =>
                    start["pauseWifi"] == true && start.get("concurrentOnly").is_none(),
                Policy::Ax201Trial =>
                    start["pauseWifi"] == false && start["concurrentOnly"] == true,
            },
        "Desktop confirmation required"
    );
    start["discover"]
        .as_bool()
        .context("Missing discovery setting")
}

pub async fn run(paths: &[String], desktop: bool, policy: Policy) -> Result<()> {
    ensure!(
        !nix::unistd::Uid::effective().is_root(),
        "Run as your desktop user, never as root"
    );
    ensure!(
        desktop || io::stdin().is_terminal(),
        "Use a local interactive terminal for this session"
    );
    ensure!(
        std::env::var_os("SSH_CONNECTION").is_none(),
        "Use a local console. AirDrop can disconnect SSH."
    );
    let discover = desktop && handshake(policy)?;
    let files = validated_files(paths)?;
    if !files.is_empty() {
        eprintln!("Queued {files:?}. No file is sent until you choose a device.");
    }
    let service = Service::probe().await?;
    let station = service.station(policy)?;
    let before = Connection::snapshot(station).await?;
    let folders = Folders::user()?;
    let mut int = signal(SignalKind::interrupt())?;
    let mut term = signal(SignalKind::terminate())?;
    let mut hup = signal(SignalKind::hangup())?;
    eprintln!(
        "Requesting a {TTL}s radio lease on {station} ({}, channel {}). Policy {policy:?}.",
        service.report["mode"], service.report["channel"]
    );
    let acquisition = service.acquire(policy).await;
    let (session, release) = match acquisition {
        Ok(lease) => {
            let stop = async {
                tokio::select! {
                    _=int.recv()=>(),
                    _=term.recv()=>(),
                    _=hup.recv()=>(),
                    _=sleep(Duration::from_secs((TTL-10) as u64))=>{eprintln!("Session timeout.");}
                }
            };
            if desktop {
                println!("{}", json!({"event":"lease","seconds":TTL-10}));
            }
            let result = interact(&lease, &folders, &files, desktop, discover, stop).await;
            if desktop {
                println!("{}", json!({"event":"restoring"}));
            }
            eprintln!("Returning the radio to NetworkManager…");
            (result, lease.release().await)
        }
        Err(e) => (Err(e), Ok(())),
    };
    let restored = before.verify().await;
    if let Err(e) = release {
        eprintln!("Owly release error: {e:#}");
        restored?;
        bail!("Owly did not confirm release");
    }
    restored?;
    session
}

#[test]
fn untrusted_text_stays_on_one_line() {
    let name = json!("photo\n\u{1b}[2J\u{202e}file\u{009b}");
    let shown = compact(&name);
    assert!(!shown.chars().any(char::is_control));
    assert!(!shown.contains('\u{202e}'));
    assert_eq!(serde_json::from_str::<Value>(&shown).unwrap(), name);
}

// Only the GTK integration test launches this fixture. It uses the desktop
// protocol with two independent local TLS engines and no access to Owly.
#[tokio::test]
#[ignore = "run via scripts/test-desktop.sh"]
async fn desktop_loopback() -> Result<()> {
    let Ok(value) = std::env::var("NEKODROP_TEST_LOOPBACK_PORT") else {
        return Ok(());
    };
    let port = value.parse::<u16>()?;
    let enabled = handshake(Policy::AllowPause)?;
    let root = tempfile::tempdir()?;
    let dirs = Folders {
        inbox: root.path().join("inbox"),
        keys: root.path().join("keys"),
    };
    crate::engine::private_dir(&dirs.inbox)?;
    crate::engine::private_dir(&dirs.keys)?;
    let mut engine = Engine::start(
        &dirs,
        Transport::Loopback {
            peer_port: (port != 0).then_some(port),
        },
    )
    .await?;
    let mut lines = input();
    let mut ui = Console {
        desktop: true,
        ..Console::default()
    };
    engine.looking.lock().await.look(enabled).await;
    loop {
        tokio::select! {
            cmd = lines.recv() => {
                let Some(cmd) = cmd else {break};
                if !ui.command(&cmd, &engine, &[]).await {break}
            }
            event = engine.events.recv() => ui.event(&event.context("engine stopped")?, &engine)?,
        }
    }
    engine.stop().await;
    Ok(())
}
