import json
from pathlib import Path
import re
import tempfile
import tomllib
import unittest
from unittest.mock import patch

import build
import delivery
import upstream
import verify


class TestBuilder(unittest.TestCase):
    def setUp(self):
        self.profile = tomllib.loads((build.ROOT / "profile.toml").read_text(encoding="utf8"))
        self.dns = upstream.active((build.ROOT / "general.conf.in").read_text(encoding="utf8"))[1:]

    def test_groups_have_no_cycles(self):
        graph = verify.check_groups(build.groups(self.profile))
        self.assertIn("AI固定", graph["AI服务"])
        self.assertIn("自动优选", graph["通用代理"])
        self.assertIn("故障转移", graph["通用代理"])
        with self.assertRaises(ValueError):
            verify.check_groups(["甲 = select,乙,policy-select-name=乙", "乙 = select,甲,policy-select-name=甲"])

    def test_invalid_default(self):
        self.profile["defaults"]["AI服务"] = "DIRECT"
        with self.assertRaises(ValueError):
            build.groups(self.profile)

    def test_filters(self):
        lines = build.groups(self.profile)
        filters = {s.split(" = ")[0]: re.compile(s.split("policy-regex-filter=")[1])
                   for s in lines if "policy-regex-filter=" in s}
        for region, node in [("香港优选", "HK01"), ("日本优选", "东京"), ("美国手选", "US 02"),
                             ("新加坡优选", "SG-1"), ("台湾优选", "台北"), ("美国手选", "🇺🇸 03")]:
            self.assertTrue(filters[region].match(node))
        self.assertFalse(filters["美国手选"].match("Australia 01"))
        for f in filters.values():
            self.assertFalse(f.match("香港 US JP SG TW 到期时间"))
        self.assertTrue(filters["自动优选"].match("线路 01"))

    def test_fallback_privacy(self):
        verify.check_dns(self.dns, None)
        unsafe = [s.replace("https://dns10.quad9.net/dns-query#proxy", "system") for s in self.dns]
        with self.assertRaises(ValueError):
            verify.check_dns(unsafe, None)
        with self.assertRaises(ValueError):
            verify.check_dns([*self.dns, "update-url = https://other.invalid"], None)

    def test_reject_unsafe_table(self):
        for text in ("[Script]\nfoo", "IP-CIDR,1.2.3.0/24", "DOMAIN,x,PROXY",
                     "IP-ASN,123,no-resolve,extra", "RULE-SET,https://example.org", "<html>"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                upstream.check_table("test", text)
        self.assertEqual(2, upstream.check_table("test", "IP-ASN,123,no-resolve\nDOMAIN,x.org"))

    def test_ad_guards(self):
        for bad in ("DOMAIN-SUFFIX,com,REJECT", "IP-CIDR,1.2.3.0/24,REJECT",
                    "DOMAIN,login.example.org,DIRECT", "[Script]", "URL-REGEX,^.*,REJECT"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                upstream.read_ads("[Rule]", "[Rule]\n" + bad)

    def test_only_the_permitted_ad_exception_is_removed(self):
        src = upstream.Source("a" * 40, {}, {}, [
            "DOMAIN-SUFFIX,r.openai.com,REJECT", "DOMAIN-SUFFIX,ads.example.org,REJECT"])
        head, ads, tail = build.routing(self.profile, src, None)
        self.assertIn("DOMAIN-SUFFIX,r.openai.com,AI服务", head)
        self.assertEqual(ads, ["DOMAIN-SUFFIX,ads.example.org,REJECT"])
        self.assertNotIn("raw.githubusercontent.com", "\n".join(tail))
        self.assertEqual(36, sum(s.startswith("RULE-SET," + upstream.CDN_RULES) for s in tail))

    def test_self_hosted_urls(self):
        base = build.public_root("example/enhanced", "main")
        self.assertEqual(base, "https://cdn.jsdelivr.net/gh/example/enhanced@main/dist/")
        delivery.check_cdn_root(base)
        with self.assertRaises(ValueError):
            delivery.check_cdn_root("https://raw.githubusercontent.com/example/enhanced/main/dist/")
        self.assertIsNone(build.public_root(None, "main"))
        for repo in (upstream.REPO, "bad/../input", "invalid", "example/x\nfoo"):
            with self.assertRaises(ValueError):
                build.public_root(repo, "main")

    def test_all_rules_use_jsdelivr_and_keep_their_order(self):
        source = upstream.Source("a" * 40, {}, {}, [])
        hosted = build.public_root("demo/sr", "release")
        for root, expected in [(hosted, "https://cdn.jsdelivr.net/gh/demo/sr@release/dist/rules/"),
                               (None, f"https://cdn.jsdelivr.net/gh/{upstream.REPO}@main/rules/")]:
            _, _, tail = build.routing(self.profile, source, root)
            refs = [s.split(",")[1] for s in tail if s.startswith("RULE-SET,")]
            self.assertEqual(refs, [expected + name + ".list" for name in upstream.NAMES])
            self.assertEqual(len(set(refs)), 36)
            self.assertIn("RULE-SET," + expected + "China.list,DIRECT", tail)
            self.assertIn("RULE-SET," + expected + "Global.list,通用代理", tail)

    def test_cdn_preserves_update_urls_and_ad_flags(self):
        mirror = build.public_root("demo/sr", "main")
        ads = ["DOMAIN-SUFFIX,ad.example.org,REJECT", "IP-CIDR,192.0.2.0/24,REJECT,no-resolve"]
        data = {}
        for name in delivery.PROFILES:
            block = ads if name == "enhanced-ad.conf" else []
            data[name] = "\n".join([f"update-url = {mirror}{name}", "[Rule]", *block,
                                    f"RULE-SET,{mirror}rules/AI.list,AI服务"]).encode()
        delivery.add_alternates(data, mirror, ads)
        self.assertIn(b"IP-CIDR,192.0.2.0/24,no-resolve", data[delivery.BLOCK])
        for name in (*delivery.PROFILES, *delivery.PROFILES.values()):
            self.assertIn(f"update-url = {mirror}{name}".encode(), data[name])
            self.assertIn(f"RULE-SET,{mirror}rules/AI.list".encode(), data[name])
            self.assertNotIn(b"raw.githubusercontent.com", data[name])
        self.assertNotIn(b"AdBlock.list", data["cdn.conf"])
        self.assertIn(b"AdBlock.list,REJECT", data["cdn-ad.conf"])
        data["cdn.conf"] = data["cdn.conf"].replace(b"cdn.jsdelivr.net", b"raw.githubusercontent.com")
        with self.assertRaises(ValueError):
            delivery.check_alternates(data, mirror)

    def test_standalone_has_no_remote_tables_or_update_url(self):
        root = build.public_root("test/repo", "main")
        data = {f"rules/{i}.list": b"DOMAIN,example.org\nIP-ASN,123,no-resolve" for i in range(36)}
        lines = [f"update-url = {root}enhanced.conf", "[Rule]",
                 *(f"RULE-SET,{root}{k},PROXY" for k in data), "FINAL,PROXY,force-remote-dns"]
        offline = delivery.standalone("\n".join(lines), data, root)
        self.assertNotIn(b"RULE-SET,", offline)
        self.assertNotIn(b"update-url", offline)
        self.assertEqual(offline.count(b"DOMAIN,example.org,PROXY\nIP-ASN,123,PROXY,no-resolve"), 36)
        self.assertTrue(offline.endswith(b"FINAL,PROXY,force-remote-dns\n"))

    def test_partial_download_retried(self):
        from http.client import IncompleteRead
        with patch("upstream.urlopen", side_effect=IncompleteRead(b"partial")) as get, \
                patch("upstream.time.sleep"):
            with self.assertRaises(IncompleteRead):
                upstream.download("https://example.invalid/test", 100)
            self.assertEqual(get.call_count, 3)

    def test_failed_sync_preserves_files(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            old = {"enhanced.conf": b"known good", "manifest.json": b"{}"}
            build.publish(old, root / "dist")
            with patch("build.ROOT", root), patch("sys.argv", ["build.py", "--repo", "test/repo"]), \
                    patch("upstream.fetch", side_effect=OSError("network offline")):
                with self.assertRaises(OSError):
                    build.main()
            for name, content in old.items():
                self.assertEqual((root / "dist" / name).read_bytes(), content)

    def test_health_check_detects_stale_rule(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            data = b"old"
            (root / "example.list").write_bytes(data)
            base = build.public_root("example/enhanced", "main")
            manifest = {"update_root": base, "cdn_root": base,
                        "sha256": {"example.list": upstream.digest(data)}}
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf8")
            with patch("verify.download", return_value=b"new"), self.assertRaises(ValueError):
                verify.check_online(root)
