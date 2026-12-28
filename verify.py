"""Validate generated policy graphs, DNS, and first-match domain decisions."""
from concurrent.futures import ThreadPoolExecutor
from fnmatch import fnmatchcase
import json
from pathlib import Path
import re

from delivery import PROFILES, cdn_root
from upstream import RAW, active, digest, download, require

# Expected first routing decisions, not measurements of the selected server's IP.
CASES = {
    "chatgpt.com": "AI服务", "api.openai.com": "AI服务", "auth.openai.com": "AI服务",
    "r.openai.com": "AI服务", "cdn.oaistatic.com": "AI服务", "claude.ai": "AI服务",
    "api.anthropic.com": "AI服务", "gemini.google.com": "AI服务", "grok.com": "AI服务",
    "github.com": "开发平台", "raw.githubusercontent.com": "开发平台",
    "www.google.com": "谷歌服务", "www.youtube.com": "YouTube", "www.netflix.com": "Netflix",
    "api.telegram.org": "Telegram", "www.tiktok.com": "TikTok", "www.douyin.com": "DIRECT",
    "www.apple.com": "DIRECT", "www.icloud.com": "DIRECT", "www.bilibili.com": "DIRECT",
    "weixin.qq.com": "DIRECT", "www.hsbc.com.hk": "DIRECT", "ip.cn": "DIRECT",
    "www.baidu.com": "DIRECT", "jd.com": "DIRECT", "www.taobao.com": "DIRECT",
    "chat.qwen.ai": "DIRECT", "qwen.com": "DIRECT", "chat.deepseek.com": "DIRECT",
    "www.doubao.com": "DIRECT", "cn.bing.com": "DIRECT", "bing.com.cn": "DIRECT",
    "www.bing.com": "微软服务", "onedrive.live.com": "OneDrive", "1drv.ms": "OneDrive",
    "store.steampowered.com": "游戏平台", "cdn.steamcontent.com": "DIRECT",
    "ad.12306.cn": "DIRECT", "ads.youtube.com": "YouTube",
    "sr-check-unlisted.invalid": "DIRECT", "example.notindomaintest.net": "GEOIP",
}
AD_CASES = {**CASES, "ad.12306.cn": "REJECT", "ads.youtube.com": "REJECT"}
BUILTINS = {"PROXY", "DIRECT", "REJECT"}


def check_groups(lines):
    graph = {}
    for line in lines:
        name, _, spec = line.partition(" = ")
        require(re.fullmatch(r"[\w-]+", name) and name not in graph and name not in BUILTINS,
                f"无效策略组名 {name}")
        kind, *fields = spec.split(",")
        targets = [x for x in fields if "=" not in x]
        opts = dict(x.split("=", 1) for x in fields if "=" in x)
        require(kind in {"url-test", "select", "fallback"}, "未知策略组类型")
        if "policy-regex-filter" in opts:
            require(not targets, "自动节点池不应嵌套其他策略")
            pattern = re.compile(opts["policy-regex-filter"])
            if name in ("故障转移", "自动优选", "AI固定"):
                require(pattern.match("US 01") and not pattern.match("剩余流量 80 GB"),
                        "节点筛选格式错误")
            if kind != "select":
                require(opts["url"] == "https://www.gstatic.com/generate_204", "测速地址错误")
        else:
            require(kind == "select" and targets and opts.get("policy-select-name") == targets[0],
                    f"{name} 默认策略错误")
        graph[name] = targets

    def visit(node, path):
        if node in BUILTINS:
            return {node}
        require(node in graph and node not in path, f"未知或循环策略 {node}")
        return {leaf for child in graph[node] for leaf in visit(child, path | {node})}

    for node in graph:
        leaves = visit(node, set())
        if node in ("AI服务", "通用代理", "开发平台", "谷歌服务", "Telegram"):
            require("DIRECT" not in leaves and "REJECT" not in leaves, f"{node} 出现非代理出口")
    return graph


def check_dns(lines, update):
    opts = dict(x.split(" = ", 1) for x in lines)
    require(len(lines) == len(opts), "通用参数重复")
    require(opts.get("update-url") == update, "更新地址异常")
    for key in ("dns-server", "fallback-dns-server"):
        require(all(re.fullmatch(r"https://[a-z0-9.-]+/dns-query#proxy", server)
                    for server in opts[key].split(",")), f"{key} 必须经代理")
    for key in ("proxy-dns-server", "direct-dns-server"):
        require(opts[key] == "https://dns.alidns.com/dns-query,https://doh.pub/dns-query",
                f"{key} 国内解析器异常")
    for key in ("dns-fallback-system", "dns-direct-system", "dns-direct-fallback-proxy",
                "allow-dns-all", "ipv6", "prefer-ipv6"):
        require(opts[key] == "false", f"{key} 必须关闭")
    require(opts["block-quic"] == "all-proxy" and
            opts["udp-policy-not-supported-behaviour"] == "REJECT", "UDP 策略异常")
    require(all(k not in opts for k in ("include", "always-ip-address")), "存在额外配置")


