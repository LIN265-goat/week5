# Week 5 作业报告（Final）

**项目 3 · 基于小车的二维激光雷达的建图与定位**  
**姓名：** 待填写　**学号：** 待填写　**日期：** 2026-12-25

> **输入说明**  
> Week5 任务书要求读取本人 Week4 的 `points_base.csv` 与安装记录。本人 Week4 目录下的 `points_base.csv` 即为车体坐标射线表（10 行，`beam_id=0..9`），本包复制为 [`data/points_base.csv`](data/points_base.csv)；安装记录在 Week4 的 `config.json`（激光原点 `(0.25,-0.05) m`、yaw `10°`），扫描参数在 Week4 的 `scan.json`（10 束、0°–90°、步长 10°、量程 `[0.2,6.0] m`）。Week4 表已经是 `base_link` 坐标，**Week5 不重复做外参变换**。  
> `week5_laser.bag` 是另一套真实传感器数据（`base_link -> laser_frame` 外参 `(0.19,0,0.25) m`、yaw `0.06 rad`），两套外参不同，不能混用。**bag 不参与 Week5 主图**，只用于第 6 节的 Week6 交接核查。  
> 报告文件名和正文中的 `team_姓名`、`姓名`、`学号` 是占位符，提交前请替换。

## 0. 结果摘要

| 项目 | 结果 |
|---|---|
| 输入射线 | 10 条有效束（Week4 表，`beam_id=0..9`）；安装 `(0.25,-0.05) m`、yaw `10°`；扫描 0°–90°、步长 10° |
| 主网格 | `base_link`，0.05 m/格，75×63，共 4,725 格，左下角原点 `(-0.60, -0.55)` |
| 观测统计 | 已观测 545 格（11.53%），未知 4,180 格（88.47%） |
| 更新累计 | 586 次逐格更新：空闲 576、命中 10；去重后 545 个已观测格，另有 41 次重复访问 |
| 概率范围 | 参数裁剪区间 `[0.017986, 0.982014]`；主图实际 `[0.017986, 0.689974]`（命中格均只有一次命中，未触上界） |
| 读回 | 另开 Python 进程读回；几何、参数、格号、观测范围、概率、路径、更新日志全部通过 |
| 单束评分（beam 5） | 原位置 `0.309971`，偏移 `-0.10 m x, -0.10 m y` 后 `0.020737` |
| 算法边界测试 | 40 次命中 → `p=0.982014`；再 60 次空闲 → `p=0.017986`；更新后 `observed=True` |
| 分辨率复测 | 0.10 m/格：38×32=1,216 格，已观测 256；同束路径 64→33 格；原/偏评分 0.310/0.021→0.340/0.056 |

主图是**单帧/单张 Week4 表的 `base_link` 局部栅格**，不是全局 SLAM 地图；单束评分使用建图观测做自查，不能据此推断独立定位精度。

## 1. 输入与安装记录

### 1.1 Week4 表

| 项目 | 值 |
|---|---|
| 源文件 | `../Week4/points_base.csv`（本包复制为 `data/points_base.csv`） |
| 行数 | 10 行，`beam_id=0..9`，全部有效 |
| 帧 | `base_link`（已经是车体坐标） |
| 安装平移 | `(0.25, -0.05) m` |
| 安装偏航 | `+10°`（向左偏 10°） |
| 源扫描 | `../Week4/scan.json`：10 束，首角 0°，步长 10°，0°–90°，量程 `[0.2,6.0] m`，帧 `laser_link` |
| 来源说明 | [`data/points_base_source.json`](data/points_base_source.json) |

Week4 的 `points_base.csv` 已经把 `laser_link` 转到 `base_link`，所以 Week5 每条射线的起点直接是 `(0.25,-0.05)`，命中点是表中的 `hit_x_m/hit_y_m`。本报告的手算角度和量程辅助列来自 `../Week4/scan.json`（0°+10°×beam_id，弧度换算）；它们不参与栅格、更新和评分。

### 1.2 为什么主图不用 bag

`week5_laser.bag` 的 `base_link -> laser_frame` 外参是 `(0.19,0,0.25) m`、yaw `0.06 rad`，与 Week4 合成表的 `(0.25,-0.05) m`、yaw `10°` 不同；它是 Week6 交接用的真实传感器录包，不是 Week4 表的数据源。任务书要求读取**本人 Week4 的 `points_base.csv` 与安装记录**，所以主图使用 10 条 Week4 射线。bag 只用于 `week6_handover.md` 和 `results/bag_inventory.json` 的 `/scan`、`/odom`、`/tf`、`/tf_static` 核查。

### 1.3 输入文件

- 主输入：[`data/points_base.csv`](data/points_base.csv)（10 行）
- 输入来源：[`data/points_base_source.json`](data/points_base_source.json)
- 扫描辅助参数：[`data/scan_meta.json`](data/scan_meta.json)
- Week6 bag：[`data/week5_laser.bag`](data/week5_laser.bag)
- bag 清点：[`results/bag_inventory.json`](results/bag_inventory.json)

## 2. 任务 1：把实际射线转换到网格

### 2.1 网格参数

