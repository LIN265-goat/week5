# 输入数据说明

## 1. Week5 主输入：本人 Week4 表

| 项目 | 值 |
|---|---|
| 源文件 | `../Week4/points_base.csv` |
| 本包副本 | `data/points_base.csv` |
| SHA-256 | `5ab2247e0a75099a83b62697e3d55960a08246bc4318d6035a5be72a5f8b2263` |
| 行数 | 10 行，`beam_id=0..9`，全部有效 |
| 帧 | `base_link`（Week4 已转换，不再重复做外参） |
| 安装平移 | `(0.25, -0.05) m` |
| 安装偏航 | `+10°` |
| 原始扫描 | `../Week4/scan.json`：10 束，0°–90°，步长 10°，量程 `[0.2,6.0] m`，帧 `laser_link` |
| 来源说明 | `data/points_base_source.json` |

Week5 主图的射线起点固定为 `(0.25,-0.05)`，命中点是 `points_base.csv` 的 `hit_x_m/hit_y_m`。`data/scan_meta.json` 是从 `../Week4/scan.json` 换算出的角度/量程辅助信息；角度单位为弧度（0°–90°）。Week5 不重算 Week4 的正变换，也不重新过滤束。

如果修改了 Week4 的表或安装记录，请把新的 `points_base.csv` 覆盖到 `data/points_base.csv`，并按需更新 `data/scan_meta.json`，然后运行 `python src/run_all.py`。本包没有把 Week4 的 `points_laser.csv` 复制进来；Week5 只需要车体坐标系下的表。

## 2. Week6 交接数据：`week5_laser.bag`

| 项目 | 值 |
|---|---|
| 文件名 | `week5_laser.bag` |
| 本地路径 | `data/week5_laser.bag` |
| 大小 | 1,886,850 bytes |
| SHA-256 | `961d101ee025b1b41d6717b5cdd83a2308a0ecc31eb4096bd0c472318b8fcea8` |
| 来源 | 收到的 `项目3_Week5.zip`（课程组共享的原始录包；本地副本用于 Week6 交接核查） |
| bag 记录时间（UTC+8） | 2026-12-16 11:07:52.883 – 11:08:51.053 |
| `/scan` 时间覆盖（头时间戳） | 2026-12-16 11:07:52.815 – 11:08:50.882 |
| 话题 | `/scan` 582、`/odom` 5540、`/tf` 7568、`/tf_static` 3 |

这套 bag 的外参是 `base_link -> laser_frame` 平移 `(0.19,0,0.25) m`、yaw `+0.06 rad`，与 Week4 合成表的 `(0.25,-0.05) m`、yaw `10°` 不同。**Week5 主图不使用该 bag，也不使用它的 `/tf` 外参**；它只用于 `../week6_handover.md` 和 `../results/bag_inventory.json` 的交接核查。

`data/week5_laser.bag` 在 `.gitignore` 中，避免把二进制录包提交到个人仓库；从组内共享位置取同一文件放到这里即可。若要查看 bag 的逐帧统计或可选地把第 2 帧转成 542 束参考表，运行：

```powershell
python src/extract_beam_table.py --inventory-only --scan-index 2
# 仅审计：写 results/bag_inventory.json、results/bag_scan_selection.json、results/bag_scan_meta.json
# 若要生成 542 束参考表并替换主输入（不作为本次提交主结果）：
python src/extract_beam_table.py --scan-index 2
```

## 3. 文件清单

| 文件 | 含义 |
|---|---|
| `points_base.csv` | 本人 Week4 车体坐标射线表（10 行，Week5 主输入） |
| `points_base_source.json` | Week4 表、安装记录、扫描参数的来源说明 |
| `scan_meta.json` | Week4 扫描的角度/量程辅助元数据（弧度） |
| `week5_laser.bag` | Week6 交接用原始录包（本地副本，Git 忽略） |
| `README.md` | 本说明 |
