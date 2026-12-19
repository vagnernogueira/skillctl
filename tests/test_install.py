import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class Install(unittest.TestCase):
    def test_switch(self):
        with tempfile.TemporaryDirectory(prefix="skillctl install ") as tmp:
            base = Path(tmp).resolve()
            src, prefix = base / "src", base / "user"
            src.mkdir()
            for name in ["install.py", "install.sh", "install.ps1"]:
                shutil.copyfile(Path(__file__).resolve().parents[1] / name, src / name)
            (src / "requirements.txt").touch()
            (base / "skills.toml").write_bytes(b"catalog")

            def run(*args, ok=True):
                r = subprocess.run(args, cwd=base, capture_output=True, timeout=120)
                self.assertEqual(r.returncode == 0, ok, (args, r.stdout, r.stderr))
                return r.stdout.strip()

            def git(*args):
                return run("git", "-C", src, "-c", "user.name=Test", "-c", "user.email=t@example.org",
                           "-c", "commit.gpgSign=false", *args)

            def tag(version, code):
                (src / "skillctl.py").write_text(code)
                git("add", ".")
                git("commit", "-qm", version)
                git("tag", version)
                return git("rev-parse", "HEAD").decode()

            def install(version, sha, ok=True):
                shell = (["pwsh", "-NoProfile", "-File", src / "install.ps1"] if os.name == "nt"
                         else ["bash", src / "install.sh"])
                run(*shell, "--prefix", prefix, "--tag", version, "--commit", sha, ok=ok)

            git("init", "-q")
            first = tag("v1.0.0", "print('one')")
            second = tag("v1.1.0", "print('two')")
            bad = tag("v1.2.0", "raise SystemExit(5)")
            cli = prefix / "bin" / ("skillctl.cmd" if os.name == "nt" else "skillctl")
            install("v1.0.0", first)
            install("v1.0.0", first)
            self.assertEqual(run(cli), b"one")
            install("v1.1.0", first, ok=False)
            self.assertEqual(run(cli), b"one")
            install("v1.1.0", second)
            install("v1.2.0", bad, ok=False)
            self.assertEqual(run(cli), b"two")
            install("v1.0.0", first)
            self.assertEqual(run(cli), b"one")
            (prefix / "share/skillctl/v1.1.0/skillctl.py").write_text("print('changed')")
            install("v1.1.0", second, ok=False)
            self.assertEqual(run(cli), b"one")
            self.assertEqual((base / "skills.toml").read_bytes(), b"catalog")
