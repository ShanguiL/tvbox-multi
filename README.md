# tvbox-multi · TVBox 多仓聚合订阅源

自建 TVBox 订阅源：**把多仓/单仓全部展开到「站点链接」级逐条探活、去重、标注国内可用性**，
分成影视仓 + 直播仓，每周自动更新，订阅走短链。

---

## 一、订阅地址

### 短链（推荐，手机无 VPN 实测 200 / 1.3~1.6s）

| 用途 | 短链 | 说明 |
|---|---|---|
| **多仓入口** | https://tinyurl.com/26zxzywg | 一个订阅 = 影视仓 + 直播仓，自动展开 |
| 影视仓 | https://tinyurl.com/24424cv2 | 影视站点配置 |
| 直播仓 | https://tinyurl.com/296z64wg | 直播源（`lives`，导入即出现在直播页） |
| 全量单文件 | https://tinyurl.com/2xt9lcaa | 影视 + 直播源合并在一个文件 |

### 原始直链（短链失效时的兜底，内容与短链一致）

```
多仓入口  https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-multi-repo.json
影视仓    https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-video.json
直播仓    https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-live.json
全量      https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-all.json
```

> 短链指向 `@main` 分支的内容，**每周更新后短链自动就是新内容，无需重建**。
> 订阅地址本身（raw.githubusercontent）在国内无需 VPN 即可访问（实测 0.36~0.53s，永远是最新内容），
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
