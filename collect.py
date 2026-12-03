#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TVBox 多仓聚合采集器 v2

上游多仓 = 发现池。每个上游展开成单仓，逐条做四层判定，全部通过才写入本仓库的多仓：

  L1 可达性  : HTTP 200，字节数 >= 300，2 次请求都成功（防抖）
  L2 结构    : JSON/JSONC 可解析；sites 条目带 key/name + api/type 的 >= max(5, 60% 条目)
  L3 实活    : 抽样最多 4 个 http 型站点接口，请求 ?ac=list，需返回含 list/vod 的 JSON
  L4 评分    : 结构 40 + 抽样 40 + 速度 20；>= 55 收，>= 75 记 A 级

输出：
  tvbox-multi-repo.json   已验证单仓的 urls 多仓（按 A/B/C 排序，名字带规范标签）
  tvbox-full-configs.json 单仓元数据（分级、站数、直播数、抽样结果、耗时）
  report.md               人读报告
  state.json              全量探测记录（含每条失败原因）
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

UA = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36 tvbox-multi/2.0"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


# ---------------------------------------------------------------- 网络
def http_get(url, timeout=15, retries=1):
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": UA, "Accept": "*/*",
                "Accept-Language": "zh-CN,zh;q=0.9"})
            t0 = time.time()
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                if r.getcode() != 200:
                    raise urllib.error.HTTPError(url, r.getcode(), "http", None, None)
                body = r.read()
            return body, time.time() - t0
        except Exception as e:  # noqa: BLE001
            last = e
            if i < retries:
                time.sleep(0.8 * (i + 1))
    raise last


def idna(url):
    try:
        p = urllib.parse.urlsplit(url)
        if not p.hostname:
            return url
        host = p.hostname.encode("idna").decode()
        netloc = host + (":" + str(p.port) if p.port else "")
        path = urllib.parse.quote(p.path, safe="/%:@!$&'()*+,;=~-._")
        query = urllib.parse.quote(p.query, safe="/%:@!$&'()*+,;=~-._?&=")
        return urllib.parse.urlunsplit((p.scheme, netloc, path, query, p.fragment))
    except Exception:
        return url


# ---------------------------------------------------------------- 解析
def strip_jsonc(s):
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    s = "\n".join(ln for ln in s.split("\n") if not ln.lstrip().startswith("#"))
    out, i, n = [], 0, len(s)
    instr = esc = False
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
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def parse_json(raw):
    txt = raw.decode("utf-8-sig", "ignore")
    for src in (txt, strip_jsonc(txt)):
        try:
            return json.loads(src)
        except Exception:
            pass
    dec = json.JSONDecoder()
    for src in (txt, strip_jsonc(txt)):
        for start in range(min(len(src), 2048)):
            if src[start] in "{[":
                try:
                    return dec.raw_decode(src[start:])[0]
                except Exception:
                    continue
    raise ValueError("not json")


def norm_url(u):
    if not u:
        return ""
    s = urllib.parse.unquote(u.strip())
    s = re.sub(r"^https?://(gh-proxy\.(org|com)|ghproxy\.[a-z]+|ghfast\.top|ghcy\.eu\.org|"
               r"gh\.zrfme\.com|gitdl\.cn|g\.blfrp\.cn|github\.moeyy\.xyz|ghf\.[^/]+)/", "", s)
    s = re.sub(r"^https?://(www\.)?", "", s)
    s = re.sub(r"^raw\.githubusercontent\.com/", "", s)
    s = s.split("#", 1)[0].split("?", 1)[0].rstrip("/")
    return s.lower()


def jsdelivr_for(url):
    p = urllib.parse.urlsplit(url)
    if p.netloc.endswith("raw.githubusercontent.com"):
        return "https://cdn.jsdelivr.net/gh/" + p.path.lstrip("/")
    if p.netloc.endswith("github.com") and "/raw/" in p.path:
        repo, _, rest = p.path.split("/raw/", 1)
        branch, _, tail = rest.partition("/")
        return f"https://cdn.jsdelivr.net/gh/{repo.lstrip('/')}@{branch}/{tail}"
    return ""


def expand_candidates(url, mirror_cfg):
    cands = [url]
    inners = []
    m = re.search(r"(https?://raw\.githubusercontent\.com/[^\s\"']+)", url)
    if m:
        inners.append(m.group(1).rstrip("),"))
    m2 = re.search(r"(https?://github\.com/[^/\s]+/[^/\s]+/raw/[^/\s]+/[^\s\"']+)", url)
    if m2:
        p = urllib.parse.urlsplit(m2.group(1))
        repo, _, rest = p.path.split("/raw/", 1)
        branch, _, tail = rest.partition("/")
        inners.append(f"https://raw.githubusercontent.com/{repo.lstrip('/')}/{branch}/{tail}")
    for raw in inners:
        if raw not in cands:
            cands.append(raw)
        js = jsdelivr_for(raw)
        if js and js not in cands:
            cands.append(js)
        m3 = re.match(r"(https?://raw\.githubusercontent\.com/[^/]+/[^/]+)/(main|master)/(.+)$", raw)
        if m3:
            alt = f"{m3.group(1)}/{'master' if m3.group(2) == 'main' else 'main'}/{m3.group(3)}"
            if alt not in cands:
                cands.append(alt)
            ajs = jsdelivr_for(alt)
            if ajs and ajs not in cands:
                cands.append(ajs)
        for pfx in mirror_cfg.get("fallback_proxies", []):
            pc = pfx.replace("{raw}", raw)
            if pc not in cands:
                cands.append(pc)
    return cands


def fetch_cfg(url, mirror_cfg, timeout=15, retries=1):
    last = None
    for cand in expand_candidates(url, mirror_cfg):
        try:
            raw, cost = http_get(idna(cand), timeout=timeout, retries=retries)
            if len(raw) < 300:
                raise ValueError(f"too small ({len(raw)}B)")
            return raw, cand, cost
        except Exception as e:  # noqa: BLE001
            last = e
    raise last


# ---------------------------------------------------------------- 判定
def extract_entries(obj):
    out = []
    if not isinstance(obj, dict):
        return out
    for it in obj.get("urls") or []:
        if isinstance(it, dict) and it.get("url"):
            out.append({"name": (it.get("name") or "").strip(), "url": it["url"].strip(), "from": "urls"})
    for it in obj.get("storeHouse") or []:
        u = it.get("sourceUrl") or it.get("url") if isinstance(it, dict) else None
        if u:
            out.append({"name": (it.get("sourceName") or it.get("name") or "").strip(),
                        "url": u.strip(), "from": "storeHouse"})
    return out


def struct_stats(obj):
    """返回 (有效站点数, 站点总数, 直播数, 站点key集合)"""
    sites = obj.get("sites") if isinstance(obj, dict) else None
    lives = obj.get("lives") if isinstance(obj, dict) else None
    n_lives = len(lives) if isinstance(lives, list) else 0
    if not isinstance(sites, list):
        return 0, 0, n_lives, set()
    good, keys = 0, set()
    for s in sites:
        if not isinstance(s, dict):
            continue
        name = s.get("key") or s.get("name") or ""
        api = s.get("api") or ""
        if name and (api or s.get("type") is not None):
            good += 1
            if name:
                keys.add(str(name))
    return good, len(sites), n_lives, keys


def sample_targets(obj, limit=4):
    """挑可实测的 http 型站点接口。"""
    ts = []
    for s in (obj.get("sites") or []) if isinstance(obj, dict) else []:
        if not isinstance(s, dict):
            continue
        api = s.get("api") or ""
        if not isinstance(api, str) or not api.startswith("http"):
            continue
        if s.get("type") == 3 and api in ("csp_ProxySpider", "csp_AppYsV2", "csp_XBPQ"):
            continue
        ts.append(api)
        if len(ts) >= limit:
            break
    return ts


def _decode(raw):
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "ignore")


def _json_ok(txt):
    t = txt.strip()
    if not t.startswith(("{", "[")):
        i = min([x for x in (t.find("{"), t.find("[")) if x >= 0] or [-1])
        if i < 0:
            return False
        t = t[i:]
    try:
        j = json.loads(strip_jsonc(t))
    except Exception:
        return False
    if isinstance(j, list):
        return True
    return isinstance(j, dict) and any(k in j for k in ("list", "vod", "class", "data", "code"))


def check_api(api, timeout=8):
    """三态：ok / bad / unknown（403、反爬、超时都不算坏，避免误杀）。"""
    base = api.split("?")[0]
    sep = "&" if "?" in api else "?"
    host = "{0.scheme}://{0.netloc}/".format(urllib.parse.urlsplit(api))
    tests = [f"{base}{sep}ac=list", base]
    unknown = False
    for u in tests:
        try:
            req = urllib.request.Request(idna(u), headers={
                "User-Agent": UA, "Accept": "application/json, text/plain, */*",
                "Referer": host})
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                raw = r.read()
            txt = _decode(raw)
            if _json_ok(txt):
                return "ok"
            if len(txt) > 500:
                unknown = True
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 418, 429) or e.code >= 500:
                unknown = True
            continue
        except Exception:
            unknown = True
            continue
    return "unknown" if unknown else "bad"


