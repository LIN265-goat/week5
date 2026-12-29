# Week6 交接核查：week5_laser.bag

> 本文件只核查 **Week6 交接用的** `week5_laser.bag`。Week5 主图的输入是本人 Week4 的 `../Week4/points_base.csv`（10 条射线、安装 `(0.25,-0.05) m`、yaw `10°`），**不是**这个 bag；两套外参不同，不要混用。bag 的参考选帧/外参见下。

本页只记录能从 `data/week5_laser.bag` 直接核对的事实。采集人、场地、墙角/通道/回访时段等现场信息本压缩包没有附带，留待组长补齐。完整机器可读清点见 [`results/bag_inventory.json`](results/bag_inventory.json)。

## 1. 录包与话题

| 项目 | 值 |
|---|---|
| 文件名 | `week5_laser.bag` |
| 使用时段（bag 记录时间，UTC+8） | 2026-12-16 11:07:52.883 – 11:08:51.053 |
| `/scan` 头时间戳覆盖 | 2026-12-16 11:07:52.815 – 11:08:50.882 |
| 本地放置 | `data/week5_laser.bag` |
| 大小 / SHA-256 | 1,886,850 bytes / `961d101ee025b1b41d6717b5cdd83a2308a0ecc31eb4096bd0c472318b8fcea8` |

| 话题 | 类型 | 条数 | bag 时间覆盖（UTC+8） | 帧名 |
|---|---|---:|---|---|
| `/scan` | `sensor_msgs/LaserScan` | 582 | 11:07:52.921837 – 11:08:50.992641 | `laser_frame` |
| `/odom` | `nav_msgs/Odometry` | 5540 | 11:07:52.885594 – 11:08:51.041589 | parent `odom`, child `base_link` |
| `/tf` | `tf2_msgs/TFMessage` | 7568 | 11:07:52.885784 – 11:08:51.053029 | 见下表 |
| `/tf_static` | `tf2_msgs/TFMessage` | 3 | 11:07:52.883329 – 11:07:52.884567 | 见下表 |

`/scan` 每帧 1000 束，`angle_min=-π`、`angle_max=+π`、`angle_increment=2π/999`，`range_min=0.001`、`range_max=64.0` m。每帧有效束 409–613（均值约 522.96），其余为 `range=0.0` 的无回波束。录制期间 `/odom` 的最大水平位移约 3.56 m。

## 2. 动态变换 `/tf`

| 变换（parent -> child） | 条数 | 头时间戳覆盖（UTC+8） | 唯一平移 / 唯一旋转 | 说明 |
|---|---:|---|---|---|
| `odom -> base_link` | 5540 | 11:07:52.885207 – 11:08:51.041182 | 4562 / 5332 | 机器人运动，随 `/odom` 更新 |
| `base_link -> laser_frame` | 1446 | 11:07:52.955945 – 11:08:51.092034 | 1 / 1 | 外参恒定，约 25 Hz |
| `map -> odom` | 582 | 11:07:53.815484 – 11:08:51.882429 | 57 / 57 | AMCL 校正，非恒定 |

- 外参核查：`base_link -> laser_frame` 的 1446 条消息中平移只有 `(0.19, 0.0, 0.25)`，四元数只有 `(0.0, 0.0, 0.0299955002, 0.9995500337)`，即 yaw `+0.06 rad`（3.437747°）。`z=0.25` 不参与平面投影。该外参与本人 Week4 合成表的 `(0.25,-0.05)`/yaw `10°` 不同；Week5 主图没有使用本 bag 的外参。
- 本页覆盖用的是 TransformStamped 的**头时间戳**，不是 bag 记录时间；两者相差约 38–39 ms，不能混用。
- bag 的参考选帧：第 2 帧，头时间戳 11:07:53.015059。此前最近一条 `base_link -> laser_frame` 头时间戳为 11:07:52.996142，滞后 18.9 ms，覆盖成立。`results/bag_scan_selection.json` 记录了这次参考选帧。
- **Week6 注意事项**：`map -> odom` 的首条头时间戳是 11:07:53.815484，比前约 1 s 的 `/scan` 晚；如果 Week6 从第一帧开始就用 `map` 系变换，前约 1 s 的扫描没有覆盖，需要从 53.815 之后取帧，或在交接记录里明确这段的 `map` 位姿处理方式。Week5 主图是 Week4 合成表的 `base_link` 局部图，不受这一点影响。
- 机器人运动：`/odom` 起点 `(-10.146, -5.193)`、yaw `-3.114 rad`；终点 `(-10.468, -5.759)`、yaw `3.117 rad`；最大水平位移 3.565 m。这里的 `odom` 位姿是机器人本体系在世界/odom 下的位姿，不是 Week5 主图的射线坐标。

