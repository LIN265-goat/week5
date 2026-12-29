# Week 5 作业报告（Draft）

**项目 3 · 基于小车的二维激光雷达的建图与定位**  
**姓名：** 待填写　**学号：** 待填写　**日期：** 2026-12-25

> **输入说明**  
> 本预稿使用本人 Week4 的 `points_base.csv`（本包复制为 [`data/points_base.csv`](data/points_base.csv)，10 条射线，`beam_id=0..9`）与 Week4 安装记录 `../Week4/config.json`（激光原点 `(0.25,-0.05) m`、yaw `10°`）；扫描参数来自 `../Week4/scan.json`（10 束、0°–90°、步长 10°、量程 `[0.2,6.0] m`）。Week4 表已经是 `base_link`，Week5 不重复做外参变换。  
> `week5_laser.bag` 是 Week6 交接用的真实传感器数据，其外参 `(0.19,0,0.25)`/yaw `0.06 rad` 与 Week4 表不同，不参与 Week5 主图。

## 1. 网格与手算

| 网格参数 | 值 |
|---|---|
| 参考系 | `base_link` |
| 分辨率 | 0.05 m/格 |
| 留边 | 0.5 m |
| 原始点范围 | `x∈[-0.062567,2.613539]`，`y∈[-0.050000,2.095156]` |
| 左下角原点 | `(-0.60,-0.55)` |
| 宽×高 | 75×63（4,725 格） |
| 右上边界 | `(3.15,2.60)`，半开 |
| 映射 | `col=floor((x-origin_x)/res)`，`row=floor((y-origin_y)/res)`，`array[row,col]` |

x 对应列、y 对应行；x 向右、y 向上。逐轴核对 10 条束：起点最大轴向误差 0.025 m，命中点最大轴向误差 0.025 m，均不超过半格 0.025 m。激光原点 `(0.25,-0.05)` 恰在格角上，按半开区间归入 `(row 10,col 17)`；该格中心 `(0.275,-0.025)`，x/y 轴向误差都正好 0.025 m。12 项边界测试全部通过，包括左下角原点、负坐标内部点、`x<origin_x`/`y<origin_y` 的负索引、右上边界点、远负方向以及 `in_bounds(0,-1)` 等“负索引不绕回”的保护。

手算 beam 5（Week4 反算核对束）：激光系角度 `50°=0.872664626 rad`，距离 `2.349733209 m`；起点 `(0.25,-0.05)` → `(row 10,col 17)`，命中点 `(1.424866,1.984929)` → `(row 50,col 40)`；格心分别为 `(0.275,-0.025)`、`(1.425,1.975)`；轴向误差 `0.025/0.025`、`0.000134/0.009929 m`；路径 64 格。负车体坐标仍在地图内的例子：`(-0.313,-0.217)` → `(row 6,col 5)`，因为地图原点 `(-0.60,-0.55)` 比它更负；激光原点 y=-0.05、beam 9 的 x=-0.062567 也都是负坐标但在图内。

详见 [`results/base_0.05/grid_params.json`](results/base_0.05/grid_params.json)、[`beam_grid_table.csv`](results/base_0.05/beam_grid_table.csv)、[`boundary_tests.csv`](results/base_0.05/boundary_tests.csv)、[`handcheck_beam.json`](results/base_0.05/handcheck_beam.json)。

## 2. 概率更新与主图

采用 log-odds：先验 `p=0.5`；占用增量 `+0.8`；空闲增量 `-0.4`；裁剪 `[-4,+4]`，对应 `p∈[0.017986,0.982014]`；`p=1/(1+e^-log_odds)`。占用格与空闲格分开更新，保留 `log_odds`、`observed`、`n_free`、`n_hit` 四类数组；`observed=False` 的未知格与相抵但 `observed=True` 的格子可区分。建图按 `beam_id` 升序逐束插入。

