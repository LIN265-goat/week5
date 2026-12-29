# Week 5 作业包｜用射线观测更新一块占据栅格

项目 3 · 基于小车的二维激光雷达的建图与定位

本目录实现了 Week5 的三项必做任务，并保留算法边界测试、分辨率单变量复测和 Week6 交接核查。**主输入是本人 Week4 的 `points_base.csv`（10 条射线，原始 `beam_id` 0–9）和 Week4 安装记录**；`week5_laser.bag` 只用于 Week6 交接核查，不参与 Week5 主图。

> **输入来源说明**  
> Week5 任务书要求读取本人 Week4 的 `points_base.csv`。本工作区 `../Week4/points_base.csv` 即为 Week4 车体坐标射线表（10 行，`beam_id=0..9`），安装记录在 `../Week4/config.json`（激光原点 `(0.25,-0.05) m`、yaw `10°`），扫描参数在 `../Week4/scan.json`（0°–90°、步长 10°、10 束、量程 `[0.2,6.0] m`）。本包把该表复制为 `data/points_base.csv`，并按其安装记录使用，**没有重新做外参变换**（Week4 表已经是 `base_link`）。  
> `week5_laser.bag` 是另一套真实传感器数据（`base_link -> laser_frame` 外参为 `(0.19,0,0.25)`、yaw `0.06 rad`），两套外参不同，不能混用。bag 只用于 `week6_handover.md` 的 `/scan`、`/odom`、`/tf`、`/tf_static` 交接核查。  
> 提交前请把报告文件名和正文中的 `team_姓名`、`姓名`、`学号` 换成真实信息。

## 1. 结果文件

| 内容 | 路径 |
|---|---|
| 作业报告（预稿） | [`team_姓名_week5_draft.md`](team_姓名_week5_draft.md) |
| 作业报告（终稿） | [`team_姓名_week5_final.md`](team_姓名_week5_final.md) |
| 任务书原文 | [`Week5任务要求.md`](Week5任务要求.md) |
| Week6 交接核查 | [`week6_handover.md`](week6_handover.md) |
| 本人 Week4 射线表（复制件） | [`data/points_base.csv`](data/points_base.csv) |
| Week4 输入来源/安装记录说明 | [`data/points_base_source.json`](data/points_base_source.json) |
| 原始录包（Week6 用） | [`data/week5_laser.bag`](data/week5_laser.bag) |
| 主图（0.05 m/格） | [`results/base_0.05/occupancy_grid.npz`](results/base_0.05/occupancy_grid.npz) |
| 主图指标 | [`results/base_0.05/map_stats.json`](results/base_0.05/map_stats.json) |
| 主图读回检查 | [`results/base_0.05/readback/readback_check.json`](results/base_0.05/readback/readback_check.json) |
| 分辨率复测 | [`results/retest_0.10/`](results/retest_0.10/) |
| 分辨率对照表 | [`results/comparison/resolution_compare.csv`](results/comparison/resolution_compare.csv) |
| 算法边界测试 | [`results/algorithm_boundary/`](results/algorithm_boundary/) |
| 运行日志 | [`logs/run_all.log`](logs/run_all.log) |

## 2. 已实现内容

- **任务 1**：读取 10 条 Week4 射线，统计起点/命中点范围，按 0.05 m/格 建立 75×63 栅格（4,725 格）；给出 `floor` 转换、格子中心反算、负坐标/越界保护、起终格对照表、手算束和 12 项边界测试。
- **任务 2**：自行实现 Amanatides–Woo 逐格线段遍历；空闲证据 `l_free=-0.4`、占用证据 `l_occ=+0.8`，log-odds 裁剪到 `[-4,+4]`；保存 `log_odds`、`observed`、`n_free`、`n_hit` 四类数组和逐格更新日志；输出未知/空闲/占用/观测相抵四色图。
- **任务 3**：`npz + json` 保存地图，另开 Python 进程读回；核对几何、参数、格号、观测标记、概率、路径和更新日志；用 beam 5 做原位置/偏移位置评分；在独立副本上做重复命中/相反证据的算法边界测试；以 0.10 m/格 从原表重建做单变量复测，首轮保留在 `results/base_0.05`。
- **Week6 交接**：从 `week5_laser.bag` 清点 `/scan`、`/odom`、`/tf`、`/tf_static` 的条数、时间覆盖、帧名和外参。
- **不依赖 ROS**：`src/rosbag_lite.py` 是纯 Python 的 ROS1 bag V2.0 读取器，包含 ROS1 消息反序列化和 LZ4 frame 解压；Week5 主任务只需要 `numpy` 和 `Pillow`。

