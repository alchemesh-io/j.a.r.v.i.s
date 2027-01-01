"""Audit the locked dependencies with pip-audit, on Linux and native Windows.

The requirements go through a temporary file because Windows has no /dev/stdin. On Windows, the
system's trusted roots are added to the public ones for pip-audit, so that an antivirus or proxy that inspects TLS
does not fail the certificate check.
"""

from __future__ import annotations

import os
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

import certifi


def _windows_ca_bundle(target: Path) -> None:
    server_auth = ssl.Purpose.SERVER_AUTH.oid
    pems = [
        ssl.DER_cert_to_PEM_cert(cert)
        for cert, encoding, trust in ssl.enum_certificates("ROOT")
        if encoding == "x509_asn" and (trust is True or server_auth in trust)
    ]
    # Added to certifi's roots, not in place of them: Windows fills its store on demand.
    public = Path(certifi.where()).read_text(encoding="utf-8")
    target.write_text(public + "".join(pems), encoding="utf-8")


def main() -> int:
    uv = os.environ.get("UV", "uv")
    with tempfile.TemporaryDirectory() as tmp:
        requirements = Path(tmp) / "requirements.txt"
        subprocess.run(
            [
                uv,
                "export",
                "--frozen",
                "--no-hashes",
                "--no-emit-project",
                "-q",
                "-o",
                str(requirements),
            ],
            check=True,
        )
        env = os.environ.copy()
        if sys.platform == "win32" and "REQUESTS_CA_BUNDLE" not in env:
            bundle = Path(tmp) / "windows-roots.pem"
            _windows_ca_bundle(bundle)
            env["REQUESTS_CA_BUNDLE"] = str(bundle)
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "pip_audit",
                "--disable-pip",
                "--no-deps",
                "-r",
                str(requirements),
            ],
            env=env,
            check=False,
        ).returncode


if __name__ == "__main__":
    sys.exit(main())