遍历采用 Amanatides–Woo，从实际坐标出发，包含起点与终点；`path[:-1]` 加空闲、`path[-1]` 加一次占用；若起终同格，路径只有 1 格，只计一次命中。10 条真实束中起终同格为 0；独立空栅格上的合成同格测试为 `path_cells=1,n_free=0,n_hit=1,observed=True,p=0.689974`。

| 主图统计 | 数值 |
|---|---:|
| 总格数 / 已观测 / 未知 | 4,725 / 545 / 4,180 |
| 已观测比例 | 11.53% |
| 只有空闲 / 只有占用 / 两者都有 | 535 / 10 / 0 |
| 已观测且 p=0.5 | 0 |
| 逐格更新总次数 | 586 |
| 其中空闲 / 命中 | 576 / 10 |
| 重复访问（总访问−已观测） | 41 |
| 平均每已观测格访问次数 | 1.075 |
| 主图实际概率范围 | 0.017986–0.689974 |

多次经过同一格时，路径长度会重复计数。例如原点格 `(10,17)` 被 10 束经过，在已观测格中只算 1 格，但路径总长度里会出现 10 次；因此 586 次访问只对应 545 个已观测格，重复 41 次。覆盖统计应使用 `observed` 并集。主图只有 10 个命中格且每格只有一次命中，所以实际 `p_max=0.689974`，没有触及参数上限 0.982014；上限由边界测试验证。

主图见 [`figures/base/occupancy_map.png`](figures/base/occupancy_map.png)，beam 5 放大见 [`figures/base/checked_ray_zoom.png`](figures/base/checked_ray_zoom.png)：

![主占据栅格](figures/base/occupancy_map.png)

![beam 5 放大](figures/base/checked_ray_zoom.png)

逐格回查 beam 5 的 64 行记录在 [`checked_beam_5_updates.csv`](results/base_0.05/checked_beam_5_updates.csv)。起点格 `(10,17)` 本束前已有 5 次空闲证据 `l=-2.0,p=0.119203`，本束更新后 `l=-2.4,p=0.083173,n_free=6`；最后一步是命中格 `(50,40)`，该格此前未知，`l:0→0.8`、`p:0.5→0.689974`、`n_hit:0→1`。最后一行的 `kind=hit`，且该束只有一个 hit。

未知格总数为 4,180，全部满足 `log_odds=0`、`n_free=n_hit=0`、`observed=False`。主图没有自然相抵格；第 4 节在独立副本上构造一个 `1 hit + 2 free` 的合成相抵格，验证未知格与相抵格的区分。详见 [`unknown_cell_check.json`](results/base_0.05/unknown_cell_check.json)、[`same_cell_check.json`](results/base_0.05/same_cell_check.json)。

## 3. 读回与单束评分

地图用 `np.savez_compressed` 保存为 [`occupancy_grid.npz`](results/base_0.05/occupancy_grid.npz)，字段包括 `log_odds`、`probabilities`、`observed`、`n_free`、`n_hit`、`resolution`、`origin`、`width`、`height`、`reference_frame`、`prior/l_occ/l_free/l_min/l_max`、`p_min/p_max`；同时有 [`map_metadata.json`](results/base_0.05/map_metadata.json)。读回程序 [`src/readback_task3.py`](src/readback_task3.py) 以独立进程运行，`readback_check.json` 记录了独立 PID、时间、argv 和平台。

读回检查全部通过：几何与参数最大差 0.0；数组形状 `(63,75)`；保存的 `probabilities` 与 `log_odds` 重算最大差 0.0；未知格条件全部成立；已观测 545/未知 4,180 与 metadata 一致；已知范围（已观测包围盒）`x∈[-0.10,2.65]`、`y∈[-0.05,2.10]`；起终格表 10 行 0 不匹配、0 越界；路径 10 条 586 格、端点 0 不匹配；更新日志 586 条 = 576 free + 10 hit，`p` 重算差 0。`all_ok=true`。随后在内存副本上给未知格 `(0,0)` 加一次空闲并另存/重读，`roundtrip_save_reload_ok=true`。

