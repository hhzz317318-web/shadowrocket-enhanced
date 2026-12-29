"""Build two client profiles from an audited Shadowrocket rule snapshot."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import tomllib
from uuid import uuid4

import upstream as up
from delivery import PROFILES, add_alternates
from upstream import require
from verify import verify

ROOT = Path(__file__).resolve().parent
BEIJING = timezone(timedelta(hours=8))
FILES = tuple(PROFILES)
POLICIES = {
    "AI": "AI服务", "YouTube": "YouTube", "Netflix": "Netflix",
    "Disney": "海外影音", "HBO": "海外影音", "Spotify": "海外影音",
    "Telegram": "Telegram", "PayPal": "PROXY", "TikTok": "TikTok",
    "GitHub": "开发平台", "Microsoft": "微软服务", "Google": "谷歌服务",
    "Sony": "游戏平台", "Nintendo": "游戏平台", "Epic": "游戏平台",
    "Steam": "游戏平台", "Game": "游戏平台",
}
TEST_URL = "https://www.gstatic.com/generate_204"
PICKED_FALLBACK = "自选故障转移"


def groups(profile):
    probe = profile["probe"]
    interval, timeout, tolerance = (probe[k] for k in ("interval", "timeout", "tolerance"))
    require(60 <= interval <= 86400 and 1 <= timeout <= 30 and 0 <= tolerance <= 2000,
            "测速参数超出范围")
    exclude = probe["exclude"]
    regions = profile["regions"]
    result = []

    def add_pool(name, kind, include="", *, name_pattern=".+"):
        regex = f"(?i)^(?!.*(?:{exclude}))"
        if include:
            regex += f"(?=.*(?:{include}))"
        regex += name_pattern + "$"
        require(not any(x in regex for x in (",", "\n", "\r", "#")), "筛选表达式包含非法分隔符")
        re.compile(regex)
        options = [kind]
        if kind != "select":
            options.extend([f"url={TEST_URL}", f"interval={interval}", f"timeout={timeout}"])
            if kind == "url-test":
                options.append(f"tolerance={tolerance}")
        options.append("policy-regex-filter=" + regex)
        result.append(name + " = " + ",".join(options))

    add_pool("自动优选", "url-test")
    add_pool("故障转移", "fallback")
    add_pool("AI固定", "select")
    for name, regex in regions.items():
        add_pool(name, "select" if name.endswith("手选") else "url-test", regex)
    # Only tagged local remarks belong here. Never append a global fallback.
    add_pool(PICKED_FALLBACK, "fallback", name_pattern=r"SRFB-\S.*")
    for name, selected in profile["defaults"].items():
        choices = ["PROXY", "故障转移", "自动优选", *regions]
        if name != "通用代理":
            choices.append("通用代理")
        if name == "AI服务":
            choices.insert(1, "AI固定")
        if name in ("微软服务", "OneDrive", "游戏平台"):
            choices.append("DIRECT")
        if name == "OneDrive":
            choices.append("微软服务")
        choices.append(PICKED_FALLBACK)
        require(selected in choices, f"{name} 的默认策略不可用")
        choices.remove(selected)
        result.append(f"{name} = select,{selected}," + ",".join(choices)
                      + f",policy-select-name={selected}")
    return result


def public_root(repo, branch):
    if not repo:
        return None
    require(re.fullmatch(r"[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+", repo)
            and repo.lower() != up.REPO.lower() and ".." not in repo, "发布仓库名称无效")
    require(re.fullmatch(r"[\w.-]+", branch) and ".." not in branch, "请使用单段默认分支名")
    return f"https://cdn.jsdelivr.net/gh/{repo}@{branch}/dist/"


def routing(profile, source, base_url):
    allow = profile["exceptions"]["allow"]
    regular = profile["exceptions"]["routes"]
    bank = up.active((ROOT / "bank-direct.list").read_text(encoding="utf-8"))
    seen = set()
    for line in [*bank, *allow, *regular]:
        require(re.fullmatch(r"DOMAIN(?:-SUFFIX)?,[\w.-]+,[\w-]+", line), "本地规则格式错误")
        key = line.split(",")[1].lower()
        require(key not in seen, f"存在重复本地规则 {key}")
        seen.add(key)
    # Drop exactly those suffix rules covered by an explicit suffix exception.
    allowed = {s.split(",")[1] for s in allow if s.startswith("DOMAIN-SUFFIX,")}
    ads = [s for s in source.ads if s.split(",")[1] not in allowed]
    head = ["[Rule]", "# 账户与登录例外", *allow, "# 汇丰及 PayMe 专用域名", *bank]
    tail = ["# 国内服务修正和个人云盘", *regular, "# 保持上游 36 张规则表的相对顺序"]
    rule_root = base_url + "rules/" if base_url else up.CDN_RULES
    for name in up.NAMES:
        action = "DIRECT" if name in up.DIRECT else POLICIES.get(name, "通用代理")
        tail.append(f"RULE-SET,{rule_root}{name}.list,{action}")
    tail += ["# 仅此处对未命中域名触发 IP 判断", "GEOIP,CN,DIRECT",
             "FINAL,通用代理,force-remote-dns", "", "[Host]", "localhost = 127.0.0.1"]
    return head, ads, tail


def generate(source, base_url, *, synced_at=None):
    # Sample the clock once per build. Replaying a manifest can reuse its timestamp.
    synced_at = synced_at or datetime.now(BEIJING)
    require(synced_at.utcoffset() is not None, "同步时间必须包含时区")
    synced_at = synced_at.astimezone(BEIJING).replace(microsecond=0)
    rule_count = sum(source.counts.values())
    profile = tomllib.loads((ROOT / "profile.toml").read_text(encoding="utf-8"))
    common = (ROOT / "general.conf.in").read_text(encoding="utf-8").rstrip()
    pools = groups(profile)
    head, ads, tail = routing(profile, source, base_url)
    files = {}
    for i, name in enumerate(FILES):
        header = ["# 小火箭增强版 · " + ("去广告版" if i else "基础版"),
                  f"# 更新时间  {synced_at:%Y-%m-%d %H:%M:%S}（北京时间）",
                  f"# 规则版本  {source.revision[:12]}",
                  f"# 分流规则  {rule_count} 条（{len(source.counts)} 张表）",
                  "# 广告拦截  " + (f"{len(ads)} 条" if i else "0 条（未启用）"),
                  "", f"# Shadowrocket Enhanced · 规则来自 {up.REPO}",
                  "# Johnshall / LOWERTOP / SynlenceLab / v2fly / ACL4SSR / GFWList / DuskWander87",
                  "# 不含节点。全局路由请选择「配置」。AI服务默认跟随首页，可指定 AI固定。",
                  "# 自动生成。请在源仓库的 profile.toml 中维护自定义规则。", "", common]
        if base_url:
            header.append(f"update-url = {base_url}{name}")
        extra = [f"# 域名及 IP 拦截共 {len(ads)} 条", *ads] if i else []
        text = "\n".join([*header, "", "[Proxy Group]", *pools, "", *head, *extra, *tail, ""])
        files[name] = text.encode()
    if base_url:
        files.update({f"rules/{n}.list": data for n, data in source.rules.items()})
    checks = verify(files, source.rules, base_url)
    if base_url:
        add_alternates(files, base_url, ads)
    info = {"upstream": up.REPO, "revision": source.revision,
            "synced_at": synced_at.isoformat(), "routing_rule_count": rule_count,
            "update_root": base_url, "cdn_root": base_url, "rule_counts": source.counts,
            "source_rejects": len(source.ads), "checks": checks,
            "sha256": {p: up.digest(data) for p, data in files.items()}}
    files["manifest.json"] = (json.dumps(info, ensure_ascii=False, indent=2,
                                          sort_keys=True) + "\n").encode()
    return files


def publish(files, output):
    """Finish validating and staging every file before replacing any live file."""
    # Stage next to the destination so new files inherit the project ACL on Windows.
    staged = {}
    try:
        for key, content in files.items():
            path = output / key
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
            with temp.open("xb") as handle:
                staged[path] = temp
                handle.write(content)
        for path, temp in staged.items():
            temp.replace(path)
    finally:
        for temp in staged.values():
            temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="离线构建使用的 GitHub <完整提交号>.zip")
    parser.add_argument("--repo", help="公开托管仓库 owner/repo，省略时使用上游在线规则")
    parser.add_argument("--branch", default="main")
    args = parser.parse_args()
    base_url = public_root(args.repo, args.branch)
    source = up.load_source(args.archive)
    files = generate(source, base_url)
    output = ROOT / ("dist" if base_url else "local")
    publish(files, output)
    print("上游提交", source.revision)
    print("检查通过", json.loads(files["manifest.json"])["checks"])
    for name in FILES:
        print((base_url or "local/") + name)
        if base_url:
            print(base_url + PROFILES[name])


if __name__ == "__main__":
    main()
