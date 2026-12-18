// SPDX-License-Identifier: GPL-2.0-only
// Linux port, 2026-12-18. Adapt Graviola's P-256 signer to rcgen's public API.
use super::{IdentityError, CERTIFICATE, KEY};
use graviola::hashing::Sha256;
use graviola::signing::ecdsa::{SigningKey, P256};
use std::io::Write;
use std::path::Path;
use tempfile::NamedTempFile;

struct LocalKey {
    signer: SigningKey<P256>,
    point: [u8; 65],
}

impl rcgen::PublicKeyData for LocalKey {
    fn der_bytes(&self) -> &[u8] {
        &self.point
    }

    fn algorithm(&self) -> &'static rcgen::SignatureAlgorithm {
        &rcgen::PKCS_ECDSA_P256_SHA256
    }
}

impl rcgen::SigningKey for LocalKey {
    fn sign(&self, msg: &[u8]) -> Result<Vec<u8>, rcgen::Error> {
        // rcgen signs an encoded TBSCertificate and expects an ASN.1 signature.
        self.signer
            .sign_asn1::<Sha256>(&[msg], &mut [0; 72])
            .map(<[u8]>::to_vec)
            .map_err(|_| rcgen::Error::RemoteKeyError)
    }
}

fn error(e: impl std::fmt::Display) -> IdentityError {
    IdentityError(e.to_string())
}

fn stage(dir: &Path, contents: &[u8]) -> std::io::Result<NamedTempFile> {
    let mut tmp = NamedTempFile::new_in(dir)?;
    tmp.write_all(contents)?;
    tmp.as_file().sync_all()?;
    Ok(tmp)
}

pub(super) fn create(dir: &Path) -> Result<(), IdentityError> {
    let signer = SigningKey::<P256> {
        private_key: graviola::key_agreement::p256::StaticPrivateKey::new_random()
            .map_err(error)?,
    };
    let key = LocalKey {
        point: signer.private_key.public_key_uncompressed(),
        signer,
    };
    let mut params = rcgen::CertificateParams::new(Vec::<String>::new()).map_err(error)?;
    params
        .distinguished_name
        .push(rcgen::DnType::CommonName, "AirDrop receiver");
    params.serial_number = Some(rcgen::SerialNumber::from_slice(
        uuid::Uuid::new_v4().as_bytes(),
    ));
    let cert = params.self_signed(&key).map_err(error)?;
    let mut buffer = [0; 256];
    let der = key.signer.to_pkcs8_der(&mut buffer).map_err(error)?;
    let pem = pem::encode(&pem::Pem::new("PRIVATE KEY", der));

    // Keep both staged files private. Competing first launches cannot replace
    // another process's identity. A partial pair is refused on the next load.
    std::fs::create_dir_all(dir).map_err(error)?;
    let private = stage(dir, pem.as_bytes()).map_err(error)?;
    let public = stage(dir, cert.pem().as_bytes()).map_err(error)?;
    private.persist_noclobber(dir.join(KEY)).map_err(error)?;
    public
        .persist_noclobber(dir.join(CERTIFICATE))
        .map_err(error)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::identity::{self_signed, server_config};

    #[test]
    fn never_replace_a_partial_or_broken_identity() {
        for name in [KEY, CERTIFICATE] {
            let dir = tempfile::tempdir().unwrap();
            let path = dir.path().join(name);
            std::fs::write(&path, b"broken").unwrap();
            assert!(self_signed(dir.path()).is_err());
            assert_eq!(std::fs::read(path).unwrap(), b"broken");
            assert_eq!(dir.path().read_dir().unwrap().count(), 1);
        }
    }

    #[test]
    fn identity_is_private_and_reused() {
        use std::os::unix::fs::PermissionsExt;
        let dir = tempfile::tempdir().unwrap();
        let (first, _) = self_signed(dir.path()).unwrap();
        let path = dir.path().join(KEY);
        assert_eq!(path.metadata().unwrap().permissions().mode() & 0o077, 0);
        let bytes = std::fs::read(&path).unwrap();
        assert!(server_config(dir.path()).is_ok());
        assert_eq!(first, self_signed(dir.path()).unwrap().0);
        assert_eq!(bytes, std::fs::read(path).unwrap());
    }
}