## 3. 环境与复现

测试环境：

- Python 3.12.14
- numpy 2.3.5
- Pillow 12.3.0
- Windows 11

```powershell
cd Week5
python -m pip install -r requirements.txt
python src/run_all.py
```

`run_all.py` 依次运行 10 个步骤：自检、bag 交接清点、0.05 m 任务 1/2、另开进程读回与评分、算法边界测试、0.10 m 任务 1/2、0.10 m 读回、分辨率对照。完整日志写入 [`logs/run_all.log`](logs/run_all.log)，每一步的日志也在 `logs/` 下。测试环境约 2 s。

`bag 交接清点` 使用 `extract_beam_table.py --inventory-only`，只写 `results/bag_inventory.json`、`results/bag_scan_selection.json`、`results/bag_scan_meta.json`，不会覆盖 `data/points_base.csv` 或 `data/scan_meta.json`。

单独运行某一项：

```powershell
python src/run_task1.py --out-dir results/base_0.05
python src/run_task2.py --task1-dir results/base_0.05 --out-dir results/base_0.05 --figures-dir figures/base
python src/readback_task3.py --map-dir results/base_0.05 --out-dir results/base_0.05/readback --figures-dir figures/base
python src/run_boundary_tests.py --map-dir results/base_0.05 --out-dir results/algorithm_boundary --figures-dir figures/boundary
```

`readback_task3.py` 在 `run_all.py` 中是以独立子进程启动的；`logs/run_all.log` 的启动行记录主进程 PID，读回子进程的 PID 记录在 `results/base_0.05/readback/readback_check.json` 的 `process` 字段中。

## 4. 输入：本人 Week4 表与安装记录

### 4.1 主输入

| 项目 | 值 |
|---|---|
| 源文件 | `../Week4/points_base.csv`（本包复制到 `data/points_base.csv`） |
| 行数 | 10 行，`beam_id=0..9`，没有过滤掉的束 |
| 帧 | `base_link`（已经是车体坐标） |
| 安装平移 | `(0.25, -0.05) m` |
| 安装偏航 | `+10°`（朝向车体左侧偏 10°） |
| 原始扫描 | `../Week4/scan.json`：10 束，0°–90°，步长 10°，量程 `[0.2,6.0] m`，帧 `laser_link` |
| 来源说明 | [`data/points_base_source.json`](data/points_base_source.json) |

Week4 已经把 `laser_link` 转到了 `base_link`，所以 Week5 **不再重复做外参变换**；`base_link` 下每条射线的起点都是 `(0.25,-0.05)`，命中点是 Week4 表中的 `hit_x_m/hit_y_m`。本周的 `angle_rad` 辅助列由 `../Week4/scan.json` 的 0°+10°×beam_id 换算而来，不参与栅格/更新/评分。

### 4.2 为什么不是 bag 的 542 条束

`week5_laser.bag` 是一套真实传感器数据，`base_link -> laser_frame` 外参是 `(0.19,0,0.25) m`、yaw `0.06 rad`，与 Week4 合成表的安装记录 `(0.25,-0.05) m`、yaw `10°` 不同。任务书要求读取**本人 Week4 的 `points_base.csv` 与安装记录**，所以主图使用 Week4 的 10 条束；bag 不参与主图，只用于 Week6 交接核查。`data/points_base_source.json` 和 `week6_handover.md` 都写明了这个边界。

### 4.3 换回 bag 生成表（可选）

如果希望用 bag 的第 2 帧 `/scan` 生成一张 542 束的参考表：

```powershell
python src/extract_beam_table.py --scan-index 2
```

或者把 `config/week5.json` 的 `input.reconstruct_points_from_bag` 设为 `true` 后运行 `python src/run_all.py`。此时会覆盖 `data/points_base.csv`、`data/scan_meta.json`（以及 `data/scan_selection.json`），主图会变成 542 束、约 20 万格的版本；这与本报告使用的本人 Week4 表不同。**提交 Week5 作业时保持 `reconstruct_points_from_bag=false`**。

## 5. 目录结构