## 3. 静态变换 `/tf_static`

| parent -> child | 平移 (m) | 四元数 (x,y,z,w) | yaw (rad) | 头时间戳（UTC+8） |
|---|---|---|---|---|
| `base_link -> ul_link` | (0, 0, 0.57) | (0, 0, 0, 1) | 0 | 10:36:18.378690 |
| `base_link -> imu_link` | (0, 0, 0) | (0, 0, 0, 1) | 0 | 10:36:18.419126 |
| `base_link -> ascamera_hp60c_ln_1` | (0.28, 0, 0.2) | (0, 0, 0, 1) | 0 | 10:36:18.484199 |

- 三条都是 latching 消息，父帧 `base_link`，子帧分别为 `ul_link`、`imu_link`、`ascamera_hp60c_ln_1`。
- `/tf` 消息中的父子帧名带前导 `/`（如 `/base_link`、`/laser_frame`），`/scan.header.frame_id` 为不带斜杠的 `laser_frame`；本包在代码里统一去掉前导 `/` 后比较。
- 本 bag 的交接核查只使用 `base_link -> laser_frame`；其余静态变换和 `odom -> base_link`、`map -> odom` 不参与 Week5 主图，仅作 Week6 交接核查。

## 4. 现场信息与自查

| 项目 | 记录 |
|---|---|
| 采集人 | 待组长填写 |
| 场地 | 待组长填写 |
| 录制日期 | 以 bag 时间戳为准：2026-12-16（UTC+8） |
| 墙角、通道、回访时段 | 本压缩包未标注；需组长按现场补 |
| `/scan`、`/odom`、`/tf`、`/tf_static` 采集人 | 待组长填写 |
| 帧名核对 | 已完成：`laser_frame` 为扫描帧；`odom`/`base_link`、`base_link`/`laser_frame`、`map`/`odom` 为动态对；静态对见上表 |
| 外参核对 | 已完成：`base_link -> laser_frame` 1446 条完全一致 |
| 动态覆盖核对 | bag 的参考选帧已覆盖；`map -> odom` 从 53.815 起，Week6 若用 `map` 系需注意前约 1 s |

## 5. Week6 可复用函数

- 建立空白子图：`src/week5_core.py` 中 `MapState.empty(GridSpec(...), UpdateParams(...))`。
- 插入一束：`apply_ray(state, beam_id, origin_x, origin_y, hit_x, hit_y)`；每束先空闲格、后命中格，起终同格只计一次命中。
- 保存/读回：`save_map(state, npz_path, meta_path)`、`load_map(npz_path, meta_path)`。
- 单束评分：`score_path(state, path, offset_rows, offset_cols)`。
- 概率换算：`logodds_to_prob`、`prob_to_logodds`；更新参数在 `UpdateParams`。
- 从实车 `/scan` 取射线时，按 Week6 的 TF 规则把命中点变到目标参考系；Week6 若在 `map` 下建图，需先保证 `map -> odom -> base_link -> laser_frame` 在帧时刻都有覆盖。

## 6. 交接检查清单

- [x] `/scan` 条数、时间覆盖、帧名、束数、角度/距离范围
- [x] `/odom` 条数、时间覆盖、parent/child
- [x] `/tf` 三组动态变换的条数、时间覆盖、唯一性
- [x] `/tf_static` 三条父子帧和数值
- [x] `base_link -> laser_frame` 外参恒定性
- [x] bag 参考选帧的 TF 时间覆盖
- [ ] 采集人、场地、墙角/通道/回访时段（待组长补）
- [ ] Week6 若用 `map` 系，补记或跳过前约 1 s 的 `map -> odom` 未覆盖段
