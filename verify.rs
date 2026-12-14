use anyhow::{Result, ensure};
use base64::{Engine, engine::general_purpose::STANDARD};
use serde::Deserialize;
use wormation_plugin_host::tenant::{Catalog, Manifest};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Bundle {
    manifest: Manifest,
    component: String,
}

#[tokio::main]
async fn main() -> Result<()> {
    let path = std::env::args_os().nth(1).expect("bundle path");
    ensure!(
        std::fs::metadata(&path)?.len() <= 33 * 1024 * 1024,
        "bundle exceeds 33 MiB"
    );
    let bundle: Bundle = serde_json::from_slice(&std::fs::read(path)?)?;
    let prepared = Catalog::default()
        .prepare(bundle.manifest, STANDARD.decode(bundle.component)?.into())
        .await?;
    println!("{}", hex::encode(prepared.digest));
    Ok(())
}
