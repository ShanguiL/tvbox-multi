#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TVBox 多仓聚合采集器
- 拉取 upstream 多仓清单 -> 展开其中每一条子源
- 逐条探活（HTTP 200 + JSON/JSONC 可解析 + 统计 sites/api/lives）
- 按规范化 URL + 内容指纹双重去重
- 输出 tvbox-multi-repo.json / tvbox-full-configs.json / report.md / state.json

仅用标准库，可直接跑在 GitHub Actions ubuntu-latest。
用法: python3 collect.py [--out .]
"""
import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

UA = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/120 Safari/537.36 tvbox-multi/1.0"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


# ---------- 基础工具 ----------
def http_get(url, timeout=20, retries=2):
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA,
                "Accept": "*/*",
                "Accept-Language": "zh-CN,zh;q=0.9",
            })
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as resp:
                if resp.getcode() != 200:
                    raise urllib.error.HTTPError(url, resp.getcode(), "http", None, None)
                return resp.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.2 * (attempt + 1))
    raise last


def idna(url):
    """IDNA 编码主机名 + 对路径/查询做 UTF-8 percent-encoding。"""
    try:
        p = urllib.parse.urlsplit(url)
        if not p.hostname:
            return url
        host = p.hostname.encode("idna").decode()
        netloc = host + (":" + str(p.port) if p.port else "")
        path = urllib.parse.quote(p.path, safe="/%:@!$&'()*+,;=~-._")
        query = urllib.parse.quote(p.query, safe="/%:@!$&'()*+,;=~-._?")
        return urllib.parse.urlunsplit((p.scheme, netloc, path, query, p.fragment))
    except Exception:
        return url


def strip_jsonc(s):
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    s = "\n".join(line for line in s.split("\n") if not line.lstrip().startswith("#"))
    out, i, n = [], 0, len(s)
    instr, esc = False, False
    while i < n:
        c = s[i]
        if instr:
            out.append(c)
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                instr = False
            i += 1
            continue
        if c == '"':
            instr = True
            out.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n and s[i + 1] == "/":
            while i < n and s[i] != "\n":
                i += 1
            continue
        out.append(c)
        i += 1
    s = "".join(out)
    s = re.sub(r",(\s*[}\]])", r"\1", s)
    return s


def parse_json(raw):
    txt = raw.decode("utf-8-sig", "ignore")
    try:
        return json.loads(txt)
    except Exception:
        pass
    cleaned = strip_jsonc(txt)
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    # 容忍尾部多余内容：取第一个完整 JSON 对象
    for src in (txt, cleaned):
        dec = json.JSONDecoder()
        for start in range(0, min(len(src), 4096)):
            ch = src[start]
            if ch not in "{[":
                continue
            try:
                obj, _ = dec.raw_decode(src[start:])
                return obj
            except Exception:
                continue
    raise ValueError("not parseable JSON")


def norm_url(u):
    """规范化 URL 用于去重：去掉协议、代理前缀、www、统一尾部斜杠与查询。"""
    if not u:
        return ""
    s = u.strip()
    s = re.sub(r"^https?://(gh-proxy\.(org|com)|ghproxy\.[a-z]+)/", "", s)
    s = re.sub(r"^https?://(www\.)?", "", s)
    s = re.sub(r"^raw\.githubusercontent\.com/", "", s)
    s = re.sub(r"^github\.com/([^/]+/[^/]+)/raw/([^/]+)/", r"\1/\2/", s)
    s = s.split("#", 1)[0]
    s = s.rstrip("/")
    s = re.sub(r"\?.*$", "", s)
    return s.lower()


def mirror_of(url, mirror_cfg):
    """给 GitHub raw 链接生成 jsDelivr 镜像（稳定加速）。"""
    p = urllib.parse.urlsplit(url)
    if p.netloc.endswith("raw.githubusercontent.com"):
        path = p.path.lstrip("/")
        return mirror_cfg["github_raw_to_jsdelivr"] + path
    return url


def jsdelivr_for(url):
    p = urllib.parse.urlsplit(url)
    if p.netloc.endswith("raw.githubusercontent.com"):
        return "https://cdn.jsdelivr.net/gh/" + p.path.lstrip("/")
    if p.netloc.endswith("github.com") and "/raw/" in p.path:
        parts = p.path.split("/raw/")
        if len(parts) == 2:
            repo, branch_path = parts[0].lstrip("/"), parts[1]
            branch, _, rest = branch_path.partition("/")
            return f"https://cdn.jsdelivr.net/gh/{repo}@{branch}/{rest}"
    return ""


# ---------- 采集 ----------
def expand_candidates(url, mirror_cfg):
    """把一个链接展开成多个可尝试的直连/镜像候选。"""
    cands = [url]
    inners = []
    m = re.search(r"(https?://raw\.githubusercontent\.com/[^\s\"']+)", url)
    if m:
        inners.append(m.group(1))
    m2 = re.search(r"(https?://github\.com/[^/\s]+/[^/\s]+/raw/[^/\s]+/[^\s\"']+)", url)
    if m2:
        p = urllib.parse.urlsplit(m2.group(1))
        parts = p.path.split("/raw/")
        if len(parts) == 2:
            repo = parts[0].lstrip("/")
            branch, _, rest = parts[1].partition("/")
            inners.append(f"https://raw.githubusercontent.com/{repo}/{branch}/{rest}")
    for raw in inners:
        raw = raw.rstrip("),")
        if raw not in cands:
            cands.append(raw)
        js = jsdelivr_for(raw)
        if js and js not in cands:
            cands.append(js)
        # main <-> master 分支互换
        m3 = re.match(r"(https?://raw\.githubusercontent\.com/[^/]+/[^/]+)/(main|master)/(.+)$", raw)
        if m3:
            other = "master" if m3.group(2) == "main" else "main"
            alt = f"{m3.group(1)}/{other}/{m3.group(3)}"
            if alt not in cands:
                cands.append(alt)
                ajs = jsdelivr_for(alt)
                if ajs and ajs not in cands:
                    cands.append(ajs)
        for p in mirror_cfg.get("fallback_proxies", []):
            pc = p.replace("{raw}", raw)
            if pc not in cands:
                cands.append(pc)
    return cands


def fetch_with_mirrors(url, mirror_cfg, timeout=20, retries=2):
    """先直连，失败再走代理/镜像。返回 (raw, 最终URL)。"""
    cands = expand_candidates(url, mirror_cfg)
    last = None
    for c in cands:
        try:
            return http_get(idna(c), timeout=timeout, retries=retries), c
        except Exception as e:  # noqa: BLE001
            last = e
    raise last


def extract_entries(obj):
    """从多仓清单里取出子源条目。"""
    entries = []
    if not isinstance(obj, dict):
        return entries
    for it in obj.get("urls") or []:
        if isinstance(it, dict) and it.get("url"):
            entries.append({"name": (it.get("name") or "").strip(), "url": it["url"].strip(),
                            "from": "urls"})
    for it in obj.get("storeHouse") or []:
        if isinstance(it, dict) and (it.get("sourceUrl") or it.get("url")):
            entries.append({"name": (it.get("sourceName") or it.get("name") or "").strip(),
                            "url": (it.get("sourceUrl") or it.get("url")).strip(),
                            "from": "storeHouse"})
    return entries


def probe(entry, mirror_cfg, timeout, retries):
    res = dict(entry)
    res["ok"] = False
    res["kind"] = "unknown"
    res["sites"] = res["api"] = res["lives"] = 0
    res["error"] = ""
    try:
        raw, used = fetch_with_mirrors(entry["url"], mirror_cfg, timeout, retries)
        j = parse_json(raw)
        res["used_url"] = used
        # 还原成规范地址（优先原始 raw，便于后续镜像与分发）
        canon = ""
        for cand in (entry["url"], used):
            m = re.search(r"(https?://raw\.githubusercontent\.com/[^\s\"']+)", cand)
            if m:
                canon = m.group(1).rstrip("),")
                break
        res["canonical"] = canon or (used if "raw.githubusercontent.com" in used else entry["url"])
        res["bytes"] = len(raw)
        if isinstance(j, dict):
            sites = j.get("sites")
            api = j.get("api")
            lives = j.get("lives")
            res["sites"] = len(sites) if isinstance(sites, list) else 0
            res["api"] = len(api) if isinstance(api, list) else 0
            res["lives"] = len(lives) if isinstance(lives, list) else 0
            if j.get("urls") or j.get("storeHouse"):
                res["kind"] = "multi"
            elif res["sites"] or res["api"]:
                res["kind"] = "full"
            else:
                res["kind"] = "empty"
            names = []
            for s in (sites or [])[:200]:
                if isinstance(s, dict):
                    names.append(str(s.get("key") or s.get("name") or ""))
            res["fingerprint"] = hashlib.md5("|".join(sorted(names)).encode()).hexdigest()[:12]
            res["ok"] = res["kind"] in ("multi", "full")
        else:
            res["kind"] = "list"
            res["ok"] = False
    except Exception as e:  # noqa: BLE001
        res["error"] = f"{type(e).__name__}: {e}"[:160]
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--config", default=None)
    args = ap.parse_args()
    out = args.out
    cfg_path = args.config or os.path.join(out, "upstreams.json")
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    mirror_cfg = cfg.get("mirror", {})
    pcfg = cfg.get("probe", {})
    timeout = int(pcfg.get("timeout", 20))
    workers = int(pcfg.get("workers", 12))
    retries = int(pcfg.get("retries", 2))

    # 1. 拉上游
    upstreams = []
    for up in cfg.get("upstreams", []):
        rec = dict(up)
        try:
            raw, used = fetch_with_mirrors(up["url"], mirror_cfg, timeout, retries)
            obj = parse_json(raw)
            rec["entries"] = extract_entries(obj)
            rec["ok"] = True
            rec["used_url"] = used
            rec["bytes"] = len(raw)
        except Exception as e:  # noqa: BLE001
            rec["entries"] = []
            rec["ok"] = False
            rec["error"] = f"{type(e).__name__}: {e}"[:160]
        upstreams.append(rec)
        print(f"[upstream] {up['name']}: ok={rec['ok']} entries={len(rec['entries'])}")

    # 2. 汇总子源（上游多仓展开 + 直连单仓）
    cands = []
    seen_src = set()
    for up in upstreams:
        for e in up["entries"]:
            key = norm_url(e["url"])
            if not key or key in seen_src:
                continue
            seen_src.add(key)
            e["from_upstream"] = up["name"]
            cands.append(e)
    for d in cfg.get("directs", []):
        url = (d.get("url") or "").strip()
        key = norm_url(url)
        if not key or key in seen_src:
            continue
        seen_src.add(key)
        cands.append({"name": d.get("name", ""), "url": url, "from": "direct",
                      "from_upstream": d.get("from", "直连单仓")})
    print(f"[candidates] {len(cands)}")

    # 3. 探活
    results = []
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(probe, c, mirror_cfg, timeout, retries): c for c in cands}
        for i, f in enumerate(cf.as_completed(futs), 1):
            r = f.result()
            results.append(r)
            if i % 10 == 0:
                print(f"  probed {i}/{len(cands)}")

    # 4. 只保留「可用的单仓」，并按 URL + 内容指纹去重
    min_sites = int(pcfg.get("min_sites", 5))
    seen_url, seen_fp = set(), set()
    uniq = []
    for r in sorted(results, key=lambda x: (not x["ok"], -(x.get("sites", 0) + x.get("api", 0)))):
        if not r["ok"] or r["kind"] != "full" or r.get("sites", 0) < min_sites:
            continue
        nu = norm_url(r["url"])
        fp = r.get("fingerprint", "")
        dup_reason = ""
        if nu in seen_url:
            dup_reason = "url"
        elif fp and fp in seen_fp:
            dup_reason = "content"
        if dup_reason:
            r["duplicate_of"] = dup_reason
            continue
        seen_url.add(nu)
        if fp:
            seen_fp.add(fp)
        r["mirror_url"] = mirror_of(r["url"], mirror_cfg)
        r["jsdelivr_url"] = jsdelivr_for(r["url"])
        uniq.append(r)

    # 5. 输出：本仓库即一个多仓，仓内每条都是本轮验证过的单仓
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    multi_out = {"urls": []}
    for r in uniq:
        base = r["name"] or r.get("from_upstream", "源")
        out_url = r.get("canonical") or r["url"]
        multi_out["urls"].append({"name": f"{base}｜{r['sites']}站", "url": out_url})
    # 优选镜像：GitHub raw 换成 jsDelivr（更稳）
    for item in multi_out["urls"]:
        js = jsdelivr_for(item["url"])
        if js:
            item["url_mirror"] = js

    full_list = [{
        "name": r["name"],
        "url": r["url"],
        "mirror_url": r.get("mirror_url", ""),
        "jsdelivr_url": r.get("jsdelivr_url", ""),
        "sites": r.get("sites", 0),
        "lives": r.get("lives", 0),
        "from": r.get("from_upstream", ""),
    } for r in uniq]
    multi_list = [{
        "name": r["name"],
        "url": r["url"],
        "from": r.get("from_upstream", ""),
        "sub": r.get("api", 0),
        "is_upstream_list": True,
    } for r in results if r["ok"] and r["kind"] == "multi"]

    with open(os.path.join(out, "tvbox-multi-repo.json"), "w", encoding="utf-8") as f:
        json.dump(multi_out, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out, "tvbox-full-configs.json"), "w", encoding="utf-8") as f:
        json.dump({"generated": now, "full": full_list, "multi": multi_list},
                  f, ensure_ascii=False, indent=2)
    state = {
        "generated": now,
        "upstreams": [{k: v for k, v in u.items() if k != "entries"} | {"count": len(u["entries"])} for u in upstreams],
        "candidates": len(cands),
        "alive": len(uniq),
        "dead": len([r for r in results if not r["ok"]]),
        "duplicates_removed": len([r for r in results if r.get("duplicate_of")]),
        "results": results,
    }
    with open(os.path.join(out, "state.json"), "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

    lines = [
        "# TVBox 多仓聚合报告",
        "",
        f"- 更新时间：{now}",
        f"- 上游清单：{len(upstreams)} 个（可用 {len([u for u in upstreams if u['ok']])}）",
        f"- 采集子源：{len(cands)} 条 → 去重后可用 {len(uniq)} 条（重复剔除 {state['duplicates_removed']}，失效 {state['dead']}）",
        "",
        "## 上游状态",
        "",
        "| 上游 | 状态 | 子源数 | 备注 |",
        "|---|---|---|---|",
    ]
    for u in upstreams:
        lines.append(f"| {u['name']} | {'✅' if u['ok'] else '❌'} | {len(u['entries'])} | {u.get('error','')} |")
    lines += ["", "## 可用源（已去重）", "", "| 名称 | 类型 | sites | lives | 来源 | 链接 |", "|---|---|---|---|---|---|"]
    for r in sorted(uniq, key=lambda x: -(x.get("sites", 0) + x.get("api", 0))):
        lines.append(f"| {r['name'] or '-'} | {r['kind']} | {r.get('sites',0)} | {r.get('lives',0)} | {r.get('from_upstream','')} | {r['url']} |")
    lines += ["", "## 失效源", "", "| 名称 | 链接 | 错误 |", "|---|---|---|"]
    for r in results:
        if not r["ok"]:
            lines.append(f"| {r['name'] or '-'} | {r['url']} | {r.get('error','')} |")
    lines += ["",
              "## 订阅入口",
              "",
              "- 多仓聚合（影视仓/FongMi `urls` 格式）：",
              "  - https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-multi-repo.json",
              "  - https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-multi-repo.json",
              "- 单仓完整配置列表：`tvbox-full-configs.json`",
              "- 每周由 GitHub Actions（周一 03:00 UTC）自动重采并提交。",
              ""]
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"[done] upstream={len(upstreams)} candidates={len(cands)} alive={len(uniq)} dead={state['dead']} dup={state['duplicates_removed']}")


if __name__ == "__main__":
    sys.exit(main())