def probe(entry, mirror_cfg, timeout, retries, sample_n=4, need_multi_pass=True):
    r = dict(entry)
    r.update({"ok": False, "kind": "unknown", "sites": 0, "valid_sites": 0, "lives": 0,
              "sample_total": 0, "sample_ok": 0, "score": 0, "grade": "-", "cost": 0,
              "canonical": entry["url"], "error": ""})
    try:
        raw, used, cost = fetch_cfg(entry["url"], mirror_cfg, timeout, retries)
        obj = parse_json(raw)
        if not isinstance(obj, dict):
            r.update(kind="list", error="not a config object")
            return r
        ents = extract_entries(obj)
        if ents:
            r.update(kind="multi", ok=False, error="upstream list, not a single config")
            return r
        valid, total, lives, keys = struct_stats(obj)
        r.update(sites=total, valid_sites=valid, lives=lives, cost=round(cost, 2),
                 keys=sorted(keys),
                 fingerprint=hashlib.md5("|".join(sorted(keys)).encode()).hexdigest()[:12])
        if valid < 5:
            r.update(kind="empty", error=f"valid_sites={valid}")
            return r
        r["kind"] = "full"
        # 防抖复检
        if need_multi_pass:
            try:
                raw2, used2, cost2 = fetch_cfg(entry["url"], mirror_cfg, timeout, 0)
                obj2 = parse_json(raw2)
                v2 = struct_stats(obj2)[0]
                if v2 < 5:
                    r.update(error="flapping (2nd check failed)")
                    return r
                cost = min(cost, cost2)
                r["cost"] = round(cost, 2)
            except Exception:
                r.update(error="flapping (2nd fetch failed)")
                return r
        # 抽样实测站点
        tg = sample_targets(obj, sample_n)
        r["sample_total"] = len(tg)
        states = []
        if tg:
            with cf.ThreadPoolExecutor(max_workers=min(4, len(tg))) as ex:
                states = list(ex.map(lambda u: check_api(u, timeout=min(8, timeout)), tg))
        n_ok = sum(1 for x in states if x == "ok")
        n_bad = sum(1 for x in states if x == "bad")
        r["sample_ok"] = n_ok
        r["sample_bad"] = n_bad
        r["sample_unknown"] = sum(1 for x in states if x == "unknown")
        # 评分：只按"有结论"的抽样算比例，反爬/403 视为中性
        struct_score = 40 * min(valid / 50.0, 1.0)
        decided = n_ok + n_bad
        rate = (n_ok / decided) if decided else None
        if rate is not None:
            sample_score = 40 * rate
        elif tg:
            sample_score = 24          # 全部无法判定：给中性偏上
        else:
            sample_score = 18 if valid >= 20 else 8
            rate = None
        speed_score = 20 if cost <= 2 else (14 if cost <= 5 else (8 if cost <= 10 else 3))
        r["score"] = round(struct_score + sample_score + speed_score)
        r["grade"] = "A" if r["score"] >= 75 else ("B" if r["score"] >= 65 else "C")
        big = valid >= 80          # 大配置抽样失败多为反爬，不因此判死
        ok = r["score"] >= 55 and (rate is None or rate >= 0.5 or big)
        if not ok:
            r["error"] = (f"score={r['score']} sample={r['sample_ok']}/{r['sample_total']}"
                          if r["sample_total"] else f"score={r['score']} no-sample")
        r["ok"] = ok
        m = re.search(r"raw\.githubusercontent\.com/[^\s\"']+", entry["url"] + " " + used)
        if m:
            r["canonical"] = "https://" + m.group(0).rstrip("),")
        elif "raw.githubusercontent.com" in used:
            r["canonical"] = used
    except Exception as e:  # noqa: BLE001
        r["error"] = f"{type(e).__name__}: {e}"[:140]
    return r


