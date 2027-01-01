"""Acceptance tests: results on Windows must not depend on the machine's locale or state."""

from __future__ import annotations

import importlib.util
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class TestWindowsRobustness(unittest.TestCase):
    # check.sh also runs under a bare python3, without the dev tools: `make cov` runs this one in CI.
    @unittest.skipUnless(importlib.util.find_spec("certifi"), "needs the dev dependencies")
    def test_audit_keeps_public_roots_beside_the_windows_ones(self) -> None:
        # Windows downloads roots on demand, so a fresh machine's store can lack PyPI's.
        import certifi

        path = REPO_ROOT / "scripts" / "pip-audit-locked.py"
        spec = importlib.util.spec_from_file_location("audit_dependencies", path)
        assert spec and spec.loader
        audit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(audit)

        store = [(b"local-root", "x509_asn", True)]
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(ssl, "enum_certificates", return_value=store, create=True),
        ):
            bundle = Path(tmp) / "bundle.pem"
            audit._windows_ca_bundle(bundle)
            text = bundle.read_text(encoding="utf-8")

        self.assertIn(Path(certifi.where()).read_text(encoding="utf-8"), text)
        self.assertIn(ssl.DER_cert_to_PEM_cert(b"local-root"), text)

    def test_check_scripts_decode_subprocess_output_as_utf8(self) -> None:
        scripts = [*(REPO_ROOT / ".github" / "scripts").glob("*.py")]
        for script in sorted([*scripts, *(REPO_ROOT / "scripts").glob("*.py")]):
            source = script.read_text(encoding="utf-8")
            for call in source.split("subprocess.run(")[1:]:
                arguments = call.split("check=")[0]
                if "text=True" in arguments:
                    self.assertIn('encoding="utf-8"', arguments, script.name)

    def test_forcing_functions_resolve_bash_on_path(self) -> None:
        # On Windows a bare `bash` finds System32's WSL launcher before PATH.
        script = REPO_ROOT / ".github" / "scripts" / "check_forcing_functions.py"
        source = script.read_text(encoding="utf-8")
        self.assertIn('shutil.which("bash")', source)
        self.assertNotIn('["bash",', source)

    def test_scanner_audit_does_not_read_dev_stdin(self) -> None:
        makefile = REPO_ROOT / "agentic-readiness" / "scanner" / "Makefile"
        self.assertNotIn("/dev/stdin", makefile.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
