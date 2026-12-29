"""Read a single upstream revision as data. Never extract or run upstream code."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from http.client import HTTPException
from io import BytesIO
from ipaddress import ip_network
import json
from pathlib import Path
import re
import time
from urllib.request import Request, urlopen
from zipfile import ZipFile

REPO = "johnnyliat/shadowrocket-lazy-dns-split"
# The upstream archive still contains Raw URLs. Only compare these strings.
RAW = f"https://raw.githubusercontent.com/{REPO}/main/rules/"
CDN_RULES = f"https://cdn.jsdelivr.net/gh/{REPO}@main/rules/"
NAMES = """AI YouTube Netflix Disney HBO Spotify Telegram PayPal Twitter Facebook Amazon
Sony Nintendo Epic SteamCN Steam Game GitHub Microsoft Google Apple BiliBili NetEaseMusic
Baidu DouBan WeChat Sina Zhihu XiaoHongShu DouYin TikTok Global China Lan SupplementA
SupplementP""".split()
DIRECT = set("""SteamCN Apple BiliBili NetEaseMusic Baidu DouBan WeChat Sina Zhihu
XiaoHongShu DouYin China Lan SupplementA""".split())
MINIMUM = {"Global": 20000, "China": 75000, "Apple": 900, "AI": 120,
           "Google": 500, "GitHub": 25, "Microsoft": 350}
IP_TYPES = {"IP-CIDR", "IP-CIDR6", "IP6-CIDR", "IP-ASN"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def active(text):
    return [s.strip() for s in text.splitlines()
            if s.strip() and not s.lstrip().startswith(("#", ";"))]


def request_bytes(url, limit, timeout=20):
    """One bounded HTTPS request. Callers choose their own retry schedule."""
    require(url.startswith("https://"), "只接受 HTTPS 下载")
    req = Request(url, headers={"User-Agent": "Shadowrocket-Enhanced-Sync/1"})
    with urlopen(req, timeout=timeout) as res:
        require(res.status == 200 and res.geturl().startswith("https://"), url)
        data = res.read(limit + 1)
        require(0 < len(data) <= limit, f"下载大小异常 {url}")
        return data


def download(url, limit):
    """Retry transient failures. Never disable certificate verification."""
    for delay in (1, 3, None):
        try:
            return request_bytes(url, limit, timeout=45)
        except (OSError, HTTPException, ValueError):
            if delay is None:
                raise
            time.sleep(delay)


def fetch():
    meta = json.loads(download(f"https://api.github.com/repos/{REPO}/commits/main", 2_000_000))
    rev = meta["sha"]
    require(re.fullmatch("[a-f0-9]{40}", rev), "无效的上游提交号")
    return rev, download(f"https://codeload.github.com/{REPO}/zip/{rev}", 12_000_000)


def check_ip(kind, value):
    if kind == "IP-ASN":
        require(value.isascii() and value.isdigit() and 0 < int(value) < 2**32, "ASN 格式异常")
    else:
        ip_network(value, strict=False)


def check_table(name, text):
    entries = active(text)
    require(len(entries) >= MINIMUM.get(name, 1), f"{name} 空表或大幅缩减")
    for line in entries:
        kind, _, value = line.partition(",")
        require(value and len(line) < 2048 and "\0" not in line, f"{name} 存在空值或异常行")
        if kind in IP_TYPES:
            address, _, flag = value.partition(",")
            require(flag == "no-resolve", f"{name} IP 规则缺少 no-resolve")
            check_ip(kind, address)
        elif kind == "URL-REGEX":
            # A quantifier like {0,61} may contain a comma. Do not execute regexes.
            require(value.startswith("^http") and "," not in re.sub(r"\{\d+,\d*\}", "", value),
                    f"{name} URL 规则异常")
        else:
            require(kind in {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-KEYWORD",
                             "DOMAIN-WILDCARD", "USER-AGENT"} and
                    re.fullmatch(r"[\w.%*?+:/-]+", value), f"{name} 存在未知规则 {kind}")
    return len(entries)


def read_ads(base, full):
    """Upstream ad config must differ from the base only by exact REJECT rules."""
    remaining, ads = [], []
    for s in active(full):
        fields = s.split(",")
        if len(fields) >= 3 and fields[2] == "REJECT":
            kind, value, _, *flags = fields
            if kind in {"DOMAIN", "DOMAIN-SUFFIX"}:
                require(not flags and re.fullmatch(r"[\w-]+(?:\.[\w-]+)+", value),
                        f"广告域名格式错误 {value}")
            else:
                require(kind in {"IP-CIDR", "IP-CIDR6"} and flags == ["no-resolve"],
                        "只接受带 no-resolve 的广告 IP 网段")
                check_ip(kind, value)
            ads.append(s)
        else:
            remaining.append(s)
    require(remaining == active(base), "上游两版除广告外存在差异")
    require(40000 <= len(ads) <= 150000, "广告规则数量异常")
    return list(dict.fromkeys(ads))


@dataclass
class Source:
    revision: str
    rules: dict[str, bytes]
    counts: dict[str, int]
    ads: list[str]


def read_snapshot(rev, archive):
    require(re.fullmatch("[a-f0-9]{40}", rev), "压缩包名称应为上游提交号")
    root = f"{REPO.split('/')[1]}-{rev}/"
    with ZipFile(BytesIO(archive)) as z:
        require(z.comment == rev.encode("ascii"), "GitHub ZIP 提交号不符")
        keys = Counter(z.namelist())

        def read(path):
            key = root + path
            require(keys[key] == 1 and z.getinfo(key).file_size <= 8_000_000,
                    f"上游文件缺失、重复或过大 {path}")
            return z.read(key)

        manifest = json.loads(read("manifest.json"))
        require(manifest["version"] == 1, "未知的 manifest 格式")

        def checked(path):
            section = "rules" if path.startswith("rules/") else "products"
            info = manifest[section][path.split("/")[-1]]
            data = read(path)
            require(digest(data) == info["sha256"] and len(data.splitlines()) == info["lines"],
                    f"上游清单校验失败 {path}")
            return data

        base = checked("lazy-dns.conf").decode()
        full = checked("lazy-dns-ad.conf").decode()
        refs = [s for s in active(base) if s.startswith("RULE-SET,")]
        expected = [f"RULE-SET,{RAW}{name}.list,{'DIRECT' if name in DIRECT else 'PROXY'}"
                    for name in NAMES]
        require(refs == expected, "上游规则集或策略顺序有改动，需复核")
        rules = {n: checked(f"rules/{n}.list") for n in NAMES}
        counts = {n: check_table(n, data.decode("utf-8")) for n, data in rules.items()}
        return Source(rev, rules, counts, read_ads(base, full))


def load_source(path: Path | None):
    if path:
        return read_snapshot(path.stem, path.read_bytes())
    return read_snapshot(*fetch())