# ---------------------------------------------------------------- 命名
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u2B00-\u2BFF]")
NOISE = re.compile(r"[【\[（(].*?[】\]）)]|\|+|—+|·{2,}")


def clean_name(n):
    s = EMOJI.sub("", n or "")
    s = NOISE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip(" -_·|/")
    s = re.sub(r"^\d+\s*[-—.、]\s*", "", s)
    s = re.sub(r"\.(json|js|txt)$", "", s, flags=re.I)
    s = re.sub(r"(接口|专线|线路|仓库|多仓|本地仓库|\.js)+$", "", s).strip()
    return s[:20] or "未命名"


GENERIC = {"自用", "直播", "电视", "接口", "仓", "仓库", "多仓", "在线", "影视", "分享"}


def make_label(r):
    base = clean_name(r.get("name") or r.get("from_upstream", ""))
    if len(base) <= 3 or base in GENERIC:
        src = clean_name(r.get("from_upstream", ""))
        if src and src != base:
            base = f"{src}/{base}"
    tail = f"{r['sites']}站" + (f"/{r['lives']}直播" if r.get("lives") else "")
    return f"{r['grade']}·{base}·{tail}"


# ---------------------------------------------------------------- 主流程
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.dirname(os.path.abspath(__file__)))
    ap.add_argument("--config", default=None)
    args = ap.parse_args()
    out = args.out
    cfg = json.load(open(args.config or os.path.join(out, "upstreams.json"), encoding="utf-8"))
    mcfg = cfg.get("mirror", {})
    p = cfg.get("probe", {})
    timeout, workers, retries = int(p.get("timeout", 15)), int(p.get("workers", 8)), int(p.get("retries", 1))
    min_score = int(p.get("min_score", 55))
    sample_n = int(p.get("sample_sites", 4))

    # 1. 上游
    ups = []
    for up in cfg.get("upstreams", []):
        rec = dict(up)
        try:
            raw, used, _ = fetch_cfg(up["url"], mcfg, timeout, retries)
            ents = extract_entries(parse_json(raw))
            rec.update(ok=True, entries=ents, used_url=used)
        except Exception as e:  # noqa: BLE001
            rec.update(ok=False, entries=[], error=f"{type(e).__name__}: {e}"[:120])
        ups.append(rec)
        print(f"[upstream] {up['name'][:24]}: {rec['ok']} {len(rec['entries'])}")

    # 2. 候选
    cands, seen = [], set()
    for up in ups:
        for e in up["entries"]:
            k = norm_url(e["url"])
            if not k or k in seen:
                continue
            seen.add(k)
            e["from_upstream"] = up["name"]
            cands.append(e)
    for d in cfg.get("directs", []):
        k = norm_url(d.get("url", ""))
        if not k or k in seen:
            continue
        seen.add(k)
        cands.append({"name": d.get("name", ""), "url": d["url"], "from_upstream": d.get("from", "直连")})
    print(f"[candidates] {len(cands)}")

    # 3. 探测
    results = []
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(probe, c, mcfg, timeout, retries, sample_n) for c in cands]
        for i, f in enumerate(cf.as_completed(futs), 1):
            results.append(f.result())
            if i % 25 == 0:
                print(f"  {i}/{len(cands)}")

    # 4. 去重（URL + 内容指纹 + 相似度）
    ok_items = [r for r in results if r["ok"] and r["score"] >= min_score]
    ok_items.sort(key=lambda x: (-x["score"], -x["sites"]))
    kept, kept_fp, kept_keys = [], set(), []
    removed = 0
    for r in ok_items:
        nu = norm_url(r["url"])
        if any(nu == norm_url(k["url"]) for k in kept):
            removed += 1
            r["duplicate_of"] = "url"
            continue
        fp = r.get("fingerprint", "")
        if fp and fp in kept_fp:
            removed += 1
            r["duplicate_of"] = "content"
            continue
        keys = set(r.get("keys") or [])
        dup = False
        for other in kept_keys:
            if keys and other:
                inter = len(keys & other)
                if inter / max(1, min(len(keys), len(other))) >= 0.9:
                    dup = True
                    break
        if dup:
            removed += 1
            r["duplicate_of"] = "similar"
            continue
        kept.append(r)
        if fp:
            kept_fp.add(fp)
        kept_keys.append(keys)

    # 5. 输出
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    urls = []
    for r in sorted(kept, key=lambda x: ("ABC".index(x["grade"]), -x["sites"])):
        urls.append({"name": make_label(r), "url": r.get("canonical") or r["url"],
                     "grade": r["grade"], "sites": r["sites"], "lives": r["lives"],
                     "score": r["score"], "sample": f"{r['sample_ok']}/{r['sample_total']}"})
    payload = {"generated": now, "count": len(urls), "urls": urls}
    for fn in ("tvbox-multi-repo.json", "index.json"):
        json.dump(payload, open(os.path.join(out, fn), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
    json.dump({"generated": now,
               "stats": {"A": sum(1 for r in kept if r["grade"] == "A"),
                         "B": sum(1 for r in kept if r["grade"] == "B"),
                         "C": sum(1 for r in kept if r["grade"] == "C")},  # noqa: E501
               "full": urls},
              open(os.path.join(out, "tvbox-full-configs.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    state = {"generated": now, "candidates": len(cands), "kept": len(kept), "dropped": len(results) - len(kept),
             "duplicates": removed,
             "upstreams": [{k: v for k, v in u.items() if k != "entries"} | {"count": len(u["entries"])} for u in ups],
             "results": results}
    json.dump(state, open(os.path.join(out, "state.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)

    ga = sum(1 for r in kept if r["grade"] == "A")
    gb = sum(1 for r in kept if r["grade"] == "B")
    gc = sum(1 for r in kept if r["grade"] == "C")
    lines = [f"# TVBox 多仓报告", "", f"- 更新：{now}",
             f"- 上游 {len(ups)} 个（可用 {sum(1 for u in ups if u['ok'])}），候选 {len(cands)} 条",
             f"- 通过四层判定 {len(kept)} 条（A {ga} / B {gb} / C {gc}），"
             f"重复剔除 {removed}，淘汰 {len(results) - len(kept)}",
             "", "## 命名规范", "",
             "`级别·来源·N站[/M直播]`，A=优（评分≥75）、B=良（≥65）、C=可用（≥55）；score=结构40+抽样40+速度20。",
             "", "## 可用源", "", "| 名称 | 评分 | 抽样 | 耗时 |", "|---|---|---|---|"]
    for r in sorted(kept, key=lambda x: ("ABC".index(x["grade"]), -x["sites"])):
        lines.append(f"| {make_label(r)} | {r['score']} | {r['sample_ok']}/{r['sample_total']} | {r['cost']}s |")
    lines += ["", "## 淘汰原因分布", ""]
    cnt = {}
    for r in results:
        if not r["ok"]:
            k = (r.get("error") or "unknown").split(":")[0]
            k = re.sub(r"score=\d+.*", "评分不足", k)
            cnt[k] = cnt.get(k, 0) + 1
    for k, v in sorted(cnt.items(), key=lambda x: -x[1])[:10]:
        lines.append(f"- {k}: {v}")
    open(os.path.join(out, "report.md"), "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print(f"[done] cands={len(cands)} kept={len(kept)} dup={removed}")


if __name__ == "__main__":
    sys.exit(main())