| 项目 | 值 |
|---|---|
| 参考系 | `base_link` |
| 分辨率 | 0.05 m/格 |
| 四周留边 | 0.5 m |
| 原始点范围 | `x∈[-0.062567, 2.613539]`，`y∈[-0.050000, 2.095156]` |
| 加留边后范围 | `x∈[-0.562567, 3.113539]`，`y∈[-0.550000, 2.595156]` |
| 左下角原点 | `(-0.60, -0.55)`（浮点值 `-0.6000000000000001, -0.55`） |
| 宽×高 | 75×63（x 方向 75 列，y 方向 63 行） |
| 总格数 | 4,725 |
| 右上边界 | `(3.15, 2.60)`，半开区间，边界点本身越界 |
| 坐标映射 | `col = floor((x-origin_x)/res)`，`row = floor((y-origin_y)/res)`，存储为 `array[row, col]` |
| 格子中心反算 | `origin + (index+0.5)*res`；格 (0,0) 中心为 `(-0.575, -0.525)` |

原点与尺寸的取法：

```text
origin_x = floor((x_min - margin) / res) * res
origin_y = floor((y_min - margin) / res) * res
width    = floor((x_max + margin - origin_x) / res) + 1
height   = floor((y_max + margin - origin_y) / res) + 1
```

x 对应列、y 对应行；x 向右、y 向上。数组第 0 行是最南（y 最小）的一行，第 0 列是最西（x 最小）的一列。画图时把行翻转后再显示，保证 y 向上。

### 2.2 转换代码与逐轴核对

核心转换在 [`src/week5_core.py`](src/week5_core.py) 的 `GridSpec.xy_to_cell`、`GridSpec.cell_center`、`GridSpec.in_bounds`：

```python
col = int(math.floor((x - self.origin_x) / self.resolution))
row = int(math.floor((y - self.origin_y) / self.resolution))
```

- 先算 `row/col`，再做 `0 <= row < height and 0 <= col < width` 判断；越界不访问数组，负索引不会被 NumPy 当成“从尾部取”。
- 半开区间 `[origin, origin+size*res)`：`x=origin_x` 落在列 0，`x=x_max` 落在列 `width`，所以右上边界点本身判为越界。
- 逐轴核对 10 条束：起点最大轴向误差 `0.025 m`，命中点最大轴向误差 `0.025 m`，均不超过半格 `0.025 m`。激光原点 `(0.25,-0.05)` 恰在格角上（x 方向 17 格、y 方向 10 格），按 `floor` 归入 `(row 10, col 17)`；该格中心 `(0.275,-0.025)`，x/y 两个轴向误差都正好 0.025 m，属于“≤半格”的临界情况。
- 10 条束中，起点格与命中格相同的条数为 **0**；完整起终格对照表见 [`results/base_0.05/beam_grid_table.csv`](results/base_0.05/beam_grid_table.csv)。

> 浮点边界说明：若坐标恰好落在格线上，`floor` 的浮点结果可能落在左侧/下侧格；两侧格心距离都不超过半格，判据仍成立。本报告手算和边界测试中的“负坐标内部点”特意选了不在格线上的 `(-0.313,-0.217)`。

### 2.3 手算一束：beam 5

beam 5 是 Week4 的反算核对束（50°，左墙），用它做 Week5 手算与评分，便于与 Week4 记录衔接。

| 项目 | 数值 |
|---|---|
| `beam_id` | 5 |
| 激光系角度 | `0° + 5×10° = 50° = 0.872664626 rad` |
| 距离 | `range = 2.349733209 m` |
| 起点（`base_link`） | `(0.25, -0.05)` |
| 命中点（`base_link`） | `(1.424866, 1.984929)` |
| 起点格 | `(row 10, col 17)`；格心 `(0.275,-0.025)`；轴向误差 `0.025 / 0.025 m` |
| 命中格 | `(row 50, col 40)`；格心 `(1.425,1.975)`；轴向误差 `0.000134 / 0.009929 m` |
| 逐格路径 | 64 格（含起点与命中点） |
| 是否起终同格 | 否 |

手算过程：

```text
起点 x: (0.25 - (-0.60)) / 0.05 = 17.0  -> col 17
起点 y: (-0.05 - (-0.55)) / 0.05 = 10.0 -> row 10
命中 x: (1.424866 - (-0.60)) / 0.05 = 40.497 -> col 40
命中 y: (1.984929 - (-0.55)) / 0.05 = 50.699 -> row 50
```

**负的车体坐标何时仍在地图内？** 地图左下角原点比 0 更负（x 方向 -0.60，y 方向 -0.55），所以 `x<0` 或 `y<0` 的 `base_link` 区域仍可能在地图内。例如 `(-0.313,-0.217)`：

```text
col = floor((-0.313 + 0.60)/0.05) = 5
row = floor((-0.217 + 0.55)/0.05) = 6
```

该点 `in_bounds=True`。相反，若 x 或 y 小于地图原点（例如 `x < -0.60`），列号变成 -1 或更小，必须判越界；代码不会把这个 -1 交给 NumPy 去绕回最后一列。激光原点 y=-0.05、beam 9 的 x=-0.062567 都是负坐标但仍在地图内的例子。手算记录在 [`results/base_0.05/handcheck_beam.json`](results/base_0.05/handcheck_beam.json)。

### 2.4 边界测试

[`results/base_0.05/boundary_tests.csv`](results/base_0.05/boundary_tests.csv) 共 12 项，全部通过：

