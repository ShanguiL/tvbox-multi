# tvbox-multi · TVBox 多仓聚合源（自建）

> 一个自动化的 TVBox 多仓订阅聚合器：每周自动从公开多仓清单采集子源 → 逐条探活 → 去重 → 输出可直接导入影视仓 / TVBox 的订阅文件，并通过 jsDelivr 稳定镜像分发。

本仓库只提供**订阅源文件**，不做 App 内置；使用者在自己软件里粘贴下面的地址即可。

---

## 一、怎么用（订阅地址）

### 1.1 影视仓 / FongMi / 猫棒等支持「多仓(urls)」格式的壳
把下面任意一条当成「配置地址 / 订阅地址」粘贴进去：

```
https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-multi-repo.json
```

别名（内容相同）：
```
https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/index.json
```

raw 备份（jsDelivr 不可用时）：
```
https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-multi-repo.json
```

### 1.2 普通 TVBox / OK影视（单仓 `sites` 格式）
这些壳不支持 `urls` 多仓格式，请打开下面的列表文件，挑选其中的单仓链接逐条导入：

```
https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-full-configs.json
```

列表里每条包含：`name` / `url` / `mirror_url` / `jsdelivr_url` / `sites`（点播站点数）/ `lives`（直播数）/ `from`（来自哪个上游）。
挑源建议：优先选 `sites` ≥ 50 且 `lives` ≥ 1 的；`url` 是 GitHub raw 的优先用 `jsdelivr_url` 字段。

### 1.3 排查
- 想知道某个链接是否活着：看 https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/report.md
- 想看完整探测记录（含失效原因）：https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/state.json
- jsDelivr 有 CDN 缓存，一般 12~24 小时刷新一次；需要立刻看新结果就看 raw 链接。

---

## 二、采集源从哪里来（上游清单）

采集器从 `upstreams.json` 里列出的**公开多仓清单**取数据，每个清单本身就是一个「仓集合」，展开后得到具体子源。

| 上游 | 条目数 | 地址 |
|---|---|---|
| 影视仓官方多仓 | 15 | https://gitlab.com/noimank/tvbox/-/raw/main/tvboxmuti.json |
| 影视仓官方多仓(GitHub镜像) | 15 | https://raw.githubusercontent.com/noimank/tvbox/master/tvboxmuti.json |
| 光影聚合多仓 | 32 | https://ztha.top/TVBox/GYCK.json |
| 威龙影视多仓 | 28 | http://tv.weidonglong.com/ysc5.json |
| 云星聚合多仓 | 19 | https://fastly.jsdelivr.net/gh/tv189ymail/ku2023@main/A1/ck.json |
| 拾光精选多仓 | 56 | https://raw.githubusercontent.com/xmbjm/xmbjm.github.io/main/ck.json |
| 小微精选多仓 | 16 | https://raw.githubusercontent.com/yigedashu/xwck/refs/heads/main/xwck.json |
| 小盒子精品多仓 | 12 | http://xhztv.top/DC.txt |
| 刘备综合多仓 | 11 | https://raw.liucn.cc/box/dm.txt |
| Kstore精选多仓 | 3 | https://12586.kstore.space/123.json |
| 新微精选多仓 | 3 | https://raw.githubusercontent.com/wxrjck/-YSC-/refs/heads/main/wx.json |
| 牛虎自用仓库 | 22 | https://raw.githubusercontent.com/niubihu1/tvbox/main/tv8.json |

上游清单支持两种格式，采集器都会识别：
- `urls`: `[{"name": "...", "url": "https://..."}]` —— 影视仓/FongMi 多仓格式
- `storeHouse`: `[{"sourceName": "...", "sourceUrl": "https://..."}]` —— 部分影视仓的仓库格式

**首轮实测结果**：12 个上游全部可达 → 展开 175 条子源候选 → 探活通过 50 条 → URL/内容重复剔除 8 条 → 失效 117 条（报告里逐条列出原因）。

### 怎么加/减上游
编辑 `upstreams.json`，往 `upstreams` 数组里加一行即可，然后本地跑一次 `python3 collect.py --out .` 验证；CI 下一次周更会自动生效：

