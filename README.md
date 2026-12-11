# tvbox-multi · TVBox 多仓聚合订阅源

自建 TVBox 订阅源：**把多仓/单仓全部展开到「站点链接」级逐条探活、去重、标注国内可用性**，
分成影视仓 + 直播仓，每周自动更新，订阅走短链。

---

## 一、订阅地址

### 短链（推荐，手机无 VPN 实测 200 / 1.3~1.6s）

| 用途 | 短链 | 说明 |
|---|---|---|
| **多仓入口** | https://tinyurl.com/2aoa276w | 一个订阅 = 影视仓 + 直播仓，自动展开 |
| 影视仓 | https://tinyurl.com/2atere3q | 影视站点配置 |
| 直播仓 | https://tinyurl.com/29rnuhxh | 直播源（`lives`，导入即出现在直播页） |
| 全量单文件 | https://tinyurl.com/27ywfetp | 影视 + 直播源合并在一个文件 |

### 原始直链（短链失效时的兜底，内容与短链一致）

```
多仓入口  https://v6.gh-proxy.org/https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-multi-repo.json
影视仓    https://v6.gh-proxy.org/https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-video.json
直播仓    https://v6.gh-proxy.org/https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-live.json
全量      https://v6.gh-proxy.org/https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-all.json
```

直连备选（不走加速）：
```
https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/<同名文件>
```

> 短链指向 `@main` 分支的内容，**每周更新后短链自动就是新内容，无需重建**。
> 订阅地址走 `v6.gh-proxy.org` 加速（国内实测 0.64~3.0s，内容与源一致且是最新），
> 直连 raw 也可（0.36~0.53s），
> 打不开的是**源站**，所以下面才要标「直连 / 需翻墙」。

---

## 二、国内可用性标注

每个源都带标记 —— 站名后缀 + `cn` 字段：

| 标记 | 含义 |
|---|---|
| **（直连）** | 国内移动网络实测 HTTP 200，可直接用 |
| **（需翻墙）** | 国内不通、海外可访问 —— **保留**，有代理时可用 |
| 无标记 | 新源，尚未在国内实测过 |

- 数据来源：真机（手机关闭 VPN）逐源实测，结果存在 `cn-reachable.json`
- 采集时**只标注、不因国内不通而剔除**，海外活着的源全部保留
- 刷新清单：在手机上跑 `sh check_cn.sh` → 更新 `cn-reachable.json`

---

## 三、直播源

- 必须返回**真实频道列表**且频道数 ≥ 20 才收录
- 优先保留含**电视类频道**（CCTV / 央视 / 卫视 / 地方台 / 综艺频道）的源
- 字段清洗：只保留 `name` / `url` / `type` 与可用的 `epg` / `logo`，剥掉 `127.0.0.1` 本地代理等无效项
- 按频道集合相似度去重（Jaccard ≥ 0.8），同一份频道只留一条

---

## 四、采集与去重

```
入口（120 个多仓清单 + 18 个直连单仓）
  → 展开到站点链接级（api 全局去重）
  → 逐条验证：api?ac=list 必须 200 且返回真实列表
  → 去重三层：URL 规范化 → sites.key 集合 MD5 → 列表内容 Jaccard ≥0.85
  → 标注直连/需翻墙 → 输出影视仓 / 直播仓 / 全量仓 / 多仓入口
```

每周自动用 GitHub Code Search 发现新冒出来的多仓/单仓并合入上游清单。

---

## 五、自动更新

| 机制 | 说明 |
|---|---|
| GitHub Actions | 每周一 03:00 UTC（北京 11:00）自动采集 → 去重 → 探活 → 提交 → 刷新 CDN 缓存 |
| 本地兜底 | 手机端 Minis 定时任务每周一 10:00，CI 异常时也能把最新结果推上 GitHub |

---

## 六、文件说明

| 文件 | 说明 |
|---|---|
| `tvbox-multi-repo.json` | 多仓入口（urls 格式，指向影视仓/直播仓） |
| `tvbox-video.json` | 影视仓 |
| `tvbox-live.json` | 直播仓（含 `lives`） |
| `tvbox-all.json` | 单文件全量仓 |
| `cn-reachable.json` | 国内直连可达性实测数据 |
| `check_cn.sh` | 国内可达性自查脚本（可在真机跑） |
| `upstreams.json` | 上游清单（`upstreams` 多仓入口 + `directs` 直连单仓） |
| `collect.py` | 采集器 |
| `discover_new.py` | 自动发现新上游 |
| `report.md` | 每轮采集、探活、失效原因报告 |

---

## 七、常见问题

- **某个源时好时坏**：源站自己会挂，周更自动剔除；国内不通的会标「需翻墙」
- **直播源没出现**：确认订阅的是「直播仓」或「全量」（带 `lives` 字段），影视仓不带直播源
- **想加源**：在 `upstreams.json` 的 `upstreams`（多仓）或 `directs`（单仓直链）里加一行，下轮自动纳入并验证

---

## 八、运行流程与踩坑记录（维护必读）

### 每周自动跑的三个环节