| 测试 | 输入 | 结果 | 说明 |
|---|---|---|---|
| 左下角原点 | `(-0.60, -0.55)` | `(0, 0)`，在界内 | 原点角点属于第 0 格 |
| 负坐标内部点 | `(-0.313, -0.217)` | `(row 6, col 5)`，在界内 | 负坐标不等于越界 |
| x 小于原点 | `origin_x - 1e-9, origin_y+1` | `col=-1`，越界 | 负列不能取数组尾部 |
| y 小于原点 | `origin_x+1, origin_y-1e-9` | `row=-1`，越界 | 负行不能取数组尾部 |
| 右上边界内 | `(x_max-1e-9, y_max-1e-9)` | `(62, 74)`，在界内 | 最右上合法格 |
| 右上边界点 | `(x_max, y_max)` | `(63, 75)`，越界 | 半开区间 |
| 右上边界外 | `(x_max+1e-9, y_max+1e-9)` | `(63, 75)`，越界 | 不绕回 |
| 右越界、y 在界内 | `(x_max, origin_y+1)` | `(row 20, col 75)`，越界 | 单轴越界 |
| 上越界、x 在界内 | `(origin_x+1, y_max)` | `(row 63, col 20)`，越界 | 单轴越界 |
| 远负方向 | `(origin_x-10.0123, origin_y-10.0171)` | `(-201, -201)`，越界 | 远负不绕回 |
| 负一索引保护 | `(origin_x-1e-9, origin_y+1)` | `col=-1（row 20）`，越界 | 访问前判断 |
| `in_bounds` 保护 | `col=-1/width`、`row=-1/height` | 均为 False | 见 `grid_params.json` 的 `wrap_guard` |

边界测试还检查了 `spec.in_bounds(0,-1)`、`in_bounds(0,width)`、`in_bounds(-1,0)`、`in_bounds(height,0)` 全部为 False。因此边界外格不可能绕到数组另一端。

### 2.5 任务 1 自查

- [x] 网格参数、原点、宽高、总格数、x/y 行列映射已写明；
- [x] `floor` 转换、格心反算、负方向/右上边界/越界判断在代码中先于数组访问；
- [x] 按 10 条实际束生成起终格对照表，保留原始 `beam_id`；
- [x] 逐轴最大误差 0.025/0.025 m ≤ 半格 0.025 m；
- [x] 12 项边界测试全部通过；
- [x] 手算 beam 5，并说明负车体坐标何时仍在地图内。

## 3. 任务 2：实现概率更新

### 3.1 更新方法

采用 **log-odds 占据栅格**：

| 参数 | 值 |
|---|---|
| 先验 | `p0=0.5`，`log_odds0=0` |
| 占用证据 | `l_occ=+0.8`；单次后 `p=1/(1+e^-0.8)=0.689974` |
| 空闲证据 | `l_free=-0.4`；单次后 `p=1/(1+e^0.4)=0.401312` |
| log-odds 上下限 | `[-4, +4]`，对应 `p_min=0.017986`、`p_max=0.982014` |
| 概率换算 | `p = 1/(1+exp(-log_odds))` |
| 更新 | `log_odds := clip(log_odds + delta, l_min, l_max)` |

选择理由：`+0.8/-0.4` 是简单的逆传感器模型，占用证据大约是空闲证据的两倍；差值 0.4 的两倍恰好等于一次命中，因此“1 次命中 + 2 次空闲”可以精确相抵，便于演示 `observed` 标记与“概率回到 0.5”不是同一件事。限制到 `[-4,+4]` 是为了避免重复证据让概率变成 0/1，同时保留明显的饱和。这里的增量是课程实验参数，不宣称为经过标定的真实传感器模型。

四类数组：`log_odds`（float64）、`observed`（bool）、`n_free`（int32）、`n_hit`（int32）。“从未观测”和“证据相抵”是两回事：未知格 `observed=False`，`log_odds=0`，`n_free=n_hit=0`；相抵格 `observed=True`，`log_odds` 也可能为 0，但计数数组保留了证据历史。

### 3.2 逐格遍历与同格处理

遍历在 [`src/week5_core.py`](src/week5_core.py) 的 `traverse_segment_cells` 中自行实现，采用 Amanatides–Woo 网格步进：

- 从起点所在格开始，按实际起点/终点坐标计算与网格线的交点参数，逐步推进到终点格；**起点和终点都包含**；
- 线段恰好经过网格角点时，x、y 两个方向同时进格（`t_max_x` 与 `t_max_y` 在 `eps=1e-12` 内相等时同时步进）；
- 更新一束时，`path[:-1]` 全部加空闲证据，`path[-1]` 单独加一次占用证据；
- 如果起点格和终点格相同，`path` 只有 1 格，只对命中格加一次占用证据，不加空闲证据；
- 访问任何数组前先做 `in_bounds` 判断；越界抛异常，不把负索引传入数组；
- 建图时按 `beam_id` 升序逐束插入（`run_task2.py` 先排序）；源表本身也按原始束号升序写出。

`checked_beam_5_updates.csv` 的最后一行 `kind=hit`，且该束只有 1 个 hit 步骤；`checked_beam_5_summary.json` 记录 `last_step_is_hit=true`、`hit_appears_once=true`。10 条真实束中 `start_equals_end` 的数量为 0。

独立同格测试使用一块空栅格和同一格内两点 `(cx±0.1*res, cy±0.1*res)`：`path_cells=1`、`n_free=0`、`n_hit=1`、`observed=True`、`p=0.689974`。测试记录在 [`results/base_0.05/same_cell_check.json`](results/base_0.05/same_cell_check.json)。

