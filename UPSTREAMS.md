# 上游来源清单（upstreams.json 对照表）

采集器每一轮都从这里列出的公开多仓清单拉取子源。数量是 2026-12-03 实测值。

| # | 上游名称 | 子源数 | 格式 | 地址 |
|---|---|---|---|---|
| 1 | 影视仓官方多仓 | 15 | urls | https://gitlab.com/noimank/tvbox/-/raw/main/tvboxmuti.json |
| 2 | 影视仓官方多仓(GitHub镜像) | 15 | urls | https://raw.githubusercontent.com/noimank/tvbox/master/tvboxmuti.json |
| 3 | 光影聚合多仓 | 32 | urls | https://ztha.top/TVBox/GYCK.json |
| 4 | 威龙影视多仓 | 28 | urls | http://tv.weidonglong.com/ysc5.json |
| 5 | 云星聚合多仓 | 19 | storeHouse | https://fastly.jsdelivr.net/gh/tv189ymail/ku2023@main/A1/ck.json |
| 6 | 拾光精选多仓 | 56 | urls | https://raw.githubusercontent.com/xmbjm/xmbjm.github.io/main/ck.json |
| 7 | 小微精选多仓 | 16 | urls | https://raw.githubusercontent.com/yigedashu/xwck/refs/heads/main/xwck.json |
| 8 | 小盒子精品多仓 | 12 | urls | http://xhztv.top/DC.txt |
| 9 | 刘备综合多仓 | 11 | storeHouse | https://raw.liucn.cc/box/dm.txt |
| 10 | Kstore精选多仓 | 3 | storeHouse | https://12586.kstore.space/123.json |
| 11 | 新微精选多仓 | 3 | storeHouse | https://raw.githubusercontent.com/wxrjck/-YSC-/refs/heads/main/wx.json |
| 12 | 牛虎自用仓库 | 22 | storeHouse | https://raw.githubusercontent.com/niubihu1/tvbox/main/tv8.json |

## 识别规则

采集器解析上游文件时只看两个键：

```jsonc
{ "urls":       [ { "name": "线路名", "url": "https://..." } ] }   // 影视仓/FongMi 多仓格式
{ "storeHouse": [ { "sourceName": "线路名", "sourceUrl": "https://..." } ] } // 仓库格式
```

只要是这两种结构之一，就会被展开成候选子源逐条探活。

## 新增上游

编辑仓库根目录 `upstreams.json`：

```json
{ "name": "新上游名", "url": "https://example.com/xxx.json" }
```

然后本地验证：

```bash
python3 collect.py --out .
cat report.md | head -30
```

确认上游可达且条目被展开后提交；CI 的周一任务会自动重新采集并更新产物。

## 移除上游

直接从 `upstreams.json` 删除该行再提交即可；下一轮采集后它展开的子源会自动从输出中消失。