| 环节 | 执行位置 | 说明 |
|---|---|---|
| ① 采集 + 探活 + 去重 + 标注 | **GitHub Actions**（`weekly.yml`，周一 03:00 UTC） | 展开到站点级逐条验证 `api?ac=list`，去重三层，标注直连/需翻墙 |
| ② 国内可达性检测 | **真机**（`check_cn.sh`） | 只有真实国内网络能测出直连/需翻墙；产出 `cn-reachable.json` |
| ③ 调度 + 缓存刷新 | 手机定时任务「TVBox多仓周更(调度)」周一 10:00 | 只 dispatch + 轮询 + 刷 CDN，**不在沙箱跑采集** |

另有定时任务「TVBox多仓周更汇报」周一 12:00 汇报本周统计。

### 关键坑（都踩过，别再踩）

1. **沙箱绝对不要跑全量 `collect.py`** —— 内存不够，跑 30 分钟会被 OOM kill（`signal 9`）。
   采集一律交给 Actions；本地只跑 `--entries-limit` 小样本验证。
2. **分发地址用 `v6.gh-proxy.org` 加速**（当前设置），直连备选用 `raw.githubusercontent.com`。
   **不要用 jsDelivr** —— 它对 `@main` 分支的缓存**不认 query 参数**，`purge` 还有频控
   （返回 `throttled:true`，重置要 ~54 分钟），导致订阅端长期读到旧内容。
   实测：v6 加速 0.64~3.0s / raw 直连 0.36~0.53s / fastly.jsdelivr 0.78s 但会读旧缓存。
3. **短链指向 `@main` 分支的原始地址** —— 仓库更新后短链自动指向新内容，不用重建。
   换分发地址（如 jsDelivr → raw → v6 加速）时**必须重新生成短链**，否则指向的还是旧地址。
4. **EdgeOne 每个 project 只能有一个部署** —— 跨项目部署前必须确认 `ProjectId` 归属。
   （曾把短链项目误部署到 danmu 项目导致 danmu 404，用 `git clone ShanguiL/danmu_api` 重新部署才恢复。）
5. **短链服务要选返回 301→JSON 的**（tinyurl / is.gd 可用）。
   `z.l6j.cn` 之类直接返回 **HTTP 444 空响应**，任何 App 都读不出来。
6. **采集在海外节点跑，判不出国内是否可达** —— 必须用真机（关 VPN 的国内网络）单独测一遍，
   结果写进 `cn-reachable.json`，采集时只做标注、**不因国内不通而剔除海外可用的源**。
7. **MCP 推大文件会 `Argument list too long`** —— 用 `push_one.py` 逐文件 `create_or_update_file`（先取 sha）。
8. **Pages API 只认 Bearer token**，TC3 签名直连会被 WAF 拦（HTTP 567）；Makers API 的路径是
   `POST https://pages-api.edgeone.ai/v1` + `{"Action": "...", ...}`。

### 直播格式（踩坑，最容易错的地方）
TaoBox 直播走 `ApiConfig.parseLiveJson` → `loadLiveApi`：
- `lives` 是**平铺数组** `[{name, url, type}]`，`url` 是 **m3u/txt 地址**
- 走 group/channels 内嵌结构 → App 读不到（我踩过，一开始改错了）
- 直播是**独立配置**，不随点播订阅生效，必须在「配置管理 → 直播」单独添加

### 配置字段类型（另一个致命坑）
App 用 `toInt()` 解析站点 `type`、用数字解析 `searchable`/`quickSearch`。
上游源里出现 `"type": "cms"` 这类字符串时，App 直接抛 `NumberFormatException`，
**整份配置解析失败**（提示「多仓解析失败」）。采集器已统一规整成数字：
`type` → 0/1/3/4，`searchable`/`quickSearch`/`filterable` → 0/1。

### 手动触发一次全量更新

```bash
# 1) 触发 Actions（国内机器也能跑）
curl -s -X POST -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/ShanguiL/tvbox-multi/actions/workflows/weekly.yml/dispatches \
  -d '{"ref":"main"}'

# 2) 或直接跑本地兜底脚本（只调度+刷缓存，安全）
sh /var/minis/shared/scripts/tvbox-multi-update.sh
```

### 修改订阅地址时的完整清单

1. 改 `collect.py` 里的 `base`（分发地址）
2. 重新生成短链（指向新的 base + 文件名）
3. 更新 `README.md` 的短链表与原始地址表
4. 更新 GitHub 仓库描述与 homepage（PATCH `/repos/ShanguiL/tvbox-multi`）
5. 触发一次 Actions 让产物里的 url 指向新地址### 直播源格式（TaoBox 的 lives 格式）

**App 的直播是独立配置，不随点播订阅生效**，必须在「配置管理 → 直播」里单独添加。

格式是**平铺的 `{name, url}`**（不是 group/channels）：

```json
"lives": [
  { "name": "央视直播", "url": "https://example.com/result.m3u", "type": 0, "epg": "" }
]
```

- App 取 `lives[0]` 的 `url` 当作 m3u/txt 地址，通过本地代理
  `http://127.0.0.1:9978/proxy?do=live&type=txt&ext=<base64>` 拉取并解析
- 所以 `url` **必须是能直接下载的 m3u/txt 地址**，不能是 JSON 配置
- `type`：0 = txt 直播源，3 = jar 蜘蛛源
- 「跟随点播源」模式会把**当前点播源**当作直播源；若点播源不含 `lives`，就显示「暂无直播频道」
- 采集器另外产出 `tvbox-live-groups.json`（group/channels 内嵌版），仅供支持 `loadLives` 的场景