### 3.3 建图统计

| 统计项 | 数值 |
|---|---:|
| 总格数 | 4,725 |
| 已观测格 | 545（11.53%） |
| 未知格 | 4,180（88.47%） |
| 只有空闲证据 | 535 |
| 只有占用证据 | 10 |
| 两种证据都有 | 0 |
| 已观测且 `p=0.5`（精确相抵） | 0 |
| 逐格更新总次数（射线访问总长度） | 586 |
| 其中空闲更新 | 576 |
| 其中命中更新 | 10 |
| 重复访问（总访问 − 已观测格） | 41 |
| 平均每已观测格访问次数 | 1.075 |
| 观测概率最小/最大 | 0.017986 / 0.689974 |
| 概率 <0.5 / =0.5 / >0.5（已观测） | 535 / 0 / 10 |
| 起终同格束数 | 0 |

**为什么不能把各束遍历长度直接相加当已观测格数？** 每条射线的 `path_cells` 是“这束线经过的格子数”，不同射线会经过同一格。总访问次数 586 是带重复的计数；去重后的已观测格只有 545，重复访问 41 次。最明显的例子是激光原点格 `(row 10, col 17)`：10 束都从这里出发，所以它被访问 10 次，但在“已观测格”里只算 1 格。其 log-odds 已由 10 次空闲证据饱和到 -4，概率 0.017986。若把 10 束的路径长度相加，会把这种公共格重复计算。

注：主图只有 10 个命中格，每个命中格只有一次命中，所以主图实际 `p_max=0.689974`，没有触及参数上限 0.982014；参数上限由第 4.5 节的算法边界测试验证。

### 3.4 占据图

主图（0.05 m/格，`base_link`，10 束）见 [`figures/base/occupancy_map.png`](figures/base/occupancy_map.png)：

![0.05 m/格占据栅格](figures/base/occupancy_map.png)

颜色：未知灰、空闲白、占用黑、已观测但证据相抵蓝；红线是所查 beam 5，蓝点为激光原点，红点为命中点。图题写明 10 束、75×63、已观测 545/未观测 4,180；x 向右、y 向上。图例中的蓝色“相抵”项在主图内没有实际格，主图的相抵格数为 0；相抵格由 4.5 节独立副本构造。地图外观只用于自查，不作排名。

beam 5 的逐格放大见 [`figures/base/checked_ray_zoom.png`](figures/base/checked_ray_zoom.png)：

![beam 5 逐格放大](figures/base/checked_ray_zoom.png)

放大区域为 `x∈[-0.25, 1.95) m, y∈[-0.55, 2.50) m`；橙色框是 64 个被遍历的格子，红线是理论射线。终点落在黑色占用格上。由于这是先建的 0.05 m 地图，放大图中还保留着其他射线的空闲/占用证据。

### 3.5 回查一束的逐格数值

完整 64 行（step 0..63）见 [`results/base_0.05/checked_beam_5_updates.csv`](results/base_0.05/checked_beam_5_updates.csv)；摘录：

| step | row | col | kind | l_before | p_before | l_after | p_after | n_free_after | n_hit_after |
|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|
| 0 | 10 | 17 | free | -2.000000 | 0.119203 | -2.400000 | 0.083173 | 6 | 0 |
| 1 | 11 | 17 | free | -0.400000 | 0.401312 | -0.800000 | 0.310026 | 2 | 0 |
| 2 | 11 | 18 | free | -1.200000 | 0.231475 | -1.600000 | 0.167982 | 4 | 0 |
| 30 | 29 | 28 | free | 0.000000 | 0.500000 | -0.400000 | 0.401312 | 1 | 0 |
| 62 | 49 | 40 | free | 0.000000 | 0.500000 | -0.400000 | 0.401312 | 1 | 0 |
| 63 | 50 | 40 | **hit** | 0.000000 | 0.500000 | 0.800000 | 0.689974 | 0 | 1 |

解读：

- 起点格 `(10,17)` 在本束之前已有 5 次空闲证据，`l=-2.0,p=0.119203`；本束再加一次空闲后 `l=-2.4,p=0.083173`，`n_free` 变 6。它还没有饱和，所以这一次更新确实改变了概率。
- 命中格 `(50,40)` 在本束之前是未知格（`l=0,p=0.5,n_free=n_hit=0`）；本束只在最后一步给它加一次占用证据，变为 `l=0.8,p=0.689974,n_hit=1`。
- 每一步的 `p_before/p_after` 与 `l_before/l_after` 可由 `p=1/(1+e^-l)` 反算；全量 586 条更新在 [`results/base_0.05/ray_updates.npz`](results/base_0.05/ray_updates.npz)，每束路径见 [`results/base_0.05/ray_paths.npz`](results/base_0.05/ray_paths.npz)。
- 终点处理：最后一行的 `kind=hit`，且该束只有这一个 hit；不存在“先当空闲再加占用”或“终点重复计一次”的情况。

### 3.6 同格检查、未知格检查与相抵格

**同格检查**：10 条真实束中没有起终同格的束；独立空栅格上的合成同格射线只计一次命中（见 3.2）。

**未知格检查**：`unknown_cell_check.json` 记录：

