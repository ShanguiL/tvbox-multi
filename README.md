# tvbox-multi · 站点级多仓

自建 TVBox 订阅源仓库：**把多仓/单仓全部拆到「站点链接」级别逐个验证，只有全部生效的站点才收录**，再按内容分类成独立仓。

## 一、订阅地址（填一个就全都有）

**主入口（推荐）——多仓格式，一个订阅 = 影视 + 直播 + 听书 + 成人四仓：**

```
https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-multi-repo.json
```

**备选——单文件全量仓（壳不支持多仓格式时用，站点和直播源都在同一个配置里，194 站 + 89 直播源）：**

```
https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-all.json
```

raw 直连备用：把 `cdn.jsdelivr.net/gh` 换成 `raw.githubusercontent.com`，路径不变。

单个分类仓（想分开订阅时用）：

| 仓 | 地址 | 内容 |
|---|---|---|
| 影视仓 | https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-video.json | 186 个影视站点（`sites`） |
| 直播仓 | https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-live.json | 3 个直播站点 + **89 条直播源（`lives`，导入后自动出现在直播页）** |
| 听书音乐仓 | https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-audio.json | 2 个听书/音频站点 |
| 成人仓 | https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-adult.json | 3 个成人站点 |

报告：https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/report.md

**怎么选**：壳支持「多仓 / urls 订阅」的，填第一条，四仓自动展开；不支持的，填第二条单文件全量仓。
直播源已写进 `lives` 字段，订阅后直播分类自动出现，不需要额外配置。
jsDelivr 有缓存，更新后想立刻看到新内容可在地址前加 `?t=时间戳`，或用 raw 直连。

## 二、采集与判定流程

```
入口（57 个多仓清单 + 18 个直连单仓）
   ↓ 展开：多仓 urls/storeHouse → 逐仓打开；单仓直接打开
站点清单（api 全局去重，本轮 1393 个站点 + 248 条直播源）
   ↓ 逐个打开站点接口：api?ac=list 必须 200 且返回列表
存活站点（本轮 194 个）→ 按内容分类 → 输出四仓
```

判定细节：
- HTTP 类站点：`api?ac=list` 返回 200 且解析出列表才算生效。
- csp/jar 类站点：jar 引擎地址可达才算生效；相对路径本地 jar 无法独立验证 → 不收录。
- 直播源：`lives` 里的频道地址单独探测，不可达的不收。
- 失效站点会在 `report.md` 里按原因分类列出（bad-json / 404 / 403 / jar-dead / jar-local …）。

## 三、自动更新

- GitHub Actions：`.github/workflows/weekly.yml`，每周一 03:00 UTC（北京时间 11:00）自动采集 → 提交四仓产物。
- 每周先跑 `discover_new.py`：用 GitHub Code Search 找新冒出来的多仓/单仓并合入 `upstreams.json`（失败不影响主流程）。
- 手机本地兜底：`/var/minis/shared/scripts/tvbox-multi-update.sh`（minis-scheduled 每周一 10:00）。

## 四、目录结构

| 文件 | 说明 |
|---|---|
| `tvbox-video.json` / `tvbox-live.json` / `tvbox-audio.json` / `tvbox-adult.json` | 四个仓（订阅用） |
| `collect.py` | 采集器：展开 → 探测 → 分类 → 输出 |
| `discover_new.py` | 自动发现新上游/新单仓 |
| `upstreams.json` | 上游清单（`upstreams` 多仓入口 + `directs` 直连单仓） |
| `report.md` | 每轮统计与失效清单 |
| `state.json` | 本轮状态快照 |

## 五、常见问题

- **某个站突然失效**：源站自己会挂，周更会自动剔除，不用手动处理。
- **想加源**：在 `upstreams.json` 的 `upstreams`（多仓清单）或 `directs`（单仓直链）里加一行即可，下轮自动纳入并验证。
- **成人仓要不要**：默认保留，按需不订阅即可。
- **直播源没出现**：确认订阅的是 `tvbox-live.json`（带 `lives` 字段），影视仓不带直播源。
