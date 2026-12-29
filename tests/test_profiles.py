from datetime import datetime, timezone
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


class TestProfileHeader(unittest.TestCase):
    def setUp(self):
        self.source = upstream.Source(
            "abc123def456" + "7" * 28,
            {n: b"DOMAIN,example.org\n" for n in upstream.NAMES},
            {n: 1 for n in upstream.NAMES},
            ["DOMAIN-SUFFIX,r.openai.com,REJECT", "DOMAIN-SUFFIX,ads.example.org,REJECT"],
        )
        self.start = datetime(2026, 12, 31, 21, 0, 9, tzinfo=timezone.utc)
        self.root = build.public_root("demo/sr", "main")

    def generate(self, instant, root):
        # This tiny fixture exercises the real profile/standby builders without live data.
        with patch("build.verify", return_value={}):
            return build.generate(self.source, root, synced_at=instant)

    def test_same_beijing_time_and_filtered_counts_across_profiles(self):
        files = self.generate(self.start, self.root)
        local = self.generate(self.start, None)
        _, backup = delivery.backup_site(self.root, files)
        meta = json.loads(files["manifest.json"])
        self.assertEqual(meta["synced_at"], "2027-01-01T05:00:09+08:00")
        self.assertEqual(meta["routing_rule_count"], 36)
        for group in (files, local, backup):
            for name, data in group.items():
                if name.endswith(".conf"):
                    ad = name.endswith("-ad.conf")
                    self.assertEqual(data.decode().splitlines()[:5], [
                        "# 小火箭增强版 · " + ("去广告版" if ad else "基础版"),
                        "# 更新时间  2027-01-01 05:00:09（北京时间）",
                        "# 规则版本  abc123def456",
                        "# 分流规则  36 条（36 张表）",
                        "# 广告拦截  " + ("1 条" if ad else "0 条（未启用）"),
                    ], name)

    def test_resync_only_changes_the_time_when_inputs_are_identical(self):
        old = self.generate(self.start, self.root)
        new = self.generate(self.start.replace(hour=22), self.root)
        for name in delivery.PUBLIC_FILES:
            self.assertEqual(old[name].replace(b"05:00:09", b"06:00:09"), new[name])
        self.assertEqual(self.generate(datetime.fromisoformat(
            json.loads(new["manifest.json"])["synced_at"]), self.root), new)

    def test_new_revision_and_rule_count_are_picked_up(self):
        self.source.revision = "f" * 40
        self.source.counts["AI"] += 7
        self.source.ads.append("DOMAIN-SUFFIX,ads2.example.org,REJECT")
        files = self.generate(self.start, self.root)
        for name in ("cdn.conf", "cdn-ad.conf"):
            lines = files[name].decode().splitlines()
            self.assertEqual(lines[2], "# 规则版本  ffffffffffff")
            self.assertEqual(lines[3], "# 分流规则  43 条（36 张表）")
        self.assertEqual(files["cdn-ad.conf"].decode().splitlines()[4], "# 广告拦截  2 条")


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

    def test_picked_fallback_only_includes_tagged_remarks(self):
        lines = build.groups(self.profile)
        pool, = [s for s in lines if s.startswith("自选故障转移 = ")]
        self.assertTrue(pool.startswith("自选故障转移 = fallback,"))
        self.assertIn(f",interval={self.profile['probe']['interval']},"
                      f"timeout={self.profile['probe']['timeout']},", pool)
        pattern = re.compile(pool.split("policy-regex-filter=")[1])
        chosen = ["SRFB-01", "SRFB-02 日本", "SRFB-03 备用"]
        others = ["01", "JP 04", "美国 SRFB-01", "SRFB-", "SRFB-  ", "SRFB_01",
                  "SRFB-剩余流量 80 GB", "SRFB-到期时间", "SRFB-Traffic Left"]
        self.assertEqual([s for s in others + chosen if pattern.search(s)], chosen)
        self.assertFalse(any(pattern.search(s) for s in others))

    def test_picked_fallback_is_an_additional_service_choice(self):
        graph = verify.check_groups(build.groups(self.profile))
        for service, default in self.profile["defaults"].items():
            self.assertEqual(graph[service][0], default)
            self.assertEqual(graph[service].count("自选故障转移"), 1)
            self.assertIn("故障转移", graph[service])
            self.assertIn("自动优选", graph[service])
        self.assertEqual(graph["自选故障转移"], [])

    def test_reject_unrestricted_or_nested_picked_fallback(self):
        lines = build.groups(self.profile)
        pool, = [s for s in lines if s.startswith("自选故障转移 = ")]
        for bad in [pool.split("policy-regex-filter=")[0] + "policy-regex-filter=.+",
                    pool.replace("fallback,", "url-test,"),
                    *(pool.replace("fallback,", f"fallback,{target},")
                      for target in ("PROXY", "DIRECT", "故障转移"))]:
            with self.subTest(group=bad), self.assertRaisesRegex(ValueError, "自选故障转移"):
                verify.check_groups([bad])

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
        base = build.public_root("example/enhanced", "main")
        with patch("verify.read_distribution", return_value=(base, {"rules/AI.list": b"new"})), \
                patch("release.request_bytes", return_value=b"old"), patch("release.time.sleep"), \
                patch("builtins.print"), \
                self.assertRaisesRegex(ValueError, "AI.list"):
            verify.check_online(Path("dist"))
