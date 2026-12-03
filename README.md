# tvbox-multi · TVBox 多仓聚合源

自动采集上游多仓清单 → 展开每一条子源 → 探活 + 双重去重 → 每周自动更新并通过 jsDelivr 分发。

## 订阅地址（推荐 jsDelivr 镜像）

多仓聚合（影视仓 / FongMi `urls` 格式）：

- https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-multi-repo.json
- https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/index.json
- https://raw.githubusercontent.com/ShanguiL/tvbox-multi/main/tvbox-multi-repo.json

单仓完整配置列表（含每个源 sites/lives 数量与镜像地址）：

- https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/tvbox-full-configs.json

可用性报告：

- https://cdn.jsdelivr.net/gh/ShanguiL/tvbox-multi@main/report.md

## 工作机制

- `upstreams.json`：上游多仓清单（12 个公开多仓源），可自行增删。
- `collect.py`：采集器，纯标准库。
  1. 拉取上游清单，解析 `urls` / `storeHouse` 两种多仓格式。
  2. 展开得到全部子源候选。
  3. 逐条探活：HTTP 200 + JSON/JSONC 可解析 + 统计 `sites`/`api`/`lives`；GitHub raw 链接自动尝试 jsDelivr 与 gh-proxy 镜像；中文域名走 IDNA。
  4. 去重：URL 规范化（剥离协议、代理前缀、www、分支尾部斜杠）+ 内容指纹（sites key 集合 MD5）。
  5. 输出 `tvbox-multi-repo.json`、`tvbox-full-configs.json`、`report.md`、`state.json`。
- `.github/workflows/weekly.yml`：每周一 03:00 UTC（北京时间 11:00）自动采集并提交，也可手动触发。

## 本地运行

```bash
python3 collect.py --out .
```

## 目录

| 文件 | 说明 |
|---|---|
| `tvbox-multi-repo.json` | 多仓聚合订阅（`urls` 数组），影视仓/FongMi 直接导入 |
| `tvbox-full-configs.json` | 单仓完整配置元数据（sites/lives/镜像） |
| `report.md` | 本轮采集、探活、去重报告 |
| `state.json` | 完整探测结果（含失效原因），供增量分析 |
