"""Aquisição e seleção em repositórios descartáveis, sem acesso à rede."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lifecycle import source


class SourceTest(unittest.TestCase):
    def test_github_only(self):
        for repo in ("owner/repo", "https://github.com/owner/repo.git/", "owner/repo.git"):
            self.assertEqual(source.canonical(repo), "https://github.com/owner/repo.git")
        for repo in ("../x", "a/..", "http://github.com/a/b", "file:///a/b", "a/b#x",
                     "git@github.com:a/b", "https://user:SECRET@github.com/a/b",
                     "https://github.com/a/b?token=SECRET", "-h/repo", "a/b/.git"):
            with self.assertRaises(ValueError) as error:
                source.canonical(repo)
            self.assertNotIn("SECRET", str(error.exception))

    def git(self, *args, stdin=b""):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=t@example.org",
             "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false",
             "-c", f"core.hooksPath={os.devnull}", *args],
            cwd=self.repo, input=stdin).decode().strip()

    def local(self, files):
        tmp = tempfile.TemporaryDirectory(prefix="origem á ")
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.git("init", "-q", "--template=", "-b", "main")
        for name, data in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.git("add", ".")
        self.git("commit", "-qm", "fixture")
        self.enterContext(patch.object(source, "_transport", return_value=self.repo.as_uri()))
        return self.git("rev-parse", "HEAD")

    def test_discovery_and_references(self):
        sha = self.local({"SKILL.md": b"root", "skills/a/SKILL.md": b"nested",
                          "scripts/demo.sh": b"exit 1", "README.md": b"docs", "LICENSE": b"owner"})
        self.git("tag", "-a", "v1", "-m", "v1")
        for ref in ("v1", "main", sha, "HEAD", "refs/heads/main"):
            with self.subTest(ref=ref):
                tree = source.fetch("owner/repo", ref)
                self.assertEqual(tree.revision, sha)
                self.assertEqual(tree.candidates, [".", "skills/a"])
                self.assertEqual(tree.select(".", [], []),
                                 {"SKILL.md": b"root", "scripts/demo.sh": b"exit 1", "LICENSE": b"owner"})
                self.assertEqual(tree.select("skills/a", [], []),
                                 {"SKILL.md": b"nested", "LICENSE": b"owner"})

    def test_sandbox_and_selection(self):
        self.local({"a/SKILL.md": b"doc", "a/scripts/run": b"code", "a/assets/demo": b"music",
                    "a/trap\u202e.txt": b"invalid", "LICENSE": b"notice", "a/.gitattributes": b"* filter=trap\n"})
        trap = self.repo.parent / (self.repo.name + ".trap")
        self.addCleanup(trap.unlink, missing_ok=True)
        with patch.dict(os.environ, {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "filter.trap.smudge",
                                     "GIT_CONFIG_VALUE_0": f"touch '{trap.as_posix()}'"}):
            tree = source.fetch("owner/repo")
        self.assertFalse(trap.exists())
        self.assertEqual(tree.select("a", ["scripts/*", "assets/*"], ["assets/*", "LICENSE"]),
                         {"SKILL.md": b"doc", "scripts/run": b"code", "LICENSE": b"notice"})
        for path, include in (("a", []), ("../a", []), ("a", ["../outside"]), ("a", ["C:/temp"])):
            with self.assertRaises(ValueError):
                tree.select(path, include, [])

    def test_git_links(self):
        sha = self.local({"SKILL.md": b"doc"})
        oid = self.git("hash-object", "-w", "--stdin", stdin=b"../outside")
        self.git("update-index", "--add", "--cacheinfo", f"120000,{oid},scripts/link")
        self.git("update-index", "--add", "--cacheinfo", f"160000,{sha},assets/submodule")
        self.git("commit", "-qm", "links")
        tree = source.fetch("owner/repo")
        for include in (["scripts/*"], ["assets/*"]):
            with self.assertRaises(ValueError):
                tree.select(".", include, [])

    def test_bad_references(self):
        self.local({"SKILL.md": b"doc"})
        for ref in ("--upload-pack=echo", "a:refs/heads/main", "missing", "../HEAD", "origin *"):
            with self.assertRaises(ValueError):
                source.fetch("owner/repo", ref)

    def test_tracking_reference_validation(self):
        for ref in ("HEAD", "refs/tags/v1.0", "main", "feature/ok", "ab" * 20):
            self.assertIsNone(source.validate_ref(ref))
        for ref in (None, "", "bad.lock", "--flag", "refs/.hidden", "a//b", "a..b", "main~1"):
            with self.assertRaises(ValueError):
                source.validate_ref(ref)

    def test_ancestor_licenses_and_executables(self):
        self.local({"skills/demo/SKILL.md": b"doc", "skills/demo/run": b"code",
                    "skills/demo/skip": b"omit", "LICENSES/MIT.txt": b"MIT",
                    "THIRD_PARTY_NOTICES.md": b"notice", "skills/ATTRIBUTIONS": b"author",
                    "elsewhere/LICENSES/other.txt": b"irrelevant"})
        self.git("update-index", "--chmod=+x", "skills/demo/run", "skills/demo/skip")
        self.git("commit", "-qm", "executables")
        tree = source.fetch("owner/repo")
        files = tree.select("skills/demo", ["run"], ["LICENSES/*"])
        self.assertEqual(files, {"SKILL.md": b"doc", "run": b"code", "LICENSES/MIT.txt": b"MIT",
                                 "THIRD_PARTY_NOTICES.md": b"notice", "ATTRIBUTIONS": b"author"})
        self.assertEqual(tree.executables("skills/demo", files), ["run"])

    def test_filtered_transport(self):
        self.local({"SKILL.md": b"doc", "scripts/demo.py": b"help", "README": b"docs"})
        self.git("config", "uploadpack.allowFilter", "true")
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")
        tree = source.fetch("owner/repo")
        self.assertEqual(tree.select(".", [], []), {"SKILL.md": b"doc", "scripts/demo.py": b"help"})

    def test_changed_commit_cannot_masquerade_as_sha(self):
        sha = self.local({"SKILL.md": b"doc"})
        self.git("commit", "--allow-empty", "-qm", "new")
        self.git("update-ref", f"refs/heads/{sha}", "HEAD")
        try:
            tree = source.fetch("owner/repo", sha)
        except ValueError:
            return
        self.assertEqual(tree.revision, sha)
