from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit

import delivery
import release


class TestRelease(unittest.TestCase):
    def setUp(self):
        self.url = "https://cdn.jsdelivr.net/gh/example/enhanced@main/dist/"
        self.path = "rules/AI.list"
        self.bundle = {self.path: b"new"}
        self.enterContext(redirect_stdout(StringIO()))

    def test_primary_and_standby_equivalence(self):
        root, files = delivery.read_distribution(release.ROOT / "dist")
        pages, site = delivery.backup_site(root, files)
        owner, repo, _ = delivery.check_cdn_root(root)
        self.assertEqual(pages, f"https://{owner.lower()}.github.io/{repo}/")
        self.assertEqual(42, len(files))
        self.assertEqual(set(site), {"index.html", "backup.conf", "backup-ad.conf", *delivery.TABLES})
        for path in delivery.TABLES:
            self.assertEqual(files[path], site[path])
        for name, expected in (("backup.conf", 36), ("backup-ad.conf", 37)):
            text = site[name].decode()
            self.assertNotIn("jsdelivr", text)
            self.assertNotIn("raw.githubusercontent.com", text)
            self.assertIn("update-url = " + pages + name, text.splitlines())
            self.assertEqual(text.count("RULE-SET," + pages), expected)
            original = name.replace("backup", "cdn")
            restored = text.replace(pages, root).replace(root + name, root + original)
            self.assertEqual(restored.encode(), files[original])
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "standby"
            release.stage(folder, site)
            self.assertEqual({p.relative_to(folder).as_posix(): p.read_bytes()
                              for p in folder.rglob("*") if p.is_file()}, site)
            with self.assertRaises(FileExistsError):
                release.stage(folder, site)

    def test_reject_missing_extra_and_tampered_files(self):
        with tempfile.TemporaryDirectory() as d:
            dst = Path(d)
            _, files = delivery.read_distribution(release.ROOT / "dist")
            manifest = json.loads(files["manifest.json"])
            for invalid in ({"../unsafe": "0"}, {}):
                (dst / "manifest.json").write_text(json.dumps({**manifest, "sha256": invalid}))
                with self.assertRaises(ValueError):
                    delivery.read_distribution(dst)
            (dst / "manifest.json").write_bytes(files["manifest.json"])
            (dst / delivery.PUBLIC_FILES[0]).write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "校验失败"):
                delivery.read_distribution(dst)

    def test_only_stale_paths_are_purged_and_rechecked(self):
        good = "rules/Global.list"
        pending = [b"old", b"old", b"new"]
        def fetch(url, _limit):
            return b"ok" if url.endswith(good) else pending.pop(0)
        with patch("release.request_bytes", side_effect=fetch) as get, patch("release.purge") as refresh:
            release.check_site(self.url, {good: b"ok", **self.bundle}, repair=True, delays=(0, 0, 0))
            refresh.assert_called_once_with(self.url, self.path)
            self.assertEqual(4, get.call_count)

    def test_transient_timeouts_are_not_purged(self):
        with patch("release.request_bytes", side_effect=[TimeoutError(), b"new"]), \
                patch("release.purge") as refresh:
            release.check_site(self.url, self.bundle, repair=True, delays=(0, 0))
            refresh.assert_not_called()

    def test_slow_cdn_can_catch_up_after_two_stale_refreshes(self):
        clock = 0
        purged_at = []

        def advance(seconds):
            nonlocal clock
            clock += seconds

        def fetch(url, limit):
            return b"new" if len(purged_at) >= 3 else b"old"

        with patch("release.time.sleep", side_effect=advance), \
                patch("release.time.monotonic", side_effect=lambda: clock), \
                patch("release.request_bytes", side_effect=fetch), \
                patch("release.purge", side_effect=lambda root, path: purged_at.append(clock)):
            release.check_site(self.url, self.bundle, repair=True, delays=release.CDN_DELAYS)
        self.assertEqual(len(purged_at), 3)
        self.assertTrue(all(b - a >= 300 for a, b in zip(purged_at, purged_at[1:])))
        self.assertGreater(clock, purged_at[-1])

    def test_missing_file_is_retried_and_rechecked_even_after_throttling(self):
        missing = HTTPError(self.url + self.path, 404, "missing", {}, None)
        with patch("release.request_bytes", side_effect=[missing, b"new"]), \
                patch("release.purge", side_effect=ValueError("throttled")) as refresh:
            release.check_site(self.url, self.bundle, repair=True, delays=(0, 0))
            refresh.assert_called_once_with(self.url, self.path)

    def test_throttling_reset_delays_purges_but_not_download_checks(self):
        clock = 0
        downloads, purges = [], []
        key = urlsplit(self.url + self.path).path

        def advance(seconds):
            nonlocal clock
            clock += seconds

        def fetch(url, limit, **kwargs):
            if url == "https://purge.jsdelivr.net" + key:
                purges.append(clock)
                item = ({"throttled": True, "throttlingReset": 595} if len(purges) == 1
                        else {"throttled": False, "providers": {"test": True}})
                return json.dumps({"status": "finished", "paths": {key: item}}).encode()
            downloads.append(clock)
            return b"new" if len(purges) == 2 else b"old"

        with patch("release.time.sleep", side_effect=advance), \
                patch("release.time.monotonic", side_effect=lambda: clock), \
                patch("release.request_bytes", side_effect=fetch):
            release.check_site(self.url, self.bundle, repair=True, delays=(0, 315, 315, 30))
        self.assertEqual(purges, [0, 630])
        self.assertEqual(downloads, [0, 315, 630, 660])

    def test_purge_success_cannot_hide_a_bad_download(self):
        with patch("release.request_bytes", return_value=b"stale"), patch("release.purge") as refresh:
            with self.assertRaisesRegex(ValueError, "AI.list"):
                release.check_site(self.url, self.bundle, repair=True, delays=(0, 0, 0))
            self.assertEqual(refresh.call_count, 1)

    def test_purge_scope_and_provider_status(self):
        key = urlsplit(self.url + self.path).path
        with patch("release.request_bytes") as get:
            for root, path in [(self.url, "../private"), ("https://other.example/", self.path)]:
                with self.assertRaises(ValueError):
                    release.purge(root, path)
            get.assert_not_called()
            item = {"throttled": False, "providers": {"A": True, "B": False}}
            for ok in (False, True):
                item["providers"]["B"] = ok
                get.return_value = json.dumps({"status": "finished", "paths": {key: item}}).encode()
                if ok:
                    release.purge(self.url, self.path)
                else:
                    with self.assertRaises(ValueError):
                        release.purge(self.url, self.path)
                self.assertEqual("https://purge.jsdelivr.net" + key, get.call_args.args[0])