| 检查 | 值 |
|---|---|
| 未知格总数 | 4,180 |
| 所有未知格是否 `log_odds=0` | true |
| 所有未知格是否 `n_free=n_hit=0` | true |
| 所有未知格是否 `observed=False` | true |
| 未知格示例 `(row 0,col 0)` | `observed=False`，`l=0`，`p=0.5`，`n_free=n_hit=0` |
| 主图自然相抵格 | 无（0 个） |

主图**没有**自然相抵格：10 个命中格都只加了一次命中，没有格子同时收到自由和占用证据。这不影响规则本身：4.5 节在独立副本上对未知格 `(0,1)` 施加 1 次命中 + 2 次空闲，得到 `l=0,p=0.5,observed=True,n_hit=1,n_free=2`，说明保留 `observed` 和计数就能把“从没观测过”与“观测过但证据相抵”区分开。示意图见 [`figures/boundary/unknown_vs_conflict.png`](figures/boundary/unknown_vs_conflict.png)：

![未知格与证据相抵格](figures/boundary/unknown_vs_conflict.png)

### 3.7 任务 2 自查

- [x] 线段遍历包含起点与终点；角点/起终同格有单独处理；
- [x] 经过格加空闲、命中格单独加占用；起终同格只计一次命中；
- [x] 四类数组和上下限、概率换算已保存；
- [x] 逐束插入，occupancy 图按实际坐标方向绘制，区分未知/空闲/占用/相抵，并标出 beam 5；
- [x] 逐格回查 beam 5 的 64 行记录，核对终点；
- [x] 统计已观测/未知格，并解释为什么不能把路径长度直接相加；
- [x] 同格检查、未知格检查、相抵格构造均有文件。

## 4. 任务 3：读回栅格并做单束评分

### 4.1 保存格式

[`src/week5_core.py`](src/week5_core.py) 的 `save_map` 用 `numpy.savez_compressed` 保存，`np.load(..., allow_pickle=False)` 读回。`occupancy_grid.npz` 包含：

| 字段 | 内容 |
|---|---|
| `log_odds` | float64，形状 `(63,75)` |
| `probabilities` | float64，`p=1/(1+e^-log_odds)` |
| `observed` | bool |
| `n_free`、`n_hit` | int32 证据计数 |
| `resolution`、`origin`、`width`、`height`、`margin_m` | 几何 |
| `reference_frame` | `base_link` |
| `prior`、`l_occ`、`l_free`、`l_min`、`l_max` | 更新参数 |
| `p_min`、`p_max` | 概率上下限 |

同时保存 [`map_metadata.json`](results/base_0.05/map_metadata.json)：参考系、原点、尺寸、分辨率、更新参数、数组说明、已观测/未知数量、几何和文件名。读回程序是 [`src/readback_task3.py`](src/readback_task3.py)，它是独立进程；`run_all.py` 用 `subprocess` 启动它，`readback_check.json` 的 `process` 字段记录了该子进程的 PID、Python 版本、平台、脚本、工作目录、argv 和时间。

### 4.2 另开进程读回结果

`results/base_0.05/readback/readback_check.json` 的全部检查：

| 检查 | 结果 |
|---|---|
| 几何：resolution/origin/width/height/frame 与 metadata 一致 | max_abs_diff=0.0，true |
| 更新参数：prior/l_occ/l_free/l_min/l_max 一致 | max_abs_diff=0.0，true |
| 数组形状与 dtype | 均为 `(63,75)`；float64/bool/int32 正确 |
| 保存的 `probabilities` 对 `log_odds` 重算 | max_abs_diff=0.0 |
| 概率范围 | `[0.017986,0.689974]`；参数上下限 `[0.017986,0.982014]`，主图未触上界 |
| 未知格检查 | `log_odds=0`、计数=0、`observed=False` 全部成立 |
| 已观测/未知计数 | 545 / 4,180，与 metadata 一致 |
| 已知范围（已观测格包围盒） | row 10..52、col 10..64；`x∈[-0.10,2.65] m`，`y∈[-0.05,2.10] m` |
| 起终格表 | 10 行，0 个格号不匹配，0 个越界 |
| 路径 | 10 条，586 个格，端点不匹配 0，全部在界内 |
| 更新日志 | 586 条 = 576 free + 10 hit；`p` 重算差 0；行列都在界内 |
| 总体 `all_ok` | **true** |

“已知范围”用已观测格的包围盒表示；全图范围是 `x∈[-0.60,3.15]`、`y∈[-0.55,2.60]`，二者不同是因为四周留了空白未知格。

### 4.3 读回后继续更新

在内存副本上继续更新并另存/重读（不覆盖提交的 `occupancy_grid.npz`），见 [`readback_can_update.json`](results/base_0.05/readback/readback_can_update.json)：

| 操作 | before | after |
|---|---|---|
| 未知格 `(0,0)` 加 1 次空闲 | `observed=False, l=0, p=0.5, n_free=0` | `observed=True, l=-0.4, p=0.401312, n_free=1` |
| 另存/重读 | — | `roundtrip_save_reload_ok=true` |

主图没有自然相抵格，所以读回后的继续更新测试没有第二行“相抵格加命中”；该情形由 4.5 节的边界测试单独覆盖。

### 4.4 单束评分

**定义**：对同一束 beam 5，用真实计算得到的 64 个格（命中格 + 63 个沿途格），把命中格和空闲格整体平移一个整数格偏移，查当前地图概率：

```text
score = p(hit) - mean(p(free))
```

