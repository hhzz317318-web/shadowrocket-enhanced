"""Alternate downloads and offline imports for the verified, published profiles."""
import json
from pathlib import Path
import re

from upstream import active, check_table, digest, require

PROFILES = {"enhanced.conf": "cdn.conf", "enhanced-ad.conf": "cdn-ad.conf"}
BLOCK = "rules/AdBlock.list"


def cdn_root(raw_root):
    match = re.fullmatch(r"https://raw\.githubusercontent\.com/([^/]+/[^/]+)/([^/]+)/dist/", raw_root)
    require(match, "无法识别 GitHub 规则地址")
    repo, branch = match.groups()
    return f"https://cdn.jsdelivr.net/gh/{repo}@{branch}/dist/"


def with_policy(entry, policy):
    """Convert a RULE-SET entry to an inline rule without moving no-resolve."""
    if entry.endswith(",no-resolve"):
        return entry.removesuffix(",no-resolve") + f",{policy},no-resolve"
    return entry + "," + policy


def add_cdn(files, raw_root, ads):
    root = cdn_root(raw_root)
    block = "\n".join(s.replace(",REJECT", "", 1) for s in ads) + "\n"
    require(check_table("AdBlock", block) == len(ads), "广告表格式有误")
    files[BLOCK] = block.encode()
    for original, alternate in PROFILES.items():
        content = files[original].decode().replace(raw_root, root)
        content = content.replace(f"update-url = {root}{original}", f"update-url = {root}{alternate}")
        if original == "enhanced-ad.conf":
            content = content.replace("\n".join(ads), f"RULE-SET,{root}{BLOCK},REJECT", 1)
        files[alternate] = content.encode()
    check_alternates(files, raw_root)
    return root


def check_alternates(files, raw_root):
    """Restore the small CDN profiles to their inline source and compare exactly."""
    root = cdn_root(raw_root)
    for original, alternate in PROFILES.items():
        payload = files[alternate]
        require(len(payload) < 64000 and b"raw.githubusercontent.com" not in payload,
                f"{alternate} 过大或残留 GitHub Raw 依赖")
        content = payload.decode()
        require(content.splitlines().count(f"update-url = {root}{alternate}") == 1,
                f"{alternate} 自更新地址错误")
        if original == "enhanced-ad.conf":
            inline = "\n".join(with_policy(s, "REJECT") for s in active(files[BLOCK].decode()))
            content = content.replace(f"RULE-SET,{root}{BLOCK},REJECT", inline, 1)
        restored = content.replace(f"update-url = {root}{alternate}", f"update-url = {root}{original}")
        require(restored.replace(root, raw_root).encode() == files[original],
                f"{alternate} 与主线路规则或策略不一致")


def standalone(config, tables, root):
    """Inline each table in place. No rule downloads or auto-update URL remain."""
    out = ["# 离线快照 · 内嵌规则 · 本地导入后不会自动更新"]
    count = 0
    for s in config.splitlines():
        if s.startswith("update-url = "):
            continue
        if not s.startswith("RULE-SET,"):
            out.append(s)
            continue
        _, url, policy = s.split(",")
        require(url.startswith(root + "rules/"), "未知的远程依赖")
        path = url.removeprefix(root)
        out.append("# " + path)
        out.extend(with_policy(entry, policy) for entry in active(tables[path].decode()))
        count += 1
    require(count == 36, "未完整展开 36 张规则表")
    return ("\n".join(out) + "\n").encode()


def export_offline():
    root = Path(__file__).resolve().parent
    source, output = root / "dist", root / "local"
    manifest = json.loads((source / "manifest.json").read_bytes())
    data = {}
    for name, expected in manifest["sha256"].items():
        require(re.fullmatch(r"(?:rules/[\w-]+\.list|[\w-]+\.conf)", name), "文件名错误")
        data[name] = (source / name).read_bytes()
        require(digest(data[name]) == expected, f"文件校验失败 {name}")
    output.mkdir(exist_ok=True)
    for profile in PROFILES:
        result = standalone(data[profile].decode(), data, manifest["update_root"])
        target = output / profile.replace(".conf", "-offline.conf")
        target.write_bytes(result)
        print(target.name, len(result), "bytes")


if __name__ == "__main__":
    export_offline()
