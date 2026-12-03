# 上游来源清单（upstreams.json 对照表）

> 本仓库的定位：**上游多仓只是“发现池”**。采集器把每个上游多仓展开成单仓，逐条探活、去重，只有通过的才会写进本仓库的 `tvbox-multi-repo.json`。所以本仓库本身就是一个「全部验证过的多仓」。

## 一、当前规模

| 项 | 数量 |
|---|---|
| 上游多仓清单 | 57 个（见 `upstreams.json` → `upstreams`） |
| 直连单仓（额外补充） | 18 个（`upstreams.json` → `directs`） |
| 展开后候选单仓 | 约 700 条 |
| 过滤门槛 | JSON 可解析 + `sites` ≥ 5 + 去重通过 |

首轮全量结果以 `report.md` 为准（每次周更刷新）。

## 二、上游多仓（发现池，节选）

| 名称 | 说明/地址 |
|---|---|
| 影视仓官方多仓 | https://gitlab.com/noimank/tvbox/-/raw/main/tvboxmuti.json |
| 影视仓官方多仓(GitHub镜像) | https://raw.githubusercontent.com/noimank/tvbox/master/tvboxmuti.json |
| 光影聚合多仓 | https://ztha.top/TVBox/GYCK.json |
| 威龙影视多仓 | http://tv.weidonglong.com/ysc5.json |
| 云星聚合多仓 | https://fastly.jsdelivr.net/gh/tv189ymail/ku2023@main/A1/ck.json |
| 拾光精选多仓 | https://raw.githubusercontent.com/xmbjm/xmbjm.github.io/main/ck.json |
| 小微精选多仓 | https://raw.githubusercontent.com/yigedashu/xwck/refs/heads/main/xwck.json |
| 小盒子精品多仓 | http://xhztv.top/DC.txt |
| 刘备综合多仓 | https://raw.liucn.cc/box/dm.txt |
| Kstore / 新微 / 牛虎 | 见 `upstreams.json` |
| 欧歌仓库 6/8/11 号 | https://raw.githubusercontent.com/tv189ymail/2023/main/CK/直流电/… |
| 夏夜多仓 / 多仓影视 / 多仓线路 | 见 `upstreams.json` |
| duocang 系列（cliya、hd9211、yutian81、ku2023、hebijunge、q309972108、dimaston…） | 见 `upstreams.json` |
| 官仓 / 自用仓库系列（TVBOX官仓、YM多仓、自用仓库、游魂主仓库…） | 见 `upstreams.json` |
| 含成人内容的仓库（如 guot55 黄仓库、18多仓） | 已保留，按需自行取舍 |

完整 57 条以 `upstreams.json` 为准。

## 三、直连单仓（`directs`）

已知质量较高的单仓直接作为候选，省一次展开：高天流云（js / XYQ / 0827）、心魔在线、香雅情、牛虎旗舰、猫友 meow、Clun、qist 0707、fswws、anbola、Nekopazo、lhw828、king4107 白菜、Alan IPTV、woniuxs、老刘线路、dongliTV。

## 四、识别规则

```jsonc
{ "urls":       [ { "name": "线路名", "url": "https://..." } ] }              // 影视仓/FongMi 多仓
{ "storeHouse": [ { "sourceName": "线路名", "sourceUrl": "https://..." } ] }  // 仓库格式
```

两种结构都会展开成候选单仓。

## 五、新增 / 移除上游

```json
{ "name": "新上游名", "url": "https://example.com/xxx.json" }
```

加入 `upstreams.json` 的 `upstreams` 数组（或 `directs` 数组），本地验证：

```bash
python3 collect.py --out .
head -40 report.md
```

确认能展开且探活正常后提交，CI 下一次周更自动继承。移除同理：删行即可，下一轮它展开的单仓自然消失。