def check_cases(lines, tables, root, cases, groups):
    pending = set(cases)
    refs = []
    for line in lines:
        kind, name, action, *flags = line.split(",")
        require(action in groups or action in BUILTINS, f"未知路由 {action}")
        if kind == "RULE-SET":
            require(name.startswith(root) and name.endswith(".list") and not flags, "规则地址异常")
            key = name[len(root):-5]
            require(key in tables, f"规则表不存在 {key}")
            refs.append(key)
            entries = tables[key]
        elif kind.startswith("IP-"):
            require(flags == ["no-resolve"] and action == "REJECT", "广告 IP 预解析风险")
            continue
        else:
            require(kind in ("DOMAIN", "DOMAIN-SUFFIX") and not flags, "出现未知本地规则")
            entries = [kind + "," + name]
        # Index only the domain forms. IP, URL and UA need an actual request.
        for entry in entries:
            typ, _, value = entry.partition(",")
            value = value.lower()
            if typ == "DOMAIN":
                matches = {value} & pending
            elif typ == "DOMAIN-SUFFIX":
                matches = suffixes(value, pending)
            elif typ == "DOMAIN-KEYWORD":
                matches = {d for d in pending if value in d}
            elif typ == "DOMAIN-WILDCARD":
                matches = {d for d in pending if fnmatchcase(d, value)}
            else:
                continue
            for d in matches:
                require(cases[d] == action, f"{d} 预期 {cases[d]}，命中 {action} ({name})")
                pending.remove(d)
    require(len(refs) == 36 and len(set(refs)) == 36 and refs[-2:] == ["SupplementA", "SupplementP"],
            "规则表缺失或重复")
    require(pending == {d for d, target in cases.items() if target == "GEOIP"},
            f"分流样本未命中 {sorted(pending)}")


SUFFIXES = {}
for domain in CASES:
    labels = domain.split(".")
    for i in range(len(labels)):
        SUFFIXES.setdefault(".".join(labels[i:]), set()).add(domain)


def suffixes(value, pending):
    return SUFFIXES.get(value, set()) & pending


def verify(files, mirrors, base_url):
    tables = {name: active(data.decode()) for name, data in mirrors.items()}
    rule_root = base_url + "rules/" if base_url else RAW
    previous = None
    for file, cases in (("enhanced.conf", CASES), ("enhanced-ad.conf", AD_CASES)):
        lines = active(files[file].decode())
        require([s for s in lines if s.startswith("[")] ==
                ["[General]", "[Proxy Group]", "[Rule]", "[Host]"], "多余或缺失的配置区段")
        p, r, h = map(lines.index, ("[Proxy Group]", "[Rule]", "[Host]"))
        require(lines[h + 1:] == ["localhost = 127.0.0.1"], "额外 Host 覆写")
        check_dns(lines[1:p], base_url + file if base_url else None)
        groups = check_groups(lines[p + 1:r])
        rules = lines[r + 1:h]
        require(rules[-2:] == ["GEOIP,CN,DIRECT", "FINAL,通用代理,force-remote-dns"],
                "GEOIP 或兜底异常")
        check_cases(rules[:-2], tables, rule_root, cases, groups)
        rejects = [s for s in rules if ",REJECT" in s]
        common = [s for s in lines if not s.startswith("update-url = ") and ",REJECT" not in s]
        if previous is None:
            require(not rejects, "基础版存在拦截项")
            previous = common
        else:
            require(len(rejects) >= 40000 and previous == common, "两版配置异常")
    return {"groups": len(groups), "tables": len(tables), "rejects": len(rejects),
            "domain_assertions": len(CASES) + len(AD_CASES)}


def check_online(folder):
    """Compare published Raw data to this exact build, independent of remote manifests."""
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    root = manifest["update_root"]
    require(root and root.startswith("https://raw.githubusercontent.com/"), "发布地址异常")

    def check(path):
        data = (folder / path).read_bytes()
        expected = manifest["sha256"].get(path, digest(data))
        require(digest(data) == expected and
                digest(download(root + path, 8_000_000)) == expected, f"线上与本地不符 {path}")

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(check, [*manifest["sha256"], "manifest.json"]))
        if manifest.get("cdn_root"):
            mirror = cdn_root(root)
            require(mirror == manifest["cdn_root"], "备用地址异常")

            def check_cdn(path):
                data = download(mirror + path, 8_000_000)
                require(digest(data) == manifest["sha256"][path],
                        f"备用线路缓存滞后或内容不同 {path}")

            list(executor.map(check_cdn, [*PROFILES.values(),
                                          *(x for x in manifest["sha256"] if x.startswith("rules/"))]))
    print("线上配置、规则与清单校验通过")


if __name__ == "__main__":
    check_online(Path(__file__).resolve().parent / "dist")