原位置偏移 `(0,0)`；偏移位置为主图 `-0.10 m x, -0.10 m y`，即 `col-2, row-2`（0.05 m/格）。`p(hit)` 和沿途 `p(free)` 都是同一幅地图的最终概率。

| 位置 | 命中格 | hit status | p(hit) | 空闲格均值 | 空闲格使用/总数 | 空闲格未知 | score |
|---|---|---|---:|---:|---:|---:|---:|
| 原位置 | `(50,40)` | observed | 0.689974 | 0.380003 | 63/63 | 0 | **0.309971** |
| 偏移 `-0.10,-0.10 m` | `(48,38)` | observed | 0.401312 | 0.380575 | 35/63 | 28 | **0.020737** |

偏移后命中格从 0.690 降到 0.401（该格变成了有一次空闲证据的格），综合评分从 0.310 降到 0.021；63 个空闲格中有 28 个在偏移后变成未知格，按策略跳过并计数，剩余 35 个已观测格计算均值。评分对照见 [`results/base_0.05/readback/beam_score_compare.csv`](results/base_0.05/readback/beam_score_compare.csv) 与 [`beam_score_compare.json`](results/base_0.05/readback/beam_score_compare.json)，图见 [`figures/base/beam_score_compare.png`](figures/base/beam_score_compare.png)：

![单束评分原位置与偏移位置](figures/base/beam_score_compare.png)

**未知或越界时如何处理**：

- 命中格未知：`hit_status=unknown`，`p=NaN`，综合评分无效；不会把“未知”当成“空闲”或“占用”；
- 命中格越界：`hit_status=out_of_bounds`，`p=NaN`；
- 空闲格未知：跳过，不计入 `mean(p(free))`，但记录 `free_unknown`；
- 空闲格越界：跳过，记录 `free_out_of_bounds`；
- 只有至少 1 个已观测空闲格且命中格已观测时，`score` 才是有效数值。

**自查限制**：beam 5 本身就是建图所用的一张观测之一，评分使用的是同一幅地图；它只能验证“把真实观测放回原位置比偏移位置得分高”，不能据此推断独立定位精度，也不是一个训练/测试分离的定位实验。

### 4.5 算法边界测试：重复命中与相反证据

在**独立副本**上，对主图中未观测格 `(row 0, col 0)` 先施加 40 次命中，再施加 60 次空闲证据；不写回主图。记录见 [`results/algorithm_boundary/repeat_conflict.csv`](results/algorithm_boundary/repeat_conflict.csv) 和 [`repeat_conflict_summary.json`](results/algorithm_boundary/repeat_conflict_summary.json)，图见 [`figures/boundary/repeat_conflict.png`](figures/boundary/repeat_conflict.png)：

![算法边界测试：重复命中与相反证据](figures/boundary/repeat_conflict.png)

| 阶段 | 结果 |
|---|---|
| 初始 | `observed=False, l=0, p=0.5, n_free=n_hit=0` |
| 第 1 次命中 | `l=0.8, p=0.689974` |
| 第 5 次命中 | 到达上限 `l=4, p=0.982014`；之后保持 |
| 第 40 次命中后 | `l=4, p=0.982014, observed=True, n_hit=40, n_free=0` |
| 加入第 1 次空闲 | `l=3.6, p=0.973403` |
| 第 20 次空闲（总第 60 步） | 到达下限 `l=-4, p=0.017986`；之后保持 |
| 第 60 次空闲后 | `l=-4, p=0.017986, observed=True, n_hit=40, n_free=60` |

饱和由 `clip` 实现；即使概率已经到上下限，`observed` 仍为 True，计数仍增加。该测试被明确标为 **algorithm_boundary**，不是主图的一部分。

### 4.6 分辨率单变量复测

只改分辨率 `0.05→0.10 m/格`，射线表、留边 0.5 m、更新参数、评分束 beam 5、物理偏移 `(-0.10,-0.10) m` 都不变；首轮结果保留在 `results/base_0.05`，复测结果在 `results/retest_0.10`，未覆盖首轮。对照表见 [`results/comparison/resolution_compare.csv`](results/comparison/resolution_compare.csv)，图见 [`figures/compare/resolution_side_by_side.png`](figures/compare/resolution_side_by_side.png) 和 [`figures/compare/score_by_resolution.png`](figures/compare/score_by_resolution.png)。

| 项目 | 首轮 0.05 m/格 | 复测 0.10 m/格 |
|---|---:|---:|
| 左下角原点 | `(-0.60, -0.55)` | `(-0.60, -0.60)` |
| 宽×高 | 75×63 | 38×32 |
| 总格数 | 4,725 | 1,216 |
| 已观测格 | 545（11.53%） | 256（21.05%） |
| 未知格 | 4,180 | 960 |
| beam 5 路径长度 | 64 格 | 33 格 |
| 原位置 p(hit) | 0.689974 | 0.689974 |
| 原位置 mean(p(free)) | 0.380003 | 0.350277 |
| 原位置 score | 0.309971 | 0.339698 |
| 偏移后 p(hit) | 0.401312 | 0.401312 |
| 偏移后 mean(p(free)) | 0.380575 | 0.345570 |
| 偏移后 score | 0.020737 | 0.055742 |
| 偏移后空闲格使用/未知/越界 | 35/28/0 | 25/7/0 |

![两种分辨率并排](figures/compare/resolution_side_by_side.png)

![两种分辨率下的评分](figures/compare/score_by_resolution.png)