单束评分使用 beam 5 的真实 64 格，定义 `score=p(hit)-mean(p(free))`；偏移为主图 `-0.10 m x,-0.10 m y`（`col-2,row-2`）：

| 位置 | 命中格 | p(hit) | mean(p(free)) | 空闲格使用/总数 | 空闲格未知 | score |
|---|---|---:|---:|---:|---:|---:|
| 原位置 | `(50,40)` | 0.689974 | 0.380003 | 63/63 | 0 | **0.309971** |
| 偏移 | `(48,38)` | 0.401312 | 0.380575 | 35/63 | 28 | **0.020737** |

未知命中/越界命中记无效（NaN）；未知空闲格跳过并计数，越界空闲格跳过并计数。评分使用同一幅建图观测，只能作自查，不能推断独立定位精度。对照见 [`beam_score_compare.csv`](results/base_0.05/readback/beam_score_compare.csv) 与 [`figures/base/beam_score_compare.png`](figures/base/beam_score_compare.png)：

![单束评分](figures/base/beam_score_compare.png)

## 4. 边界测试与分辨率复测（预稿摘要）

算法边界测试在独立副本上对未观测格 `(0,0)` 先施加 40 次命中，再施加 60 次空闲证据；不写回主图。40 次命中后 `p=0.982014,l=4`，第 5 次命中时饱和；第 20 次空闲更新（总第 60 步）到达 `p=0.017986,l=-4`；更新后 `observed=True`，计数为 `n_hit=40,n_free=60`。记录见 [`repeat_conflict.csv`](results/algorithm_boundary/repeat_conflict.csv) 与 [`repeat_conflict_summary.json`](results/algorithm_boundary/repeat_conflict_summary.json)。主图没有自然相抵格；同步构造的合成相抵格 `(0,1)` 经过 1 次命中 + 2 次空闲后 `l=0,p=0.5,observed=True,n_hit=1,n_free=2`，见 [`unknown_vs_conflict.json`](results/algorithm_boundary/unknown_vs_conflict.json)。

分辨率单变量复测只改 0.05→0.10 m/格，射线表、留边、更新参数、评分束和物理偏移不变；首轮保留在 `results/base_0.05`，复测在 `results/retest_0.10`：

| 项目 | 0.05 m/格 | 0.10 m/格 |
|---|---:|---:|
| 宽×高 / 总格数 | 75×63 / 4,725 | 38×32 / 1,216 |
| 已观测 / 未知 | 545 / 4,180 | 256 / 960 |
| beam 5 路径格数 | 64 | 33 |
| 原位置 score | 0.309971 | 0.339698 |
| 偏移 score | 0.020737 | 0.055742 |

两种分辨率下原位置评分都高于偏移位置；0.10 m/格下原位置分数略高，是因为粗格下空闲格均值从 0.380 降到 0.350（更多细格合并/未知格被跳过），命中格 p 仍是 0.690。分数不是跨分辨率可比的绝对指标。首轮完整保留，未覆盖。对照表见 [`results/comparison/resolution_compare.csv`](results/comparison/resolution_compare.csv)，图见 [`figures/compare/resolution_side_by_side.png`](figures/compare/resolution_side_by_side.png) 与 [`figures/compare/score_by_resolution.png`](figures/compare/score_by_resolution.png)。

## 5. 下一步与待补

- 终稿补充完整读回核对表、算法边界测试图、Week6 交接与现场信息占位。
- 若修改本人 Week4 表，覆盖 `data/points_base.csv`（必要时同步 `data/scan_meta.json`），重新运行 `python src/run_all.py`；不要改成从 bag 重建表。
- 姓名、学号、采集人、场地、墙角/通道/回访时段待人工补全。

主要文件：`src/`、`config/week5.json`、`data/points_base.csv`、`results/base_0.05/`、`results/retest_0.10/`、`figures/`、`logs/`。运行说明见 [`README.md`](README.md)；Week6 交接见 [`week6_handover.md`](week6_handover.md)。
