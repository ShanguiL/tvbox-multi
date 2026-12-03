#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
tvbox-multi 采集器 v5

流程：入口（多仓清单 + 直连单仓）
      -> 展开成「站点链接」级别
      -> 逐个站点请求验证（api 必须 200 且返回真实列表）
      -> 站点去重（接口根地址去重 + 列表内容相似度去重）
      -> 直播源 lives 逐个验证（必须是频道列表）+ 按频道集合去重 + 字段清洗
      -> 输出 影视仓 / 直播仓 / 全量仓 / 多仓入口 + 报告
"""
import argparse
import concurrent.futures as cf
import datetime
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

MIRROR = {
    "github_raw_to_jsdelivr": "https://cdn.jsdelivr.net/gh/",
    "fallback_proxies": ["https://gh-proxy.org/{raw}", "https://gh-proxy.com/{raw}"],
}

PROXY_JUNK = re.compile(
    r"^(?:https?://)?[\w.-]*(?:proxy|ghproxy|ghfast|ghmirror|llkk|gitee-proxy|giteemirror)[\w.-]*/https?://",
    re.I)

JS_GH = re.compile(r"https?://raw\.githubusercontent\.com/([^/\s]+/[^/\s]+)/(main|master|refs/heads/(?:main|master))/?(.+)")

LOCAL_JAR = re.compile(r"^(?:https?://)?[\w./-]*(?:\.jar|/spider/|/cat/|\.js|\.mjs)$", re.I)
EFFECTIVE_FIELDS = {"key", "name", "api", "type"}


def log(msg):
    print(msg, flush=True)


def encode_url(u):
    try:
        parts = urllib.parse.urlsplit(u)
        host = parts.netloc
        if any(ord(c) > 127 for c in host):
            host = host.encode("idna").decode()
        path = urllib.parse.quote(parts.path, safe="/%~*:@!$&'()+,;=")
        return urllib.parse.urlunsplit((parts.scheme, host, path, parts.query, parts.fragment))
    except Exception:
        return u


def strip_proxy(u):
    """去掉 gh-proxy 之类的错误包裹，保留协议，返回可直接请求的 URL。"""
    if not u:
        return ""
    t = urllib.parse.unquote(str(u).strip())
    prev = None
    while prev != t:
        prev = t
        t = PROXY_JUNK.sub("", t)
    return re.sub(r"^//+", "", t).strip()


def normalize_url(u):
    """比较用键：去协议、去 www、去 query、小写、去尾斜杠。"""
    t = strip_proxy(u).lower()
    t = re.sub(r"^https?://(www\.)?", "", t)
    return t.strip().rstrip("/")


def endpoint_root(u):
    """站点接口根地址：只保留 scheme://host+path，忽略 query，用于接口级去重。"""
    s = normalize_url(u)
    if not s.startswith("http"):
        return s
    return s


def jsdelivr_for(u):
    m = JS_GH.search(urllib.parse.unquote(str(u)))
    if not m:
        return ""
    return "%s%s/%s/%s" % (MIRROR["github_raw_to_jsdelivr"], m.group(1), m.group(3).replace("refs/heads/", ""), m.group(4))


def mirror_candidates(u):
    cands, raw = [], str(u).strip()
    m = JS_GH.search(urllib.parse.unquote(raw))
    if m:
        raw = "https://raw.githubusercontent.com/%s/%s/%s" % (m.group(1), m.group(2).replace("refs/heads/", ""), m.group(4))
    cands.append(encode_url(raw))
    js = jsdelivr_for(raw)
    if js:
        cands.append(js)
    for p in MIRROR.get("fallback_proxies", []):
        cands.append(p.replace("{raw}", urllib.parse.quote(raw, safe=":/?=&%")))
    return cands




class HTTPStatusError(Exception):
    def __init__(self, code):
        super().__init__("http%d" % code)
        self.code = code


def http_get(url, timeout=8, retries=1):
    """成功返回 (bytes, cost)；失败抛 HTTPStatusError 或其他异常。"""
    import time
    t0 = time.time()
    last = None
    for _ in range(retries + 1):
        try:
            req = urllib.request.Request(encode_url(url), headers={
                "User-Agent": UA, "Accept": "*/*", "Referer": url,
                "Accept-Language": "zh-CN,zh;q=0.9", "Connection": "close",
            })
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(), round(time.time() - t0, 2)
        except urllib.error.HTTPError as e:
            raise HTTPStatusError(e.code)
        except Exception as e:
            last = e
    raise last if last else RuntimeError("unreachable")
