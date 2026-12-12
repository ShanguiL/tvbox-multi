# tvbox-multi · TVBox 多仓聚合订阅源

自建 TVBox 订阅源：**把多仓/单仓全部展开到「站点链接」级逐条探活、去重、标注国内可用性**，
产出影视仓 + 直播仓，每周自动更新，订阅走短链。

---

## 一、订阅地址

### 自建短链（推荐，自有域名永久有效，手机无 VPN 实测 200 / 1.1~1.8s）

| 用途 | 短链 | 内容 |
|---|---|---|
| **全量单文件（首选）** | https://sub.siyue.dpdns.org/all | 影视站点 + 直播源装在一起，填一条全都有 |
| 多仓入口 | https://sub.siyue.dpdns.org | `urls` 多仓清单，App 会展开成多个可切换源 |
| 影视仓 | https://sub.siyue.dpdns.org/video | 只有影视站点 |
| 直播仓 | https://sub.siyue.dpdns.org/live | 只有直播源（11 条，含 CCTV/卫视/地方台） |

> 自建域名 302 → raw GitHub，`no-store` 不缓存，**周更后自动最新，链接永远不用换**。
> 备用长链（同机制容灾）：`https://danmu.siyue.dpdns.org/sub`（多仓）、`/sub/all`、`/sub/video`、`/sub/live`。

### 直链（短链失效时用，jsDelivr 加速的 GitHub 内容）

```
全量单文件  https://testingcf.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-all.json
多仓入口    https://testingcf.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-multi-repo.json
影视仓      https://testingcf.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-video.json
直播仓      https://testingcf.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-live.json
报告        https://testingcf.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/report.md
```

### 备用（其他 CDN 节点，某个抽风时换着试）

```
https://fastly.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-all.json
https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-all.json
https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-all.json
https://gh-proxy.org/https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-all.json
https://ghfast.top/https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-all.json
```

> 换文件名同理，把末尾的 `tvbox-all.json` 换成 `tvbox-video.json` / `tvbox-live.json` / `tvbox-multi-repo.json`。

### 怎么用

| 场景 | 做法 |
|---|---|
| 影视 + 直播都要 | 点播订阅填 **全量单文件**（`sub.siyue.dpdns.org/all`），直播源自带，**不用单独配直播** |
| 想要多个源可切换 | 点播订阅填 **多仓入口**（`sub.siyue.dpdns.org`） |
| 只要影视 | 点播订阅填 **影视仓**（`sub.siyue.dpdns.org/video`） |
| 直播单独管理 | 配置管理 → 直播 → 添加直播源，填 **直播仓**（`sub.siyue.dpdns.org/live`） |

> 直播在 App 里是**独立配置**，「跟随点播源」跟随的是当前点播源；
> 填了全量单文件就能跟到直播，填影视仓/多仓入口就跟随不到（多仓入口的第一条是全量仓，也能跟到）。

---

## 二、国内可用性标注

每个源都带标记 —— 站名后缀 + `cn` 字段：

| 标记 | 含义 |
|---|---|
| **（直连）** | 国内移动网络实测 HTTP 200，可直接用 |
| **（需翻墙）** | 国内不通、海外可访问 —— **保留**，有代理时可用 |
| 无标记 | 新源，尚未在国内实测过 |

- 数据来源：真机（手机关闭 VPN）逐源实测，存在 `cn-reachable.json`
- 采集时**只标注、不因国内不通而剔除**，海外活着的源全部保留
- 刷新清单：在手机上跑 `sh check_cn.sh` → 更新 `cn-reachable.json`

---

## 三、直播源格式（TaoBox 的 lives 格式）

直播源是**平铺的 `{name, url}`**（不是 group/channels）：

```json
"lives": [
  { "name": "央视直播", "url": "https://example.com/result.m3u", "type": 0, "epg": "" }
]
```

- App 取 `lives[0]` 的 `url` 当作 m3u/txt 地址，通过本地代理
  `http://127.0.0.1:9978/proxy?do=live&type=txt&ext=<base64>` 拉取并解析
- 所以 `url` **必须是能直接下载的 m3u/txt 地址**，不能是 JSON 配置
- `type`：0 = txt 直播源，3 = jar 蜘蛛源
- **App 只取第一项**，所以采集时按「电视频道数」降序排列，第一条固定是最优源
- 采集器另外产出 `tvbox-live-groups.json`（group/channels 内嵌版），仅供支持 `loadLives` 的场景

---

## 四、站点配置字段规范（另一个致命坑）

App 用 `toInt()` 解析站点 `type`、用数字解析 `searchable`/`quickSearch`。
上游源里出现 `"type": "cms"` 这类字符串时，App 直接抛 `NumberFormatException`，
**整份配置解析失败**（提示「多仓解析失败」）。采集器已统一规整：

| 字段 | 规整 |
|---|---|
| `type` | 0=csp/jar，1=JSON 接口，3=直播，4=本地 jar；非数字一律按 1 |
| `searchable` / `quickSearch` / `filterable` | 统一 0/1 |

另外，**直播仓必须保留 `sites` 键（空数组也行）**：缺这个键时 App 会把直播仓误判为多仓清单，
「跟随点播源」就取不到 lives。

---

## 五、采集与去重

```
入口（57 个多仓清单 + 18 个直连单仓，共 138 个入口）
  → 展开到站点链接级（api 全局去重）
  → 逐条验证：api?ac=list 必须 200 且返回真实列表
  → 去重三层：URL 规范化 → sites.key 集合 MD5 → 列表内容 Jaccard ≥0.85
  → 标注直连/需翻墙
  → 输出：影视仓 / 直播仓 / 全量单文件 / 多仓入口
```

