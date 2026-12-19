#!/usr/bin/env python3
"""
 tvbox-multi 采集器 v4：站点级收录 + 四仓分流
 入口（多仓/单仓）→ 展开到站点链接 → 逐条探测 api?ac=list → 生效才收录
 分类分流：影视仓 / 直播仓（带 lives，App 导入即自动配置直播源）
          听书音乐仓 / 成人仓
 产出：tvbox-video.json / tvbox-live.json / tvbox-audio.json / tvbox-adult.json
       + report.md / state.json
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
from collections import Counter, OrderedDict

UA = ("Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0.0.0 Mobile Safari/537.36")
MIRRORS = [
    "https://ghfast.top/",
    "https://gh-proxy.com/",
    "https://ghproxy.net/",
    "https://ghproxy.homeboyxu.com/",
    "https://gh.api.99988866.xyz/",
    "https://hub.gitmirror.com/",
]
SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

ADULT_TOKENS = ["成人", "黄色", "18禁", "十八岁", "AV女优", "福利姬", "福利视频", "AV资源", "av资源",
                "糖心", "麻豆", "番号", "伦理", "三级", "操逼", "黄片", "色情", "porn",
                "Porn", "PORNO", "sex", "Sex", "SEX", "jav", "Jav", "JAV", "Hentai",
                "萝莉", "missav", "MissAV", "不良", "花臂", "传媒"]
LIVE_TOKENS = ["直播", "频道", "电视台", "电视", "iptv", "IPTV", "Live台", "直播源", "电台",
               "卫星", "海外电视", "央卫", "卫视", "凤凰", "央视", "地方台"]
AUDIO_TOKENS = ["听书", "听小说", "小说", "音频", "音乐", "radio", "Radio", "播客",
                "相声", "评书", "有声", "畅听", "歌词", "mv", "歌曲", "歌单",
                "喜马拉雅", "蜻蜓", "追书", "阅读", "漫听", " audiobook", "Audiobook"]
GENERIC = {"自用", "直播", "电视", "影视", "接口", "线路", "综合", "影院", "采集", "源", "影视仓"}


# ---------- 基础 ----------
def normalize_url(u):
    u = (u or "").strip()
    if not u:
        return ""
    u = urllib.parse.unquote(u)
    u = re.sub(r"^https?://(?:ghfast\.top|gh-proxy\.com|gh-proxy\.org|ghproxy\.net|ghproxy\.homeboyxu\.com"
               r"|gh\.api\.99988866\.xyz|hub\.gitmirror\.com)/", "", u)
    u = re.sub(r"^https://raw\.gitmirror\.com/", "https://raw.githubusercontent.com/", u)
    if u.startswith("http://"):
        u = "https://" + u[7:]
    m = re.match(r"^https://([^/]+)/([^/]+)/([^/]+)/([^/]+)$", u)
    if m and m.group(3) in ("master", "gh-pages"):
        u = f"https://{m.group(1)}/{m.group(3)}/main/{m.group(4)}"
    return u.rstrip("/")


def fetch_with_mirrors(url, timeout=15, retries=1):
    urls = [url]
    if "raw.githubusercontent.com" in url:
        urls += [m + url for m in MIRRORS]
    last = None
    for u in urls:
        for _ in range(retries + 1):
            try:
                req = urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "*/*"})
                with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
                    return r.read(), u
            except Exception as e:
                last = e
                if isinstance(e, (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError)):
                    break
                time.sleep(0.2)
    raise last if last else RuntimeError("fetch failed: " + url)


def strip_jsonc(txt):
    out, i, n = [], 0, len(txt)
    while i < n:
        c = txt[i]
        if c in "\"'":
            q = c
            out.append(c)
            i += 1
            while i < n:
                if txt[i] == "\\" and i + 1 < n:
                    out.append(txt[i:i + 2]); i += 2; continue
                out.append(txt[i])
                if txt[i] == q:
                    i += 1
                    break
                i += 1
            continue
        if c == "/" and i + 1 < n and txt[i + 1] == "/":
            while i < n and txt[i] != "\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and txt[i + 1] == "*":
            i += 2
            while i + 1 < n and not (txt[i] == "*" and txt[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def parse_json(raw):
    txt = raw.decode("utf-8-sig", "ignore")
    try:
        return json.loads(txt)
    except Exception:
        return json.loads(strip_jsonc(txt))


def enc_url(url):
    """对 URL 的 path/query 做 UTF-8 percent-encoding，修中文路径请求报错"""
    try:
        sp = urllib.parse.urlsplit(url)
        host = sp.hostname or ""
        try:
            host = host.encode("idna").decode()
        except Exception:
            pass
        netloc = host + (":" + str(sp.port) if sp.port else "")
        path = urllib.parse.quote(sp.path, safe="/%:@!$&'()*+,;=~-._")
        query = urllib.parse.quote(sp.query, safe="/%:@!$&'()*+,;=~-._?")
        return urllib.parse.urlunsplit((sp.scheme, netloc, path, query, sp.fragment))
    except Exception:
        return url


def site_api_url(api):
    api = (api or "").strip()
    if not api.startswith(("http://", "https://")):
        return ""
    sep = "&" if "?" in api else "?"
    if "ac=list" in api:
        return api
    return api + sep + "ac=list"


def check_jar(jar, timeout=10):
    """jar 引擎可达性（csp_ 站点靠它解析）"""
    if not jar or not jar.startswith(("http://", "https://")):
        return False
    try:
        req = urllib.request.Request(enc_url(jar), headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
            if r.status != 200:
                return False
            head = r.read(2048)
            return b"PK" in head[:4] or len(head) > 100
    except Exception:
        return False


def check_site(api, timeout=8):
    """站点级探测：尝试多个 query 变体，任一返回真实列表即存活。
    返回 (ok, why, titles)。"""
    global SITE_INFO
    base = (api or "").strip()
    if not base.startswith(("http://", "https://")):
        return False, "not-http", []
    variants = []
    sep = "&" if "?" in base else "?"
    if "ac=" not in base:
        variants += [base + sep + "ac=list", base + sep + "ac=videolist", base + sep + "ac=detail&pg=1"]
    else:
        variants.append(base)
    for url in variants:
        try:
            req = urllib.request.Request(enc_url(url), headers={
                "User-Agent": UA, "Accept": "application/json,text/plain,*/*",
                "Referer": "https://www.google.com/"})
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
                if r.status != 200:
                    continue
                raw = r.read(120000)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            return False, "http%d" % e.code, []
        except Exception as e:
            return False, type(e).__name__, []
        try:
            txt = raw.decode("utf-8", "ignore")
            try:
                obj = json.loads(txt)
            except Exception:
                obj = json.loads(strip_jsonc(txt))
            rows = obj.get("list") if isinstance(obj, dict) else obj
            if isinstance(rows, dict):
                rows = rows.get("list") or rows.get("data")
            if isinstance(rows, list) and rows:
                titles = [str(x.get("name") or x.get("title") or x.get("vod_name") or "")
                          for x in rows[:60] if isinstance(x, dict)]
                titles = [t for t in titles if t]
                SITE_INFO[api] = titles
                return True, "ok", titles
        except Exception:
            continue
    return False, "bad-json", []


# 电视类频道识别：与线上复核脚本保持一致（不含裸 TV，避免英文名误命中）
TV_CH = re.compile(r"CCTV|央视|卫视|新闻|综合|地方台|频道|湖南|浙江|江苏|东方|北京|广东|深圳|凤凰", re.I)


def parse_m3u_channels(body, limit=400):
    """解析 m3u → TaoBox 直播 channels 数组。
    每个 channel: {name, urls:[播放地址], epg, logo, tvg-id, tvg-name, format, ua}
    """
    out = []
    cur = {}
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            m = re.search(r'tvg-name="([^"]*)"', line)
            title = line.split(",")[-1].strip()
            name = (m.group(1).strip() if m and m.group(1).strip() else title)
            cur = {"name": name}
            tvg = re.search(r'tvg-id="([^"]*)"', line)
            if tvg and tvg.group(1):
                cur["tvg-id"] = tvg.group(1)
            logo = re.search(r'tvg-logo="([^"]*)"', line)
            if logo and logo.group(1):
                cur["logo"] = logo.group(1)
            fmt = re.search(r'\bformat=(\w+)', line, re.I)
            if fmt:
                cur["format"] = fmt.group(1)
        elif not line.startswith("#") and cur:
            url = line
            if not url.startswith("http"):
                cur = {}
                continue
            ch = {"name": cur.get("name") or url, "urls": [url]}
            for k in ("tvg-id", "logo", "format"):
                if cur.get(k):
                    ch[k] = cur[k]
            out.append(ch)
            cur = {}
            if len(out) >= limit:
                break
    # 同名同地址的重复频道去掉（很多 m3u 同一频道给多条备用线路，保留即可）
    seen = set()
    uniq = []
    for ch in out:
        key = (ch.get("name"), tuple(ch.get("urls") or []))
        if key in seen:
            continue
        seen.add(key)
        uniq.append(ch)
    # 同名但地址不同 → 合并到同一频道的 urls（App 支持多线路）
    merged = OrderedDict()
    for ch in uniq:
        k = ch.get("name")
        if k in merged:
            for u in ch.get("urls") or []:
                if u not in merged[k]["urls"]:
                    merged[k]["urls"].append(u)
            continue
        merged[k] = ch
    return list(merged.values())


def check_live(url, timeout=8):
    """直播源探测：必须返回频道列表（m3u #EXTINF 或频道数组）且频道 >= 20，
    且包含 >= 8 个「电视类」频道（CCTV/央视/卫视/新闻/综合/地方台/频道）。
    返回 (ok, names)。"""
    if not url.startswith(("http://", "https://")):
        return False, [], []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
            if r.status != 200:
                return False, [], []
            raw = r.read(2_000_000)
    except Exception:
        return False, [], []
    body = raw.decode("utf-8", "ignore")
    if b"404" in raw[:200] or b"Not Found" in raw[:200]:
        return False, [], []
    names = []
    channels = []
    if "#EXTINF" in body:
        channels = parse_m3u_channels(body, limit=100000)
        names = [c["name"] for c in channels]
    else:
        obj = None
        try:
            obj = json.loads(strip_jsonc(body))
        except Exception:
            obj = None
        arr = obj if isinstance(obj, list) else (
            obj.get("list") or obj.get("data") or obj.get("lives")
            if isinstance(obj, dict) else [])
        if isinstance(arr, list):
            for it in arr:
                if isinstance(it, dict):
                    nm = str(it.get("name") or it.get("title") or "").strip()
                    if nm:
                        names.append(nm)
    if len(names) < 20:
        return False, []
    tv = sum(1 for n in names if re.search(r"CCTV|央视|卫视|新闻|综合|地方台|频道|湖南|浙江|江苏|东方|北京|广东|深圳|凤凰", n, re.I))
    return (tv >= 30), names


def check_live(url, timeout=8):
    """直播源探测：必须返回频道列表（m3u #EXTINF 或频道数组）且频道 >= 20。
    返回 (ok, names)。"""
    if not url.startswith(("http://", "https://")):
        return False, [], []
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
            if r.status != 200:
                return False, [], []
            raw = r.read(2_000_000)
    except Exception:
        return False, [], []
    body = raw.decode("utf-8", "ignore")
    if b"404" in raw[:200] or b"Not Found" in raw[:200]:
        return False, [], []
    names = []
    channels = []
    if "#EXTINF" in body:
        channels = parse_m3u_channels(body, limit=100000)
        names = [c["name"] for c in channels]
    else:
        obj = None
        try:
            obj = json.loads(strip_jsonc(body))
        except Exception:
            obj = None
        arr = obj if isinstance(obj, list) else (
            obj.get("list") or obj.get("data") or obj.get("lives")
            if isinstance(obj, dict) else [])
        if isinstance(arr, list):
            for it in arr:
                if isinstance(it, dict):
                    nm = str(it.get("name") or it.get("title") or "").strip()
                    if nm:
                        names.append(nm)
                        u = str(it.get("url") or "")
                        if u.startswith("http"):
                            ch = {"name": nm, "urls": [u]}
                            for k in ("epg", "logo", "tvg-id", "tvg-name", "format", "ua"):
                                if it.get(k):
                                    ch[k] = it[k]
                            channels.append(ch)
    return (len(names) >= 20), names, channels


def clean_live_fields(e):
    """清洗直播源字段：只留 App 能识别的，去掉本地代理/无效项。"""
    url = str(e.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return None
    nm = clean_name(str(e.get("name") or ""))
    out = {"name": nm or "直播源", "url": url, "type": 0}  # type 必须是数字
    for k in ("epg", "logo", "pic", "ua", "timeout", "playerType"):
        v = str(e.get(k) or "")
        if not v:
            continue
        if k in ("epg", "logo", "pic") and ("127.0.0.1" in v or "localhost" in v):
            continue
        out[k] = e[k]
    for k in list(out):
        if k in ("epg", "logo", "pic") and not str(out[k]).startswith("http"):
            out.pop(k)
    return out


def load_prev(outdir):
    """读取上轮产物作为保留池（站点按 api、直播源按 url 去重）。"""
    ps, pl = {}, {}
    for fn in ("tvbox-video.json", "tvbox-live.json", "tvbox-all.json"):
        p = os.path.join(outdir, fn)
        if not os.path.exists(p):
            continue
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        for s in d.get("sites", []) or []:
            api = normalize_url(str(s.get("api") or ""))
            if api:
                ps[api] = dict(s)
        for l in d.get("lives", []) or []:
            u = normalize_url(str(l.get("url") or ""))
            if u:
                pl[u] = dict(l)
    return ps, pl


def load_cn_reachable(outdir):
    """读取国内直连可达性清单（手机无 VPN 实测产出）。缺失则不过滤。"""
    p = os.path.join(outdir, "cn-reachable.json")
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d.get("results", {}) or {}
    except Exception:
        return {}


def cn_state(api, cn_reachable):
    """返回该 api 主机在国内的连通状态：
    "direct" = 国内直连可用；"vpn" = 国内不通但海外可用（需翻墙）；None = 未知/全球失效。
    只有全球都打不通的才剔除，海外活着的全部保留（仅标注）。"""
    if not cn_reachable:
        return None
    try:
        host = urllib.parse.urlsplit(api).netloc.lower()
    except Exception:
        return None
    for u, v in cn_reachable.items():
        try:
            h = urllib.parse.urlsplit(u).netloc.lower()
        except Exception:
            continue
        if h == host:
            return "direct" if v.get("code") == 200 else "vpn"
    return None


def to_int_flag(v, default=0):
    """布尔/数字标志统一成 int（App 期望数字，字符串会警告并回落）。"""
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, (int, float)):
        return 1 if int(v) else 0
    s = str(v or "").strip().lower()
    if s in ("1", "true", "yes", "on"):
        return 1
    if s in ("0", "false", "no", "off", ""):
        return 0
    return default


def normalize_site_type(t):
    """把 type 规整成数字：TVBox 约定 0=csp/jar, 1=JSON 接口, 3=直播, 4=本地jar。
    源站里出现 "cms"/"json" 等字符串时一律按 1 处理（App 会 toInt，字符串直接抛异常）。"""
    if isinstance(t, bool):
        return 1
    if isinstance(t, (int, float)):
        try:
            v = int(t)
            return v if v in (0, 1, 2, 3, 4) else 1
        except Exception:
            return 1
    s = str(t or "").strip().lower()
    if s in ("0", "csp", "jar", "spider"):
        return 0
    if s in ("3", "live"):
        return 3
    if s in ("4",):
        return 4
    return 1


def strip_cn_mark(name):
    """剥离源站自带的直连/翻墙标记，避免出现 (直连)（直连）这种叠加。"""
    s = name or ""
    s = re.sub(r"[（(]\s*(直连|需翻墙|国内直连|需VPN|要VPN|翻墙)\s*[)）]", "", s)
    return s.strip(" -_|/·")


def cn_tag(api, cn_reachable):
    """写进产物的中文可达性标签。"""
    st = cn_state(api, cn_reachable)
    if st == "direct":
        return "直连"
    if st == "vpn":
        return "需翻墙"
    return ""


SITE_INFO = {}


def jaccard(a, b):
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / float(len(sa | sb))

def classify(site, live=False):
    blob = " ".join(str(site.get(k) or "") for k in ("key", "name", "title"))
    if any(t in blob for t in ADULT_TOKENS):
        return "video"
    if live or any(x in blob for x in LIVE_TOKENS):
        return "live"
    if any(x in blob for x in AUDIO_TOKENS):
        return "video"
    return "video"


def clean_name(name):
    n = (name or "").strip()
    n = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+", "", n)
    n = re.sub(r"^\d+[\.\-_、\s]*", "", n)
    n = re.sub(r"\s*(接口|线路|仓库|多仓|多线路|采集|接口源)\s*$", "", n)
    n = re.sub(r"\.(json|js|txt)$", "", n, flags=re.I)
    n = re.sub(r"\s+", "", n)
    return n.strip(" -_·|")


def extract_sites(cfg):
    if not isinstance(cfg, dict):
        return []
    sites = cfg.get("sites")
    return [s for s in sites if isinstance(s, dict)] if isinstance(sites, list) else []


def extract_multi(raw):
    """urls / storeHouse 格式 → [(name, url)]；普通配置 → None"""
    try:
        cfg = parse_json(raw)
    except Exception:
        return None
    if isinstance(cfg, dict):
        if isinstance(cfg.get("urls"), list) and all(
                isinstance(i, dict) and i.get("url") for i in cfg["urls"]):
            return [(clean_name(str(i.get("name") or "源")), normalize_url(i["url"]))
                    for i in cfg["urls"]]
        if isinstance(cfg.get("storeHouse"), list) and all(
                i.get("sourceUrl") for i in cfg["storeHouse"]):
            return [(clean_name(str(i.get("sourceName") or "源")), normalize_url(i["sourceUrl"]))
                    for i in cfg["storeHouse"]]
    return None


BK = ("key", "name", "type", "api", "searchable", "quickSearch", "filterable")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="upstreams.json")
    ap.add_argument("--out", default=".")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--timeout", type=float, default=8)
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 个站点（小样本）")
    ap.add_argument("--entries-limit", type=int, default=0, help="只处理前 N 个入口")
    args = ap.parse_args()

    with open(args.config, encoding="utf-8") as f:
        cfg_all = json.load(f)
    cn_reachable = load_cn_reachable(args.out)
    entries = []
    for it in cfg_all.get("upstreams", []) + cfg_all.get("directs", []):
        entries.append((clean_name(str(it.get("name") or "源")), normalize_url(it["url"])))
    if args.entries_limit:
        entries = entries[:args.entries_limit]
    print(f"[collect] entries={len(entries)}", flush=True)

    # ---- 1) 展开到站点级 + 直播源收集（全局去重，并发）----
    sites = {}       # api -> site
    lives = {}       # url -> live dict
    lock = __import__("threading").Lock()

    def pull_entry(url):
        try:
            return fetch_with_mirrors(url)[0]
        except Exception:
            return None

    def pull_sub(uurl):
        """子配置（单仓/多仓内的仓）→ (sites, lives)"""
        try:
            sub = parse_json(fetch_with_mirrors(uurl)[0])
        except Exception:
            return None
        return sub

    with cf.ThreadPoolExecutor(max_workers=max(1, args.workers * 2)) as ex:
        # 并发拉入口
        raws = list(ex.map(pull_entry, [u for _, u in entries]))
        for raw in raws:
            if not raw:
                continue
            try:
                ulist = extract_multi(raw)
            except Exception:
                continue
            if ulist:
                subs = list(ex.map(pull_sub, [u for _, u in ulist]))
                for sub in subs:
                    if not sub:
                        continue
                    if isinstance(sub, dict) and isinstance(sub.get("lives"), list):
                        with lock:
                            for l in sub["lives"]:
                                if isinstance(l, dict) and l.get("url"):
                                    lives[normalize_url(str(l["url"]))] = dict(l)
                    jar = str(sub.get("spider") or "") if isinstance(sub, dict) else ""
                    for s in extract_sites(sub):
                        api = normalize_url(str(s.get("api") or ""))
                        if api and api not in sites:
                            s = dict(s)
                            if not s.get("key"):
                                s["key"] = hashlib.md5(api.encode()).hexdigest()[:8]
                            if not api.startswith("http") and jar:
                                s["__jar"] = jar
                            sites[api] = s
            else:
                try:
                    cfg = parse_json(raw)
                except Exception:
                    continue
                if isinstance(cfg, dict) and isinstance(cfg.get("lives"), list):
                    for l in cfg["lives"]:
                        if isinstance(l, dict) and l.get("url"):
                            lives[normalize_url(str(l["url"]))] = dict(l)
                jar = str(cfg.get("spider") or "") if isinstance(cfg, dict) else ""
                for s in extract_sites(cfg):
                    api = normalize_url(str(s.get("api") or ""))
                    if api and api not in sites:
                        s = dict(s)
                        if not s.get("key"):
                            s["key"] = hashlib.md5(api.encode()).hexdigest()[:8]
                        if not api.startswith("http") and jar:
                            s["__jar"] = jar
                        sites[api] = s
    if args.limit:
        sites = dict(list(sites.items())[:args.limit])
    print(f"[collect] unique sites={len(sites)} lives={len(lives)}", flush=True)

    prev_sites, prev_lives = {}, {}
    # ---- 1b) 并入上轮保留源（旧源也要重测，失效自动剔除）----
    try:
        prev_sites, prev_lives = load_prev(args.out)
        merged_new = merged_old = 0
        for _a, _st in prev_sites.items():
            if _a not in sites:
                sites[_a] = _st; merged_old += 1
        for _u, _e in prev_lives.items():
            if _u not in lives:
                lives[_u] = _e; merged_old += 1
        print(f"[collect] 并入上轮保留：站点+{len(prev_sites)} 直播源+{len(prev_lives)}（本轮全量重测）", flush=True)
    except Exception as _e:
        print(f"[collect] 无上轮快照（首次运行或读取失败 {_e}）", flush=True)

    # ---- 2) 站点级探测 ----
    api_list = list(sites.keys())
    alive, dead_reason = {}, Counter()
    jar_cache = {}

    def probe_one(a):
        st = sites[a]
        if a.startswith("http"):
            ok, why, titles = check_site(a, args.timeout)
            return ok, why
        jar = st.get("__jar")
        if jar and jar.startswith(("http://", "https://")):
            if jar not in jar_cache:
                jar_cache[jar] = check_jar(jar, max(10, args.timeout))
            return (True, "ok-jar") if jar_cache[jar] else (False, "jar-dead")
        if jar:
            return False, "jar-local"     # 相对路径 jar，无法独立验证
        return False, "not-http"

    done = 0
    BATCH = 300
    for i in range(0, len(api_list), BATCH):
        batch = api_list[i:i + BATCH]
        with cf.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            futs = {ex.submit(probe_one, a): a for a in batch}
            for fut in cf.as_completed(futs):
                a = futs[fut]
                try:
                    ok, why = fut.result()
                except Exception as e:
                    ok, why = False, type(e).__name__
                if ok:
                    alive[a] = sites[a]
                else:
                    dead_reason[why] += 1
                done += 1
        print(f"  probed {done}/{len(api_list)} alive={len(alive)}", flush=True)
    print(f"[collect] alive={len(alive)} dead={len(api_list)-len(alive)} {dict(dead_reason)}", flush=True)

    # ---- 2b) 站点级去重：名称重复 + 内容重复 ----
    dup_name, dup_content = 0, 0
    seen_name, seen_sig = {}, []
    dedup = OrderedDict()
    order = sorted(alive.keys(), key=lambda a: -len(SITE_INFO.get(a, [])))
    for a in order:
        nm = clean_name(str(sites[a].get("name") or sites[a].get("key") or ""))
        keyname = (nm or "").lower()
        if keyname and keyname in seen_name:
            # 同名：若内容也相似算重复，否则改名保留
            other = seen_name[keyname]
            if SITE_INFO.get(a) and SITE_INFO.get(other):
                if jaccard(SITE_INFO[a], SITE_INFO[other]) >= 0.6:
                    dup_name += 1
                    continue
            nm = (nm if len(nm) > 2 else "站点") + hashlib.md5(a.encode()).hexdigest()[:4]
            seen_name[nm.lower()] = a
            sites[a] = dict(sites[a]); sites[a]["name"] = nm
        else:
            if keyname:
                seen_name[keyname] = a
        sig = SITE_INFO.get(a)
        if sig:
            if any(jaccard(sig, x) >= 0.85 for x in seen_sig):
                dup_content += 1
                continue
            seen_sig.append(sig)
        dedup[a] = sites[a]
    alive = dedup
    print(f"[collect] 去重后 alive={len(alive)} (名称重复 {dup_name} / 内容重复 {dup_content})", flush=True)

    # ---- 3) 直播源探测 ----
    live_alive = []
    llist = list(lives.keys())
    with cf.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = {ex.submit(check_live, u, args.timeout): u for u in llist}
        cands = []
        for fut in cf.as_completed(futs):
            u = futs[fut]
            try:
                ok, names, channels = fut.result()
            except Exception:
                ok, names, channels = False, [], []
            if ok and channels:
                ent = clean_live_fields(lives[u])
                # 【2026-12-20】国内可达性：订阅/直播的最终 url 禁用 raw.githubusercontent.com
                # （国内拉不动，App 跟随后卡死）。统一镜像到 testingcf.jsdelivr.net（内容同源、国内可达）。
                import re as _re
                _m = _re.match(r"^https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/([^/]+)/(.+)$", str(ent.get("url") or ""))
                if _m:
                    ent["url"] = f"https://testingcf.jsdelivr.net/gh/{_m.group(1)}/{_m.group(2)}@{_m.group(3)}/{_m.group(4)}"
                if ent:
                    ent["_n"] = names
                    ent["_channels"] = channels
                    cands.append(ent)
    for ent in cands:
        # 电视频道数：以解析出的频道名做关键词匹配（CCTV/央视/卫视/地方台…）
        ent["_tv"] = sum(1 for n in ent.get("_n") or [] if TV_CH.search(n))
    cands.sort(key=lambda x: -x.get("_tv", 0))
    cands = cands[:15]
    kept_sig = []
    for ent in cands:
        if any(jaccard(ent["_n"], s) >= 0.8 for s in kept_sig):
            continue
        kept_sig.append(ent["_n"])
        live_alive.append(ent)
    live_dup = len(cands) - len(live_alive)
    for ent in live_alive:
        ent["_ch"] = len(ent.get("_n") or [])
        ent.pop("_n", None)
    print(f"[collect] lives alive={len(live_alive)} (候选 {len(cands)}，频道集合重复 {live_dup}) /{len(llist)}", flush=True)

    # ---- 4) 四仓分流 ----
    buckets = {"video": [], "live": []}
    for api, s in alive.items():
        st = dict(s)
        st["api"] = api
        nm = clean_name(str(s.get("name") or s.get("key") or "站"))
        if len(nm) <= 3 or nm in GENERIC:
            nm = "站点" + hashlib.md5(api.encode()).hexdigest()[:4]
        nm = strip_cn_mark(nm)
        tag = cn_tag(api, cn_reachable)
        if tag:
            nm = nm + "（" + tag + "）"
        st["name"] = nm
        buckets[classify(st, live=False)].append(st)

    outdir = args.out
    counts = {}
    bucket_data = {}
    used_keys = set()
    dropped = []
    for bucket, title in (("video", "影视仓"), ("live", "直播仓")):
        bucket_list = sorted(buckets[bucket], key=lambda x: str(x.get("name") or ""))
        live_extra = []
        live_groups = []
        if bucket == "live":
            # TaoBox 的 lives 结构：[{"group": "组名", "channels": [{name, urls:[...], epg, logo, ...}]}]
            # App 只取 lives[0]（loadLiveApi 取第一项），所以第一条必须是「电视频道最多」的源，
            # 其余按电视频道数降序。_tv 缺失时按 0 排（保持稳定，不让顺序随机漂移）。
            ordered_lives = sorted(live_alive, key=lambda l: (-int(l.get("_tv") or 0), str(l.get("name") or "")))
            for ent in ordered_lives:
                gname = strip_cn_mark(str(ent.get("name") or "直播源"))
                t3 = cn_tag(str(ent.get("url") or ""), cn_reachable)
                if t3:
                    gname = gname + "（" + t3 + "）"
                chans = []
                for c in ent.get("_channels") or []:
                    ch = {"name": c.get("name") or "", "urls": list(c.get("urls") or [])}
                    for k in ("epg", "logo", "tvg-id", "tvg-name", "format", "ua"):
                        if c.get(k):
                            ch[k] = c[k]
                    if ch["name"] and ch["urls"]:
                        chans.append(ch)
                if chans:
                    # App 的直播源格式：{name, url} —— url 是 m3u/txt 地址，
                    # App 走本地代理 127.0.0.1:9978/proxy?do=live&type=txt&ext=<base64> 拉取并解析。
                    # group/channels 内嵌结构只在 loadLives() 路径用，直播配置不读它。
                    live_extra.append({"name": gname, "url": ent.get("url") or "",
                                       "type": 0, "epg": ent.get("epg") or ""})
                    live_groups.append({"group": gname, "channels": chans})
        data = {"name": f"{title}·{len(bucket_list)}站" + (f"/{len(live_extra)}直播源" if live_extra else "")}
        site_out = []
        jars = Counter()
        for st in bucket_list:
            api = str(st.get("api") or "")
            if not api.startswith(("http://", "https://")):
                dropped.append(api[:80])
                continue
            item = {k: st[k] for k in BK if k in st}
            item["api"] = api
            # type 必须是数字：App 用 toInt() 解析，字符串(如 "cms")会抛
            # NumberFormatException 导致整份配置解析失败。非数字一律按 1(JSON 接口) 处理。
            item["type"] = normalize_site_type(item.get("type"))
            item["name"] = strip_cn_mark(str(item.get("name") or ""))
            t2 = cn_tag(api, cn_reachable)
            if t2:
                item["cn"] = t2
                item["name"] = item["name"] + "（" + t2 + "）"
            item["searchable"] = to_int_flag(item.get("searchable"), 1)
            item["quickSearch"] = to_int_flag(item.get("quickSearch"), 1)
            if "filterable" in item:
                item["filterable"] = to_int_flag(item.get("filterable"), 0)
            nm = clean_name(str(item.get("name") or "")) or "站点"
            item["name"] = nm
            key = str(item.get("key") or "") or hashlib.md5(api.encode("utf-8")).hexdigest()[:10]
            while key in used_keys:
                key += "x"
            used_keys.add(key)
            item["key"] = key
            if st.get("__jar"):
                jars[st["__jar"]] += 1
            site_out.append(item)
        body = {}
        # 保留 sites 键（即使是空数组）：缺失时 App 会把直播仓误判为多仓清单，
        # 导致跟随点播源时取不到 lives（7:26 能播版本就是带空 sites 的）
        body["sites"] = site_out
        if jars:
            body["spider"] = jars.most_common(1)[0][0]
        if live_extra:
            body["lives"] = live_extra
        data.update(body)
        with open(os.path.join(outdir, f"tvbox-{bucket}.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        counts[bucket] = (len(site_out), len(live_extra))
        bucket_data[bucket] = data

    # 内嵌分组版（group/channels），供支持 loadLives 的场景使用
    with open(os.path.join(outdir, "tvbox-live-groups.json"), "w", encoding="utf-8") as f:
        json.dump({"name": f"直播分组·{len(live_groups)}组",
                   "lives": live_groups}, f, ensure_ascii=False, indent=1)

    # 4b) 合成「一个订阅全都有」：单文件全量仓 + 多仓入口
    all_sites = []
    for b in ("video", "live"):
        all_sites.extend(bucket_data[b].get("sites", []))
    all_lives = bucket_data["live"].get("lives", [])
    ch_total = sum(len(g.get("channels") or []) for g in live_groups)
    # 全量仓的 lives 与直播仓保持完全一致（App 两条路径读同一份结构）
    merged = {"name": f"全量仓·{len(all_sites)}站/{len(all_lives)}直播源",
              "sites": all_sites}
    if all_lives:
        merged["lives"] = all_lives
    if bucket_data["live"].get("spider"):
        merged["spider"] = bucket_data["live"]["spider"]
    if bucket_data["live"].get("lives"):
        merged["lives"] = bucket_data["live"]["lives"]
    with open(os.path.join(outdir, "tvbox-all.json"), "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=1)

    # 分发地址：jsDelivr 加速的 GitHub 内容（国内可用）
    base = "https://testingcf.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/"
    # 多仓入口：第一个条目就是「全量仓」(含 sites + lives)，
    # 这样填一条订阅 = 影视站点 + 直播源 一次到位；
    # 后面再附影视仓/直播仓两个单仓，方便分开订阅。
    multi = {"urls": [
        {"name": f"全量仓·{counts['video'][0]}站/{len(live_extra)}直播源",
         "url": base + "tvbox-all.json"},
        {"name": f"影视仓·{counts['video'][0]}站", "url": base + "tvbox-video.json"},
        {"name": f"直播仓·{len(live_extra)}直播源", "url": base + "tvbox-live.json"},
    ]}
    with open(os.path.join(outdir, "tvbox-multi-repo.json"), "w", encoding="utf-8") as f:
        json.dump(multi, f, ensure_ascii=False, indent=1)
    print(f"[collect] wrote video={counts['video'][0]} live={counts['live']}", flush=True)

    # ---- 5) 报告 + 状态 ----
    with open(os.path.join(outdir, "report.md"), "w", encoding="utf-8") as f:
        f.write("# tvbox-multi 报告\n\n")
        if prev_sites or prev_lives:
            f.write(f"- 上轮保留：站点 {len(prev_sites)} / 直播源 {len(prev_lives)}（本轮全量重测，失效自动剔除）\n")
        f.write(f"- 入口：{len(entries)} 个（多仓清单 + 直连单仓）\n")
        f.write(f"- 展开去重后站点：{len(sites)}；直播源：{len(lives)}\n")
        f.write(f"- 站点探测存活：{len(alive)}；失效：{len(api_list)-len(alive)}\n")
        f.write(f"- 直播源存活：{len(live_alive)}/{len(llist)}（需含≥8个电视类频道）\n")
        f.write(f"- 收录站点：影视 {counts['video'][0]} / 直播 {counts['live'][0]}"
                f"（+直播源 {counts['live'][1]}）\n")
        f.write(f"- 站点去重：名称重复 {dup_name} / 内容重复 {dup_content}；直播源频道集合重复 {live_dup}\n")
        f.write(f"- 失效原因分布：{dict(dead_reason)}\n")
        f.write("- 说明：jar-local = csp 站点使用相对路径本地 jar，无法独立验证，故不收录；"
                "jar-dead = jar 引擎地址不可达；not-http = 无可用 api。\n\n")
        for bucket, title in (("video", "影视仓"), ("live", "直播仓")):
            f.write(f"## {title}收录站点（{len(buckets[bucket])}）\n\n")
            for st in buckets[bucket][:300]:
                f.write(f"- {st['name']} → {st['api']}\n")
            f.write("\n")
    if dropped:
        with open(os.path.join(outdir, "dropped.json"), "w", encoding="utf-8") as f:
            json.dump(dropped, f, ensure_ascii=False, indent=1)
        f_report = open(os.path.join(outdir, "report.md"), "a", encoding="utf-8")
        f_report.write(f"\n## 写入前丢弃的非 http 站点（{len(dropped)}）\n\n")
        for d0 in dropped[:50]:
            f_report.write(f"- {d0}\n")
        f_report.close()
    with open(os.path.join(outdir, "state.json"), "w", encoding="utf-8") as f:
        json.dump({"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "entries": len(entries),
                   "sites": len(alive), "video": counts["video"][0], "live": counts["live"],
                   "live_sources": len(live_alive)}, f, ensure_ascii=False, indent=1)
    print("[done] tvbox-video/live/all/multi-repo.json written")


if __name__ == "__main__":
    main()