def parse_jsonc(raw):
    txt = raw.decode("utf-8-sig", "ignore")
    for cand in (txt, re.sub(r"(?m)^\s*//.*$", "", txt),
                 re.sub(r"(?m)^\s*//.*$", "", txt).replace("，", ",")
                 .replace("：", ":").replace("（", "(").replace("）", ")")):
        try:
            o = json.loads(cand)
            if isinstance(o, (dict, list)):
                return o
        except Exception:
            continue
    txt2 = re.sub(r",\s*([}\]])", r"\1", txt)
    for cand in (txt2, re.sub(r"(?m)^\s*//.*$", "", txt2)):
        try:
            o = json.loads(cand)
            if isinstance(o, (dict, list)):
                return o
        except Exception:
            continue
    raise ValueError("not json")


def is_effective_site(s):
    if not isinstance(s, dict):
        return False
    if not any(s.get(f) for f in EFFECTIVE_FIELDS):
        return False
    return "key" in s or "name" in s or "api" in s


def extract_sites(obj):
    if not isinstance(obj, dict):
        return []
    out = []
    for s in obj.get("sites") or []:
        if is_effective_site(s):
            s = dict(s)
            if not s.get("key"):
                s["key"] = hashlib.md5(str(s.get("api", "")).encode()).hexdigest()[:8]
            out.append(s)
    return out


def extract_multi(obj):
    """上游文件本身是不是多仓清单；返回 [(name, url)]。"""
    if not isinstance(obj, dict):
        return []
    out = []
    for arr in ("urls", "storeHouse", "sources"):
        items = obj.get(arr)
        if not isinstance(items, list):
            continue
        for it in items:
            if not isinstance(it, dict):
                continue
            name = str(it.get("name") or it.get("sourceName") or it.get("source") or "")
            url = str(it.get("url") or it.get("sourceUrl") or it.get("sourceUrl") or "")
            if url.startswith("http"):
                out.append((name, url))
    return out


def clean_name(s):
    s = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", s or "")
    s = re.sub(r"^(?:🚀|No\.?|No：|\d+[\.\s、]+)+", "", s)
    s = re.sub(r"(接口|专线|线路|仓库|多仓|本地仓库|\.js|\.json|\.txt)+$", "", s, flags=re.I).strip()
    return re.sub(r"^[\s\-_|/、:：]+|[\s\-_|/、:：]+$", "", s)[:28]

def clean_live_entry(e):
    """直播源字段清洗：只保留 App 能识别的字段，去掉本地代理/无效项。"""
    out = {}
    nm = clean_name(str(e.get("name") or "")) or hashlib.md5(str(e.get("url")).encode()).hexdigest()[:8]
    out["name"] = nm
    url = strip_proxy(str(e.get("url") or ""))
    if not url.startswith("http"):
        return None
    out["url"] = url
    out["type"] = 0
    for f in ("epg", "logo", "pic"):
        v = str(e.get(f) or "")
        v = strip_proxy(v)
        if v.startswith("http") and "127.0.0.1" not in v and "localhost" not in v:
            out[f] = v
    return out




def fetch_with_mirrors(url, timeout=8):
    last = ""
    for u in mirror_candidates(url):
        try:
            raw, cost = http_get(u, timeout=timeout, retries=1)
        except Exception as e:
            last = str(e) or type(e).__name__
            continue
        if len(raw) > 300:
            return raw, u
    raise RuntimeError("unreachable: %s" % last)


def probe_site(site, timeout):
    """验证站点：接口必须 200 且返回真实列表。返回 (info, 'ok') 或 (None, 原因)。"""
    api = strip_proxy(str(site.get("api") or ""))
    if not api or not api.startswith("http"):
        return None, "local-jar"
    if LOCAL_JAR.search(api):
        return None, "local-jar"
    url = api if ("?" in api) else api + "?ac=list"
    try:
        raw, cost = http_get(url, timeout=timeout, retries=1)
    except HTTPStatusError as e:
        return None, "http%d" % e.code
    except Exception as e:
        return None, type(e).__name__
    if len(raw) < 200:
        return None, "too-small"
    try:
        data = parse_jsonc(raw)
    except Exception:
        return None, "bad-json"
    lst = data.get("list") or data.get("data") or data.get("vodlist") if isinstance(data, dict) else data
    if isinstance(lst, dict):
        lst = lst.get("list") or lst.get("data")
    if not isinstance(lst, list) or not lst:
        return None, "empty-list"
    titles = [str(x.get("name") or x.get("title") or x.get("vod_name") or "")
              for x in lst[:25] if isinstance(x, dict)]
    return {"titles": [t for t in titles if t], "size": len(lst),
            "bytes": len(raw), "cost": cost}, "ok"
