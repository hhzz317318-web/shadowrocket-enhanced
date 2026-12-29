"""Alternate downloads and offline imports for the verified, published profiles."""
import json
from pathlib import Path
import re

from upstream import NAMES, active, check_table, digest, require

PROFILES = {"enhanced.conf": "cdn.conf", "enhanced-ad.conf": "cdn-ad.conf"}
BLOCK = "rules/AdBlock.list"
TABLES = tuple(f"rules/{name}.list" for name in NAMES) + (BLOCK,)
PUBLIC_FILES = (*PROFILES, *PROFILES.values(), *TABLES)


def check_cdn_root(root):
    match = root and re.fullmatch(
        r"https://cdn\.jsdelivr\.net/gh/([a-zA-Z0-9-]+)/([a-zA-Z0-9_.-]+)@([\w.-]+)/dist/", root)
    require(match and ".." not in root, "配置与规则必须使用 jsDelivr 仓库地址")
    return match.groups()


def read_distribution(folder):
    """Trust the local Git checkout, never a manifest fetched through a CDN."""
    manifest = (folder / "manifest.json").read_bytes()
    meta = json.loads(manifest)
    root = meta["update_root"]
    check_cdn_root(root)
    require(meta["cdn_root"] == root, "主配置与规则的发布地址不一致")
    require(set(meta["sha256"]) == set(PUBLIC_FILES), "发布清单缺少文件或包含未知文件")
    data = {"manifest.json": manifest}
    for path in PUBLIC_FILES:
        data[path] = (folder / path).read_bytes()
        require(digest(data[path]) == meta["sha256"][path], f"文件校验失败 {path}")
    check_alternates(data, root)
    return root, data


def backup_site(root, files):
    """Keep both profiles independent from the primary CDN, including updates."""
    owner, repo, _ = check_cdn_root(root)
    pages = f"https://{owner.lower()}.github.io/{repo}/"
    site = {name: files[name] for name in TABLES}
    for name in PROFILES.values():
        target = name.replace("cdn", "backup", 1)
        text = files[name].decode().replace(root, pages)
        text = text.replace(f"update-url = {pages}{name}", f"update-url = {pages}{target}")
        refs = [s.split(",")[1] for s in active(text) if s.startswith("RULE-SET,")]
        tables = (BLOCK, *TABLES[:-1]) if name == "cdn-ad.conf" else TABLES[:-1]
        require(refs == [pages + p for p in tables], f"{target} 规则集地址或顺序异常")
        require(text.splitlines().count(f"update-url = {pages}{target}") == 1
                and "jsdelivr.net" not in text and "raw.githubusercontent.com" not in text,
                f"{target} 存在错误的更新或下载地址")
        restored = text.replace(pages + target, pages + name).replace(pages, root)
        require(restored.encode() == files[name], f"{target} 分流策略发生变化")
        site[target] = text.encode()
    site["index.html"] = (Path(__file__).parent / "docs" / "backup.html").read_bytes()
    return pages, site


def with_policy(entry, policy):
    """Convert a RULE-SET entry to an inline rule without moving no-resolve."""
    if entry.endswith(",no-resolve"):
        return entry.removesuffix(",no-resolve") + f",{policy},no-resolve"
    return entry + "," + policy


def add_alternates(files, root, ads):
    block = "\n".join(s.replace(",REJECT", "", 1) for s in ads) + "\n"
    require(check_table("AdBlock", block) == len(ads), "广告表格式有误")
    files[BLOCK] = block.encode()
    for original, alternate in PROFILES.items():
        content = files[original].decode()
        content = content.replace(f"update-url = {root}{original}", f"update-url = {root}{alternate}")
        if original == "enhanced-ad.conf":
            content = content.replace("\n".join(ads), f"RULE-SET,{root}{BLOCK},REJECT", 1)
        files[alternate] = content.encode()
    check_alternates(files, root)


def check_alternates(files, root):
    """Restore the small CDN profiles to their inline source and compare exactly."""
    check_cdn_root(root)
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
        require(restored.encode() == files[original],
                f"{alternate} 与原配置规则或策略不一致")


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
    base, data = read_distribution(source)
    output.mkdir(exist_ok=True)
    for profile in PROFILES:
        result = standalone(data[profile].decode(), data, base)
        target = output / profile.replace(".conf", "-offline.conf")
        target.write_bytes(result)
        print(target.name, len(result), "bytes")


if __name__ == "__main__":
    export_offline()