class TestRollback(unittest.TestCase):
    """Constrain all pushes to an isolated local repository."""
    def setUp(self):
        self.enterContext(redirect_stdout(StringIO()))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        working = Path(tmp.name) / "work"
        upstream = Path(tmp.name) / "remote.git"
        subprocess.run(["git", "init", "--quiet", "--bare", str(upstream)], check=True)
        subprocess.run(["git", "init", "--quiet", "-b", "main", str(working)], check=True)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(working)
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("remote", "add", "origin", str(upstream))
        Path("dist").mkdir()
        Path("dist/cdn.conf").write_bytes(b"last verified")
        Path("profile.toml").write_bytes(b"personal")
        self.git("add", "dist/cdn.conf", "profile.toml")
        self.git("commit", "-qm", "before")
        self.parent = self.git("rev-parse", "HEAD")

    def git(self, *arguments):
        return subprocess.check_output(["git", *arguments], text=True).strip()

    def publish(self, path):
        Path(path).write_bytes(b"change")
        self.git("commit", "-qam", "published")
        self.git("push", "-q", "origin", "main")
        return self.git("rev-parse", "HEAD")

    def test_failed_release_restores_exact_tree_with_new_commit(self):
        commit = self.publish("dist/cdn.conf")
        release.rollback(commit, self.parent, "main")
        self.assertEqual(self.git("rev-parse", "HEAD^"), commit)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.git("rev-parse", "origin/main"))
        self.assertEqual(b"last verified", Path("dist/cdn.conf").read_bytes())
        self.assertEqual(b"personal", Path("profile.toml").read_bytes())

    def test_refuse_a_custom_rule_change(self):
        commit = self.publish("profile.toml")
        with self.assertRaises(ValueError):
            release.rollback(commit, self.parent, "main")
        self.assertEqual(commit, self.git("rev-parse", "HEAD"))

    def test_refuse_to_overwrite_a_later_remote_commit(self):
        commit = self.publish("dist/cdn.conf")
        self.git("commit", "-q", "--allow-empty", "-m", "newer")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "--detach", commit)
        with self.assertRaisesRegex(ValueError, "远端已有新提交"):
            release.rollback(commit, self.parent, "main")
        self.assertNotEqual(commit, self.git("rev-parse", "origin/main"))