观察：

- 分辨率变粗 2 倍，总格数约为原来的 1/3.9（4,725→1,216），同一束的路径格数约为原来的 1/2（64→33，不是精确 1/2，因为格线交点和端点格不同）。
- 已观测格数从 545 降到 256（约 1/2.13），已观测比例从 11.53% 升到 21.05%：粗格把细格合并，覆盖统计会变化，不能直接比“观测格数量”。
- 两种分辨率下原位置评分都高于偏移位置（0.310>0.021，0.340>0.056），说明“真实观测放回原位置更匹配”这个自查方向在两种格网下都保持。
- 0.10 m/格下原位置分数 0.340 比 0.05 m/格的 0.310 略高：命中格 p 相同，但粗格下空闲格均值从 0.380 降到 0.350（更多空闲格合并/未知格被跳过），所以分数不是跨分辨率可比的绝对指标。这正说明复测要比较方向/取舍，而不是给地图大小或分数排名。
- 0.10 m/格下偏移后 p(hit) 仍为 0.401，但空闲格均值 0.346，score 0.056；两种分辨率都保留了“偏移使命中格从占用变成空闲证据”的信号。
- 首轮 `results/base_0.05` 完整保留，复测在 `results/retest_0.10`；两边的读回检查都通过（`readback_check.json` 的 `all_ok=true`）。

### 4.7 任务 3 自查

- [x] 保存参考系、原点、尺寸、分辨率、更新参数、证据数组、观测标记；
- [x] 另开进程读回，核对几何、格号、已知范围、概率、路径、更新日志；
- [x] 读回后可继续更新，并完成另存/重读；
- [x] 同一束真实命中格/沿途空闲格做原位置 vs 偏移评分；
- [x] 未知/越界策略写明并有计数；
- [x] 独立副本重复命中 + 相反证据，记录概率与饱和，并标为 algorithm_boundary；
- [x] 改一次分辨率从原表重建，比较网格大小、路径格数、两项评分，首轮保留；
- [x] 评分仅作建图自查，不推断独立定位精度。

## 5. 复现与核对

### 5.1 环境与命令

- Python 3.12.14；numpy 2.3.5；Pillow 12.3.0；Windows 11。
- 不需要 ROS；[`src/rosbag_lite.py`](src/rosbag_lite.py) 用纯 Python 读取 ROS1 bag V2.0、反序列化 `LaserScan/TFMessage/Odometry`，并解压 LZ4 frame。
- 依赖只有 `numpy` 和 `Pillow`，见 [`requirements.txt`](requirements.txt)。

```powershell
cd Week5
python -m pip install -r requirements.txt
python src/run_all.py
```

`run_all.py` 依次执行：自检 → bag 交接清点 → 0.05 m 任务 1 → 0.05 m 任务 2 → 读回/评分 → 算法边界 → 0.10 m 任务 1 → 0.10 m 任务 2 → 0.10 m 读回 → 分辨率对照。每步的命令、耗时和输出在 [`logs/run_all.log`](logs/run_all.log)，分步日志在 `logs/` 下。bag 交接清点使用 `--inventory-only`，不会覆盖 Week4 的 `data/points_base.csv`。

单步命令示例：

```powershell
python src/run_task1.py --out-dir results/base_0.05
python src/run_task2.py --task1-dir results/base_0.05 --out-dir results/base_0.05 --figures-dir figures/base
python src/readback_task3.py --map-dir results/base_0.05 --out-dir results/base_0.05/readback --figures-dir figures/base
python src/run_boundary_tests.py --map-dir results/base_0.05 --out-dir results/algorithm_boundary --figures-dir figures/boundary
```

### 5.2 核对路径

| 需求 | 文件 |
|---|---|
| 核心几何/遍历/更新/评分 | [`src/week5_core.py`](src/week5_core.py) |
| bag 读取与交接清点 | [`src/rosbag_lite.py`](src/rosbag_lite.py)、[`src/extract_beam_table.py`](src/extract_beam_table.py) |
| 自检 10 项 | [`logs/selftest.json`](logs/selftest.json) |
| 任务 1 网格/起终格/边界 | [`results/base_0.05/grid_params.json`](results/base_0.05/grid_params.json)、[`beam_grid_table.csv`](results/base_0.05/beam_grid_table.csv)、[`boundary_tests.csv`](results/base_0.05/boundary_tests.csv) |
| 任务 2 地图/统计/检查 | [`occupancy_grid.npz`](results/base_0.05/occupancy_grid.npz)、[`map_stats.json`](results/base_0.05/map_stats.json)、[`same_cell_check.json`](results/base_0.05/same_cell_check.json)、[`unknown_cell_check.json`](results/base_0.05/unknown_cell_check.json) |
| 逐格更新/路径 | [`ray_updates.npz`](results/base_0.05/ray_updates.npz)、[`ray_paths.npz`](results/base_0.05/ray_paths.npz)、[`beam_summary.csv`](results/base_0.05/beam_summary.csv)、[`checked_beam_5_updates.csv`](results/base_0.05/checked_beam_5_updates.csv) |
| 任务 3 读回/评分 | [`results/base_0.05/readback/`](results/base_0.05/readback/) |
| 算法边界 | [`results/algorithm_boundary/`](results/algorithm_boundary/) |
| 分辨率复测 | [`results/retest_0.10/`](results/retest_0.10/)、[`results/comparison/`](results/comparison/) |
| Week6 交接 | [`week6_handover.md`](week6_handover.md)、[`results/bag_inventory.json`](results/bag_inventory.json) |