```json
{ "name": "我的多仓", "url": "https://example.com/dc.json" }
```

---

## 三、镜像加速策略

| 用途 | 镜像 |
|---|---|
| 消费端取本仓库产物（主） | `https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/<文件>` |
| 消费端备用 | `https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/<文件>` |
| 采集上游 GitHub raw 失败时 | 自动尝试 `cdn.jsdelivr.net/gh/...`、`gh-proxy.org/...`、`gh-proxy.com/...` |

采集器会把被 `gh-proxy`、`ghfast.top`、`g.blfrp.cn` 等代理包裹的 GitHub raw 链接**还原**成原始 raw 地址，再自动换镜像重试，因此代理挂掉不影响存活判定。

---

## 四、采集与去重逻辑（collect.py）

1. **拉上游**：解析 JSONC（容忍 `//`、`#` 注释和尾逗号），失败自动换镜像重试。
2. **展开子源**：从 `urls` / `storeHouse` 取出每一条候选（去重前共 175 条）。
3. **探活**：HTTP 200 + JSON 可解析；统计 `sites`（点播站点）/ `api`（仓内子源）/ `lives`（直播）；分类为 `full`（完整单仓）、`multi`（多仓清单）、`empty`（无内容）、失效。
   - 中文域名自动 IDNA 编码，路径/查询自动 percent-encode。
   - GitHub raw 链接依次尝试：原始 raw → jsDelivr → gh-proxy.org → gh-proxy.com。
4. **去重**：
   - URL 规范化：去协议、去 `gh-proxy.*` 等代理前缀、去 `www.`、统一小写、去掉尾部斜杠与查询串。
   - 内容指纹：把单仓的 `sites.key` 集合排序后取 MD5，相同即视为同一份配置（防同一源换皮改名）。
5. **输出**：`tvbox-multi-repo.json`（urls 格式，可直接导入）、`tvbox-full-configs.json`（单仓元数据）、`report.md`（人读报告）、`state.json`（完整探测结果）。

---

## 五、自动更新

| 机制 | 说明 |
|---|---|
| GitHub Actions | `.github/workflows/weekly.yml`，cron `0 3 * * 1`（周一 03:00 UTC = 北京时间 11:00），自动采集→提交→刷新 `index.json`；也可在 Actions 页手动 `workflow_dispatch` |
| 本地兜底 | 手机端 Minis 定时任务「TVBox多仓周更」每周一 10:00 执行 `/var/minis/shared/scripts/tvbox-multi-update.sh`（CI 异常时也能把最新结果推上 GitHub） |

---

## 六、目录结构

| 文件 | 说明 |
|---|---|
| `tvbox-multi-repo.json` | **主订阅文件**，`urls` 多仓格式，影视仓/FongMi 直接导入 |
| `index.json` | 与主订阅文件同内容的别名，方便记忆 |
| `tvbox-full-configs.json` | 单仓完整配置列表（含 sites/lives/镜像地址），供普通 TVBox 壳挑选 |
| `report.md` | 每轮采集报告：上游状态、可用源、失效原因 |
| `state.json` | 完整探测结果（含每个源的错误信息），供二次分析 |
| `upstreams.json` | 上游多仓清单 + 镜像/探活参数配置 |
| `collect.py` | 采集器（纯 Python 标准库，可本地/CI 运行） |
| `.github/workflows/weekly.yml` | 每周自动采集工作流 |

本地运行：

```bash
git clone https://github.com/ShanguiL/tvbox-multi.git
cd tvbox-multi
python3 collect.py --out .
```

---

## 七、常见问题

- **导入后没有内容**：先确认壳支持哪种格式（`urls` 多仓 vs `sites` 单仓），再对照 `report.md` 确认该链接在本轮是否存活。
- **某个源时好时坏**：本仓库只做「本轮可访问」判定，不保证长期稳定；失效源会在下一轮周更自动剔除。
- **想扩充**：编辑 `upstreams.json` 加上游，本地跑一次验证后提交，CI 会继续维护。
