# tvbox-multi · TVBox 多仓聚合源

自动采集多仓/单仓 → 展开到**站点链接**级 → 逐条探活 + 去重 → 分成影视仓/直播仓，每周自动更新。

## 一、订阅地址（短链，手机无 VPN 实测 200）

| 用途 | 短链 | 原始地址 |
|---|---|---|
| **多仓入口（推荐，一个订阅=全部）** | https://tinyurl.com/26zxzywg | https://fastly.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-multi-repo.json |
| 影视仓 | https://tinyurl.com/24424cv2 | https://fastly.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-video.json |
| 直播仓 | https://tinyurl.com/296z64wg | https://fastly.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-live.json |
| 全量单文件 | https://tinyurl.com/2xt9lcaa | https://fastly.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-all.json |

> 短链由第三方服务（tinyurl）生成，永久性取决于该服务；原始地址为 jsDelivr 加速的 GitHub 内容，两者内容一致。
> 国内访问 jsDelivr / raw.githubusercontent 本身是通的（实测 0.8s），慢或打不开的是**源站**。

## 二、国内可用性标注

每个源都带「直连 / 需翻墙」标记（站名后缀 + `cn` 字段）：
- **直连**：国内移动网络实测 200
- **需翻墙**：国内不通、海外可访问（保留，方便有代理时用）
- **未标注**：新源还没在国内实测过

数据来自真机（手机关闭 VPN）逐源实测，存于 `cn-reachable.json`；采集时按它标注，不因国内不通而剔除海外可用的源。

自查方式（可在真机跑，刷新清单）：
```bash
sh check_cn.sh            # 产出 cn-reachable.json
```

## 三、采集与去重

- 上游：120 个多仓清单 + 18 个直连单仓（`upstreams.json`），每周自动发现新上游
- 展开到站点级后逐条验证：`api?ac=list` 必须 200 且返回真实列表
- 去重三层：URL 规范化 → `sites.key` 集合 MD5 → 列表内容相似度（Jaccard ≥0.85）
- 直播源：必须返回频道列表且 ≥20 个频道，且优先含电视类频道（CCTV/卫视/地方台）

## 四、自动更新

GitHub Actions 每周一 03:00 UTC（北京 11:00）自动采集、去重、探活、提交产物并刷新 CDN 缓存。

## 五、文件说明

| 文件 | 说明 |
|---|---|
| `tvbox-multi-repo.json` | 多仓入口（urls 格式，指向下面两个仓） |
| `tvbox-video.json` | 影视仓 |
| `tvbox-live.json` | 直播仓（含 `lives` 直播源） |
| `tvbox-all.json` | 单文件全量仓（影视 + 直播源） |
| `cn-reachable.json` | 国内直连可达性实测数据 |
| `check_cn.sh` | 国内可达性自查脚本 |
| `collect.py` | 采集器 |
| `report.md` | 每轮采集/探活报告 |
