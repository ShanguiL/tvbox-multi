#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自动发现新的上游多仓 / 优质单仓，合并进 upstreams.json。

数据来源：GitHub Code Search API（需要 GITHUB_TOKEN）。只做"发现 + 初筛"：
- 解析出 urls/storeHouse 且条目 >= 3  -> 记为上游多仓
- 有 sites 且 sites >= 20             -> 记为直连单仓
去重按规范化 URL，已有条目一律不重复添加；总数设上限，避免无限膨胀。
"""
import json, os, re, sys, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
TOKEN = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
sys.path.insert(0, ROOT)
from collect import fetch_with_mirrors, parse_json, extract_entries, norm_url  # noqa: E402

CFG_PATH = os.path.join(ROOT, "upstreams.json")
MIRROR = {"github_raw_to_jsdelivr": "https://cdn.jsdelivr.net/gh/",
          "fallback_proxies": ["https://gh-proxy.org/{raw}", "https://gh-proxy.com/{raw}"]}

QUERIES = [
    '"storeHouse" "sourceUrl" extension:json',
    '"urls" "sourceName" extension:json',
    'filename:多仓 extension:json',
    'filename:duocang extension:json',
    'filename:仓库 extension:json tvbox',
    'tvbox 多仓 extension:json',
]
MAX_UPSTREAMS = 120
MAX_DIRECTS = 60


def gh(path):
    req = urllib.request.Request("https://api.github.com" + path, headers={
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "tvbox-multi-discover",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def search_code(q, per_page=30):
    qq = urllib.parse.quote(q)
    try:
        return gh(f"/search/code?q={qq}&per_page={per_page}&sort=indexed").get("items", [])
    except Exception as e:  # noqa: BLE001
        print(f"[warn] search failed: {q}: {type(e).__name__}")
        return []


def looks_like_tvbox(obj, path, size):
    """严格判定是不是 TVBox 配置：够大、非 i18n、sites 条目带 key/api/type。"""
    if size < 500 or "i18n" in path or "/locale" in path:
        return False
    sites = obj.get("sites")
    if not isinstance(sites, list) or len(sites) < 20:
        return False
    good = 0
    for s in sites[:80]:
        if not isinstance(s, dict):
            continue
        if (s.get("key") or s.get("name")) and (s.get("api") or s.get("type") is not None):
            good += 1
    return good >= 15


def raw_variants(repo, path):
    p = urllib.parse.quote(path, safe="/")
    return [f"https://raw.githubusercontent.com/{repo}/{br}/{p}" for br in ("main", "master")]


def main():
    if not TOKEN:
        print("no GITHUB_TOKEN, skip discovery")
        return 0
    cfg = json.load(open(CFG_PATH, encoding="utf-8"))
    known = {norm_url(u["url"]) for u in cfg.get("upstreams", [])}
    known |= {norm_url(d["url"]) for d in cfg.get("directs", [])}

    seen, found_up, found_dir = set(), [], []
    for q in QUERIES:
        for it in search_code(q):
            repo, path = it.get("repository", {}).get("full_name"), it.get("path", "")
            key = f"{repo}/{path}"
            if not repo or not path or key in seen:
                continue
            seen.add(key)
            if len(known) + len(found_up) + len(found_dir) >= MAX_UPSTREAMS + MAX_DIRECTS:
                break
            for u in raw_variants(repo, path):
                if norm_url(u) in known:
                    break
                try:
                    raw, used = fetch_with_mirrors(u, MIRROR, timeout=12, retries=0)
                    obj = parse_json(raw)
                except Exception:
                    continue
                ents = extract_entries(obj)
                if len(ents) >= 3:
                    found_up.append({"name": f"{repo.split('/')[0]}/{path.split('/')[-1]}",
                                     "url": u, "_entries": len(ents)})
                    known.add(norm_url(u))
                elif isinstance(obj, dict) and looks_like_tvbox(obj, path, len(raw)):
                    found_dir.append({"name": repo.split("/")[0] + "/" + path.split("/")[-1],
                                      "url": u, "_sites": len(obj["sites"])})
                    known.add(norm_url(u))
                break

    added = 0
    if found_up and len(cfg["upstreams"]) < MAX_UPSTREAMS:
        room = MAX_UPSTREAMS - len(cfg["upstreams"])
        for u in found_up[:room]:
            u.pop("_entries", None)
            cfg["upstreams"].append(u)
            added += 1
    if found_dir and len(cfg.get("directs", [])) < MAX_DIRECTS:
        room = MAX_DIRECTS - len(cfg.get("directs", []))
        for d in found_dir[:room]:
            d.pop("_sites", None)
            cfg.setdefault("directs", []).append(d)
            added += 1

    if added:
        json.dump(cfg, open(CFG_PATH, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print(f"[discover] added {added}: upstreams={len(cfg['upstreams'])} directs={len(cfg.get('directs', []))}")
        for u in found_up[:added]:
            print("  + up  ", u["name"], u["url"][:80])
        for d in found_dir[:added]:
            print("  + dir ", d["name"], d["url"][:80])
    else:
        print("[discover] no new sources")
    return added


if __name__ == "__main__":
    sys.exit(0 if main() >= 0 else 1)