def probe_live(entry, timeout):
    """验证直播源：必须是频道列表且 >= 20 个频道。返回 (names, ok, err)。"""
    url = strip_proxy(str(entry.get("url") or ""))
    if not url.startswith("http"):
        return [], False, "not-http"
    try:
        raw, cost = http_get(url, timeout=timeout, retries=1)
    except HTTPStatusError as e:
        return [], False, "http%d" % e.code
    except Exception as e:
        return [], False, type(e).__name__
    if len(raw) < 100:
        return [], False, "too-small"
    body = raw.decode("utf-8", "ignore")
    names = []
    if "#EXTINF" in body:
        for line in body.splitlines():
            if not line.startswith("#EXTINF"):
                continue
            seg = line.split(",")
            nm = seg[-1].strip() if len(seg) > 1 else ""
            m = re.search(r'tvg-name="([^"]+)"', line)
            if m and m.group(1):
                nm = m.group(1)
            if nm:
                names.append(nm)
    else:
        try:
            obj = parse_jsonc(raw)
        except Exception:
            return [], False, "bad-json"
        arr = obj if isinstance(obj, list) else (
            obj.get("list") or obj.get("data") or obj.get("lives")
            if isinstance(obj, dict) else [])
        if isinstance(arr, list):
            for it in arr:
                if isinstance(it, dict):
                    nm = str(it.get("name") or it.get("title") or "")
                    if nm:
                        names.append(nm)
    return names, len(names) >= 20, ("too-few" if len(names) < 20 else "ok")


def jaccard(a, b):
    if not a or not b:
        return 0.0
    sa, sb = set(a), set(b)
    return len(sa & sb) / float(len(sa | sb))


def expand_entries(entries, args):
    """入口展开：多仓清单逐个打开 -> 站点 + 直播源全局去重收集。"""
    sites = OrderedDict()
    lives_raw = OrderedDict()
    for name, url in entries:
        try:
            obj = parse_jsonc(fetch_with_mirrors(url, timeout=args.timeout)[0])
        except Exception:
            continue
        targets = []
        if extract_multi(obj):
            for uname, uurl in extract_multi(obj):
                try:
                    sub = parse_jsonc(fetch_with_mirrors(uurl, timeout=args.timeout)[0])
                except Exception:
                    continue
                if isinstance(sub, dict) and isinstance(sub.get("lives"), list):
                    for l in sub["lives"]:
                        if isinstance(l, dict) and l.get("url"):
                            rl = strip_proxy(str(l["url"]))
                            k = normalize_url(rl)
                            if k:
                                l = dict(l); l["url"] = rl
                                lives_raw[k] = l
                targets.append(sub)
        else:
            if isinstance(obj, dict) and isinstance(obj.get("lives"), list):
                for l in obj["lives"]:
                    if isinstance(l, dict) and l.get("url"):
                        rl = strip_proxy(str(l["url"]))
                        k = normalize_url(rl)
                        if k:
                            l = dict(l); l["url"] = rl
                            lives_raw[k] = l
            targets.append(obj)
        for t in targets:
            for s in extract_sites(t):
                real = strip_proxy(str(s.get("api") or ""))
                key = normalize_url(real)
                if not key or key in sites:
                    continue
                s = dict(s)
                s["api"] = real
                sites[key] = s
    log("[collect] unique sites=%d lives=%d" % (len(sites), len(lives_raw)))
    return sites, lives_raw


