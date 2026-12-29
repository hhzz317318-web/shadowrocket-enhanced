"""Verify public downloads, repair stale jsDelivr files and stage the standby."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit

from delivery import PUBLIC_FILES, backup_site, check_cdn_root, read_distribution
from upstream import request_bytes, require

ROOT = Path(__file__).resolve().parent
SERVED = frozenset((*PUBLIC_FILES, "manifest.json"))
NETWORK_ERRORS = (OSError, HTTPException)
# Let the new branch tip propagate before the first purge. Allow four refresh
# windows over 16.5 minutes, with a final download after the last invalidation.
CDN_DELAYS = (15, 10, 35, 90, 180, 30, 120, 165, 30, 120, 165, 30)


class PurgeThrottled(ValueError):
    def __init__(self, retry_after):
        self.retry_after = retry_after
        super().__init__(f"jsDelivr 限流，{retry_after} 秒后才能再次请求刷新")


def compare(url, expected):
    """Return a reason and whether the response is evidence of a stale cache."""
    try:
        data = request_bytes(url, 8_000_000)
    except HTTPError as exc:
        return f"HTTP {exc.code}", exc.code == 404
    except NETWORK_ERRORS as exc:
        return str(exc), False
    except ValueError as exc:
        return str(exc), True
    if data != expected:
        return "内容与本次发布不符", True
    return None


def purge(root, path):
    """Request invalidation of one public file, never a whole repo or an arbitrary URL."""
    check_cdn_root(root)
    require(path in SERVED, "只允许刷新已知的发布文件")
    key = urlsplit(root + path).path
    reply = json.loads(request_bytes("https://purge.jsdelivr.net" + key, 64_000, timeout=12))
    item = reply.get("paths", {}).get(key, {})
    reset = item.get("throttlingReset")
    if item.get("throttled") is True and type(reset) is int and 0 < reset <= 86400:
        raise PurgeThrottled(reset)
    providers = item.get("providers", {})
    require(reply.get("status") == "finished" and item.get("throttled") is False
            and providers and all(v is True for v in providers.values()), "缓存刷新受限或尚未完成")


def check_site(root, files, *, repair=False, delays=(0, 5, 20)):
    """Re-read only failures. A purge acknowledgement alone never passes the check."""
    if repair:
        check_cdn_root(root)
        require(set(files) <= SERVED, "刷新列表包含未知文件")
    pending = list(files)
    next_purge = {}
    for attempt, delay in enumerate(delays, start=1):
        if delay:
            time.sleep(delay)
        with ThreadPoolExecutor(max_workers=5) as pool:
            results = pool.map(lambda p: compare(root + p, files[p]), pending)
            errors = {p: error for p, error in zip(pending, results) if error}
        if not errors:
            print(f"{root} 共 {len(files)} 个公开文件全部匹配", flush=True)
            return
        pending = list(errors)
        print(f"第 {attempt} 次校验，{len(pending)} 个文件待复核", flush=True)
        for path, (reason, _) in errors.items():
            print(f"  {path}  {reason}", flush=True)
        if attempt == len(delays):
            break
        if repair:
            # A timeout alone gives no reason to evict a potentially good copy.
            # Origin caches can take minutes to settle after a push.
            for path, (_, stale) in errors.items():
                if not stale or time.monotonic() < next_purge.get(path, -float("inf")):
                    continue
                next_purge[path] = time.monotonic() + 300
                try:
                    purge(root, path)
                    print(f"已请求刷新 {path}", flush=True)
                except PurgeThrottled as exc:
                    next_purge[path] = time.monotonic() + exc.retry_after + 1
                    print(f"{path} {exc}，期间继续校验下载内容。", flush=True)
                except (OSError, HTTPException, ValueError, AttributeError) as exc:
                    print(f"未确认刷新 {path}，稍后以下载结果为准。{exc}", flush=True)
    raise ValueError(f"{root} 校验失败 " + ", ".join(pending))


def rollback(commit, parent, branch):
    """Append a compensating commit only for this run's generated files."""
    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    require(all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in (commit, parent))
            and re.fullmatch(r"[\w.-]+", branch), "回退目标无效")
    ref = "refs/heads/" + branch
    require(git("rev-parse", "HEAD") == commit and git("rev-parse", "HEAD^") == parent
            and not git("status", "--porcelain", "--untracked-files=no"), "当前工作区不属于本次发布")
    changed = set(git("diff", "--no-renames", "--name-only", parent, commit).splitlines())
    require(changed and changed <= {"dist/" + p for p in SERVED}, "包含配置源或其他改动，停止回退")
    require(git("ls-remote", "--refs", "origin", ref).split() == [commit, ref],
            "远端已有新提交，停止回退")
    git("revert", "--no-edit", commit)
    require(git("rev-parse", "HEAD^{tree}") == git("rev-parse", parent + "^{tree}"),
            "回退内容未还原到上一次快照")
    git("push", "origin", "HEAD:" + ref)
    print("已还原发布前的配置和全部规则，保留提交记录")


def stage(folder, site):
    # The upload action gets a fresh directory with only the allowlisted public files.
    folder.mkdir(parents=True, exist_ok=False)
    for name, data in site.items():
        target = folder / name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("refresh", "stage", "pages", "health", "restore"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.action == "restore":
        rollback(os.environ["PUBLISHED"], os.environ["GITHUB_SHA"], os.environ["GITHUB_REF_NAME"])
    root, files = read_distribution(ROOT / "dist")
    owner, repo, branch = check_cdn_root(root)
    if "GITHUB_REPOSITORY" in os.environ:
        require(f"{owner}/{repo}" == os.environ["GITHUB_REPOSITORY"]
                and branch == os.environ["GITHUB_REF_NAME"], "仓库或发布分支不一致")
    if args.action in ("refresh", "restore"):
        check_site(root, files, repair=True, delays=CDN_DELAYS)
        return
    pages, site = backup_site(root, files)
    if args.action == "stage":
        require(args.output, "请提供独立的备用站点输出目录")
        stage(args.output, site)
        print(pages + "backup.conf", pages + "backup-ad.conf", sep="\n")
    elif args.action == "pages":
        check_site(pages, site, delays=(0, 10, 25, 60, 120, 180, 240))
    else:
        failures = []
        for url, bundle in [(root, files), (pages, site)]:
            try:
                check_site(url, bundle)
            except ValueError as exc:
                failures.append(str(exc))
        require(not failures, "\n".join(failures))


if __name__ == "__main__":
    main()