```text
Week5/
├─ README.md
├─ requirements.txt
├─ .gitignore
├─ week6_handover.md
├─ team_姓名_week5_draft.md
├─ team_姓名_week5_final.md
├─ Week5任务要求.md
├─ config/
│  └─ week5.json
├─ data/
│  ├─ points_base.csv
│  ├─ points_base_source.json
│  ├─ scan_meta.json
│  ├─ week5_laser.bag
│  └─ README.md
├─ src/
│  ├─ rosbag_lite.py
│  ├─ week5_core.py
│  ├─ week5_io.py
│  ├─ viz.py
│  ├─ extract_beam_table.py
│  ├─ run_task1.py
│  ├─ run_task2.py
│  ├─ readback_task3.py
│  ├─ run_boundary_tests.py
│  ├─ compare_resolutions.py
│  ├─ selftest.py
│  └─ run_all.py
├─ results/
│  ├─ bag_inventory.json
│  ├─ bag_scan_selection.json
│  ├─ bag_scan_meta.json
│  ├─ base_0.05/
│  │  ├─ grid_params.json
│  │  ├─ beam_grid_table.csv
│  │  ├─ boundary_tests.csv
│  │  ├─ handcheck_beam.json
│  │  ├─ occupancy_grid.npz
│  │  ├─ map_metadata.json
│  │  ├─ map_stats.json
│  │  ├─ unknown_cell_check.json
│  │  ├─ same_cell_check.json
│  │  ├─ ray_paths.npz
│  │  ├─ ray_updates.npz
│  │  ├─ beam_summary.csv
│  │  ├─ checked_beam_5_updates.csv
│  │  ├─ checked_beam_5_summary.json
│  │  ├─ most_visited_cells.csv
│  │  └─ readback/
│  ├─ retest_0.10/
│  ├─ algorithm_boundary/
│  └─ comparison/
├─ figures/
│  ├─ base/
│  ├─ retest/
│  ├─ boundary/
│  └─ compare/
└─ logs/
```

## 6. 主要参数与口径

- 参考系：`base_link`
- 主分辨率：0.05 m/格；复测：0.10 m/格
- 四周留边：0.5 m
- 主图左下角原点：`(-0.60, -0.55)`，宽 75、高 63，共 4,725 格
- 索引：`col = floor((x-origin_x)/res)`、`row = floor((y-origin_y)/res)`，数组为 `array[row, col]`
- 网格半开：`[origin, origin + size*res)`
- 先验：`p=0.5`（log-odds=0）
- 占用证据：`+0.8`（单次后 `p=0.689974`）
- 空闲证据：`-0.4`（单次后 `p=0.401312`）
- log-odds 裁剪：`[-4, +4]`，对应 `p∈[0.017986, 0.982014]`
- 主图实际观测概率：`[0.017986, 0.689974]`；命中格都只有一次命中，未触及上界；上界由算法边界测试验证
- 更新顺序：按 `beam_id` 升序逐束；每束先更新经过格（空闲），再单独更新命中格（占用）；起终同格只计一次占用
- 观测标记：`observed` 独立于概率；未知格与证据相抵格都可以是 `p=0.5`，但 `observed` 和 `n_free/n_hit` 不同
- 单束评分：`score = p(hit) - mean(p(free))`，命中格和空闲格用同一束真实计算出的格号；偏移量为整数格（主图 `-0.10 m x, -0.10 m y` = -2 列、-2 行）
- 未知/越界评分策略：命中格未知或越界记为无效（NaN）；空闲格未知或越界跳过并计数，不当作空闲证据
- 分辨率复测：只改分辨率，射线表、留边、更新参数、评分束和物理偏移不变；首轮目录不覆盖

## 7. 核对入口

- 核心算法自检：`logs/selftest.json`（10/10 通过）
- 任务 1 边界测试：`results/base_0.05/boundary_tests.csv`（12 项全部通过）
- 任务 2 同格检查：`results/base_0.05/same_cell_check.json`
- 任务 2 未知格检查：`results/base_0.05/unknown_cell_check.json`
- 读回全量检查：`results/base_0.05/readback/readback_check.json`（`all_ok=true`）
- 读回后可继续更新：`results/base_0.05/readback/readback_can_update.json`（另存/重读通过）
- 算法边界测试：`results/algorithm_boundary/repeat_conflict_summary.json` 与 `repeat_conflict.csv`
- 分辨率对照：`results/comparison/resolution_compare.csv`
- Week6 交接：`week6_handover.md`、`results/bag_inventory.json`
- 运行日志：`logs/run_all.log`

报告只使用相对路径引用图表，图像文件都在 `figures/` 下。