def run(sites, lives_raw, args):
    probe_alive, probe_dead = phase_probe(sites, args)
    final, dup_root, dup_content = dedup_sites(probe_alive)
    lives, live_dead = phase_lives(lives_raw, args)
    counts = {"dup_root": dup_root, "dup_content": dup_content}
    log("[collect] alive=%d 接口重复=%d 内容重复=%d 收录=%d"
        % (len(probe_alive), dup_root, dup_content, len(final)))
    log("[collect] lives ok=%d dead=%s" % (len(lives), live_dead))
    write_outputs(args.out, sites, final, lives, probe_dead, live_dead, counts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=".")
    ap.add_argument("--config", default=None)
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--timeout", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--entries-limit", type=int, default=0)
    args = ap.parse_args()
    here = os.path.dirname(os.path.abspath(__file__))
    with open(args.config or os.path.join(here, "upstreams.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    global MIRROR
    if isinstance(cfg.get("mirror"), dict):
        MIRROR.update(cfg["mirror"])
    pr = cfg.get("probe", {}) or {}
    if pr.get("timeout"):
        args.timeout = int(pr["timeout"])
    if pr.get("workers"):
        args.workers = int(pr["workers"])
    entries = [(str(u.get("name") or ""), str(u.get("url") or "")) for u in cfg.get("upstreams", [])]
    entries += [(str(d.get("name") or ""), str(d.get("url") or "")) for d in cfg.get("directs", [])]
    if args.entries_limit:
        entries = entries[:args.entries_limit]
    log("[collect] entries=%d" % len(entries))
    sites, lives_raw = expand_entries(entries, args)
    if args.limit:
        sites = OrderedDict(list(sites.items())[:args.limit])
    run(sites, lives_raw, args)



def phase_probe(sites, args):
    """逐站点验证（分批防内存爆）。"""
    api_list = list(sites.items())
    info, dead = {}, {}
    BATCH = 200
    done = 0
    for i in range(0, len(api_list), BATCH):
        batch = api_list[i:i + BATCH]
        with cf.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            futs = {ex.submit(probe_site, s, args.timeout): a for a, s in batch}
            for fut in cf.as_completed(futs):
                a = futs[fut]
                try:
                    got, why = fut.result()
                except Exception as e:
                    got, why = None, type(e).__name__
                if got:
                    info[a] = got
                else:
                    dead[why] = dead.get(why, 0) + 1
                done += 1
        log("  probed %d/%d alive=%d" % (done, len(api_list), len(info)))
    return info, dead


def dedup_sites(info):
    """去重：接口根地址去重 -> 列表内容相似度去重。返回 (final, dup_root, dup_content)。"""
    by_root = OrderedDict()
    for a, got in sorted(info.items(), key=lambda kv: -len(kv[1]["titles"])):
        by_root.setdefault(endpoint_root(a), (a, got))
    dup_root = len(info) - len(by_root)
    final, kept_sig = [], []
    dup_content = 0
    for a, got in by_root.values():
        if got["titles"]:
            if any(jaccard(got["titles"], ks) >= 0.75 for ks in kept_sig):
                dup_content += 1
                continue
            kept_sig.append(got["titles"])
        final.append((a, got))
    return final, dup_root, dup_content


def phase_lives(lives_raw, args):
    """直播源验证 + 频道集合去重 + 字段清洗。"""
    ok_list, dead = [], {}
    for u, e in lives_raw.items():
        names, good, err = probe_live(e, args.timeout)
        if not good:
            dead[err] = dead.get(err, 0) + 1
            continue
        ent = clean_live_entry(e)
        if not ent:
            dead["bad-fields"] = dead.get("bad-fields", 0) + 1
            continue
        ent["_names"] = names
        ok_list.append(ent)
    ok_list.sort(key=lambda x: -len(x.get("_names") or []))
    uniq, sigs = [], []
    for ent in ok_list:
        if any(jaccard(ent["_names"], s) >= 0.6 for s in sigs):
            continue
        sigs.append(ent["_names"])
        uniq.append(ent)
    for ent in uniq:
        ent.pop("_names", None)
    return uniq, dead


def write_outputs(outdir, sites_map, final, lives, dead, live_dead, counts):
    os.makedirs(outdir, exist_ok=True)
    out_sites = []
    for api, got in final:
        s = dict(sites_map.get(api, {}))
        s.setdefault("type", 1)
        nm = s.get("name") or ""
        s["name"] = nm if len(nm) > 1 else (clean_name(str(s.get("key") or "")) or hashlib.md5(api.encode()).hexdigest()[:8])
        out_sites.append(s)
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    base = "https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/"
    video = {"name": "影视仓·%d站" % len(out_sites), "sites": out_sites}
    live = {"name": "直播仓·%d源" % len(lives), "lives": lives}
    full = {"name": "全量仓·%d站/%d直播源" % (len(out_sites), len(lives)), "sites": out_sites}
    if lives:
        full["lives"] = lives
    multi = {"urls": [
        {"name": "影视仓·%d站" % len(out_sites), "url": base + "tvbox-video.json"},
        {"name": "直播仓·%d源" % len(lives), "url": base + "tvbox-live.json"},
    ]}
    for fn, obj in (("tvbox-video.json", video), ("tvbox-live.json", live),
                   ("tvbox-all.json", full), ("tvbox-multi-repo.json", multi)):
        with open(os.path.join(outdir, fn), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    with open(os.path.join(outdir, "report.md"), "w", encoding="utf-8") as f:
        f.write("# tvbox-multi 报告\n\n- 更新：%s\n- 收录站点：%d（接口重复 %d / 内容重复 %d）\n"
               "- 直播源：%d（淘汰 %s）\n- 站点淘汰：%s\n\n## 收录站点\n\n" % (
                   now, len(out_sites), counts["dup_root"], counts["dup_content"],
                   len(lives), live_dead, dead))
        for s in out_sites:
            f.write("- %s → %s\n" % (s["name"], s["api"]))
    log("[done] wrote %d sites / %d lives -> %s" % (len(out_sites), len(lives), outdir))


if __name__ == "__main__":
    main()
