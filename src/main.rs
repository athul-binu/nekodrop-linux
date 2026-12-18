// SPDX-License-Identifier: GPL-2.0-only
#![forbid(unsafe_code)]
mod check;
mod diagnostics;
mod engine;
mod radio;
mod session;

use anyhow::{Result, bail, ensure};
use radio::Policy;
use std::process::ExitCode;

const USAGE: &str = "NekoDrop Linux • experimental
  nekodrop-linux doctor                          read-only hardware and service report
  nekodrop-linux check                           real IPv6 localhost transfer, no radio
  nekodrop-linux session --allow-wifi-pause [FILE ...]
      Start a 10-minute AirDrop window. May disconnect Wi-Fi.
      Use only in a local terminal with the Owly service installed.
      Incoming files require approval. Outgoing files require a device selection.";

#[tokio::main(worker_threads = 3)]
async fn main() -> ExitCode {
    let args: Vec<_> = std::env::args().skip(1).collect();
    match dispatch(&args).await {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("{:#}", e);
            ExitCode::FAILURE
        }
    }
}

async fn dispatch(args: &[String]) -> Result<()> {
    let args: Vec<_> = args.iter().map(String::as_str).collect();
    match args.as_slice() {
        [] | ["--help"] | ["-h"] => println!("{USAGE}"),
        ["doctor"] => println!(
            "{}",
            serde_json::to_string_pretty(&diagnostics::report().await)?
        ),
        ["check"] => {
            environment()?;
            println!("{}", check::run().await?);
        }
        ["session", "--allow-wifi-pause", paths @ ..] => {
            environment()?;
            session::run(
                &paths.iter().map(|s| s.to_string()).collect::<Vec<_>>(),
                false,
                Policy::AllowPause,
            )
            .await?;
        }
        ["desktop", flag @ ("--allow-wifi-pause" | "--ax201-trial")] => {
            let policy = if *flag == "--ax201-trial" {
                Policy::Ax201Trial
            } else {
                Policy::AllowPause
            };
            environment()?;
            if let Err(e) = session::run(&[], true, policy).await {
                println!(
                    "{}",
                    serde_json::json!({"event":"error","message":format!("{e:#}")})
                );
                return Err(e);
            }
        }
        ["session", ..] => bail!("Radio unchanged. Explicit --allow-wifi-pause required.\n{USAGE}"),
        _ => bail!("{USAGE}"),
    }
    Ok(())
}

fn environment() -> Result<()> {
    nekodrop_airdrop::identity::check_cpu().map_err(|e| anyhow::anyhow!("{e}"))?;
    for key in [
        "NEKODROP_IDENTITY",
        "NEKODROP_BLE_STANDBY",
        "NEKODROP_SERVICE_ID",
    ] {
        ensure!(
            std::env::var_os(key).is_none(),
            "Unset {key} before running this anonymous client"
        );
    }
    Ok(())
}