本包默认按 `config/week5.json` 的 `reconstruct_points_from_bag=false` 使用 Week4 表；若把该值改为 `true`，`run_all.py` 会从 bag 重建 542 束参考表并覆盖 `data/points_base.csv`、`data/scan_meta.json` 和 `data/scan_selection.json`，此时主图不再是本报告的 Week4 表，**不作为本次提交结果**。

### 5.3 单变量复测的“前/后目录”

- 复测前（首轮）：[`results/base_0.05/`](results/base_0.05/)（0.05 m/格，完整保留）
- 复测后：[`results/retest_0.10/`](results/retest_0.10/)（0.10 m/格）
- 对照汇总：[`results/comparison/resolution_compare.csv`](results/comparison/resolution_compare.csv)
- 图：`figures/compare/resolution_side_by_side.png`、`figures/compare/score_by_resolution.png`

## 6. Week6 交接

本包附带的 `week5_laser.bag` 含 `/scan`、`/odom`、`/tf`、`/tf_static`，清点结果在 [`week6_handover.md`](week6_handover.md) 和 [`results/bag_inventory.json`](results/bag_inventory.json)。核心核查：

- `/scan` 582 条，帧 `laser_frame`，时间覆盖 2026-12-16 11:07:52.815–11:08:50.882；
- `/odom` 5540 条，`odom -> base_link`，最大水平位移约 3.56 m；
- `/tf` 7568 条：`odom->base_link` 5540、`base_link->laser_frame` 1446、`map->odom` 582；
- `base_link->laser_frame` 外参 1446 条完全恒定：`(0.19,0,0.25)`、yaw `+0.06 rad`；该外参与 Week4 表的 `(0.25,-0.05)`/yaw `10°` 不同，Week5 主图未使用；
- `/tf_static` 3 条：`base_link->ul_link`、`base_link->imu_link`、`base_link->ascamera_hp60c_ln_1`，父子帧均为 `base_link`；
- bag 的参考选帧（第 2 帧）有前置 `base_link->laser_frame` TF（滞后 18.9 ms）；`map->odom` 首条在 11:07:53.815484，晚于第 2 帧，Week6 若从第一帧用 `map` 系需注意前约 1 s 的覆盖；
- 采集人、场地、墙角/通道/回访时段本压缩包未提供，已在 `week6_handover.md` 中留待组长补充。

Week6 可复用 `MapState.empty`、`apply_ray`、`save_map`、`load_map`、`score_path`；实车扫描重新建立空白子图时，按 Week6 的 TF 规则把射线变到目标参考系。bag 的 `bag_scan_selection.json`/`bag_scan_meta.json` 仅作参考选帧记录，不是 Week5 主输入。

## 7. 假设、限制与未决项

1. **Week4 表是 10 束合成扫描**：0°–90°、步长 10°、前墙 x=2.4 m、左墙 y=1.8 m、安装 `(0.25,-0.05)`、yaw 10°；这是本人 Week4 的输入，不是本 bag 的 1000 束真实扫描。主图因此稀疏（10 条射线），这是输入本身决定的，不是算法把束丢了。
2. **单帧局部图**：地图在 `base_link` 下，只使用这一张 Week4 表；没有融合 `/odom` 或 `map->odom`，不能当成全局 SLAM 地图。
3. **单束评分是自查**：beam 5 本身参与建图，评分不构成独立定位精度评估，也不能外推到其他束/其他场地。
4. **参数非标定**：`+0.8/-0.4`、`±4` 是课程实验参数，不是对真实激光传感器噪声/入射角的完整建模。
5. **地图外观/大小不作排名**：本报告不比较地图大小、命中格总量或图片美观程度；分辨率复测只用于解释取舍。
6. **边界/浮点**：网格是半开区间；坐标恰在格线上时 `floor` 的浮点结果可能选左/下格，两侧格心都满足半格判据。激光原点恰在格角上，按半开区间归入 `(10,17)`。
7. **bag 与 Week4 表混用风险**：两套外参不同；`week5_laser.bag` 只用于 Week6 交接。若在 `config/week5.json` 把 `reconstruct_points_from_bag` 改成 `true`，主输入会变成 bag 重建表，结果不再对应本报告。
8. **交接现场信息**：采集人、场地、墙角/通道/回访时段、`map->odom` 前约 1 s 的覆盖处理方式，需要组长/组内补全。
9. **名称占位**：报告文件名、页首姓名/学号和 `week6_handover.md` 的采集人/场地仍是占位符，提交前请替换。

## 8. 提交清单

- [x] `Week5/` 源码、配置、数据说明、结果、日志
- [x] `team_姓名_week5_draft.md` 与 `team_姓名_week5_final.md`（本文件为 final）
- [x] 任务 1：网格参数、转换代码、10 行起终格表、12 项边界测试、手算束
- [x] 任务 2：遍历/更新函数、逐格记录、586 条更新、占据图、同格/未知格检查
- [x] 任务 3：可重载 `npz+json`、独立进程读回、评分对照、重复/冲突边界、0.10 m 复测
- [x] 单变量复测的前/后目录与对照表
- [x] Week6 交接核查与现场信息占位
- [ ] 姓名/学号、采集人/场地等占位符（提交前人工替换）