每周自动用 GitHub Code Search 发现新冒出来的多仓/单仓并合入上游清单。

---

## 六、自动更新

| 机制 | 说明 |
|---|---|
| GitHub Actions | 每周一 03:00 UTC（北京 11:00）自动采集 → 去重 → 探活 → 提交产物 |
| 本地兜底 | 手机端 Minis 定时任务「TVBox多仓周更(调度)」周一 10:00，只做 dispatch + 轮询 + 刷缓存，**不在沙箱跑采集**（沙箱跑全量会被 OOM kill） |
| 汇报 | 定时任务「TVBox多仓周更汇报」周一 12:00 汇报本周统计 |

---

## 七、文件说明

| 文件 | 说明 |
|---|---|
| `tvbox-all.json` | **全量单文件**：`sites`（影视站点）+ `lives`（直播源），填一条全都有 |
| `tvbox-multi-repo.json` | 多仓入口（`urls` 格式，指向下面几个仓） |
| `tvbox-video.json` | 影视仓 |
| `tvbox-live.json` | 直播仓（含 `lives`） |
| `tvbox-live-groups.json` | 直播内嵌分组版（group/channels），备用 |
| `cn-reachable.json` | 国内直连可达性实测数据 |
| `check_cn.sh` | 国内可达性自查脚本（可在真机跑） |
| `upstreams.json` | 上游清单（`upstreams` 多仓入口 + `directs` 直连单仓） |
| `collect.py` | 采集器 |
| `discover_new.py` | 自动发现新上游 |
| `report.md` | 每轮采集、探活、失效原因报告 |

---

## 八、运行流程与踩坑记录（维护必读）

### 每周自动跑的三个环节

| 环节 | 执行位置 | 说明 |
|---|---|---|
| ① 采集 + 探活 + 去重 + 标注 | **GitHub Actions**（`weekly.yml`，周一 03:00 UTC） | 展开到站点级逐条验证 `api?ac=list`，去重三层，标注直连/需翻墙 |
| ② 国内可达性检测 | **真机**（`check_cn.sh`） | 只有真实国内网络能测出直连/需翻墙；产出 `cn-reachable.json` |
| ③ 调度 + 产物验证 | 手机定时任务「TVBox多仓周更(调度)」周一 10:00 | 只 dispatch + 轮询 + 验证产物可访问，**不在沙箱跑采集** |

### 关键坑（都踩过，别再踩）

1. **沙箱绝对不要跑全量 `collect.py`** —— 内存不够，跑 30 分钟会被 OOM kill（`signal 9`）。
   采集一律交给 Actions；本地只跑 `--entries-limit` 小样本验证。
2. **不要用 jsDelivr 的 `cdn.jsdelivr.net` / `fastly.jsdelivr.net` 作为分发地址** ——
   它们对 `@main` 分支的缓存**不认 query 参数**，`purge` 还有频控（`throttled:true`，重置要 ~54 分钟），
   订阅端长期读到旧内容。**当前用 `testingcf.jsdelivr.net`**，实测内容最新。
3. **自建短链不用重建** —— `sub.siyue.dpdns.org` 是 EdgeOne 函数 302 → raw GitHub，
   换分发 base 只影响产物内部 url，短链本身永远指向仓库最新文件。
   另外 push 完要确认远程 commit 再 dispatch，否则 CI checkout 到旧代码（我踩过两次）。
4. **直播仓必须带 `sites` 键**（空数组也行）—— 缺失时 App 误判为多仓清单，跟随点播源取不到 lives。
5. **直播源格式是平铺 `{name, url}`**，`url` 必须是 m3u/txt 地址；**不是** group/channels 内嵌结构
   （我中途改错过一次，App 读不到）。App 只取 `lives[0]`，第一条必须是最优源。
6. **站点 `type` 必须是数字** —— 字符串（如 `"cms"`）会让 App 抛 `NumberFormatException`，整份配置解析失败。
7. **第三方短链会挂**（tinyurl 出现过 deprecated 跳转）——已改用自建域名 `sub.siyue.dpdns.org`
   （EdgeOne 302 → raw，no-store 自动最新）。备用长链 `danmu.siyue.dpdns.org/sub*` 同机制容灾。
8. **采集在海外节点跑，判不出国内是否可达** —— 必须用真机（关 VPN 的国内网络）单独测一遍，
   结果写进 `cn-reachable.json`，采集时只做标注、**不因国内不通而剔除海外可用的源**。
9. **MCP 推大文件会 `Argument list too long`** —— 用 `push_one.py` 逐文件 `create_or_update_file`（先取 sha）。
10. **不要用 adb 清除/改动用户 App 数据** —— 那是用户的操作，`pm clear` 会清掉全部配置。

### 手动触发一次全量更新

```bash
# 触发 Actions
curl -s -X POST -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/ShanguiL/tvbox-multi/actions/workflows/weekly.yml/dispatches \
  -d '{"ref":"main"}'

# 或跑本地兜底脚本（只调度+刷缓存，安全）
sh /var/minis/shared/scripts/tvbox-multi-update.sh
```

### 修改订阅地址时的完整清单

1. 改 `collect.py` 里的 `base`（分发地址，影响产物内部 url）
2. 自建短链 `sub.siyue.dpdns.org` **不用动**（302 → raw 仓库文件，自动最新）
3. 更新 `README.md` 的直链表（如有变化）
4. 更新 GitHub 仓库描述与 homepage（PATCH `/repos/ShanguiL/tvbox-multi`）
5. 触发一次 Actions 让产物里的 url 指向新地址
