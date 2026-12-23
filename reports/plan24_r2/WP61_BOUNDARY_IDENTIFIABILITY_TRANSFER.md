# WP61：边界 Q(t) 可辨识性及站点→注入口的传递

生成 UTC：2026-12-23T08:48:08+00:00；plan24-r2；HEAD cb27440。

- completion_status: **COMPLETED_VALID**
- hypothesis_status: `SUPPORTED_WITHIN_TESTED_DOMAIN`（单锚点不可识别 + 传递时滞的结构证据）
- evidence_role: `CONDITIONAL_DIAGNOSTIC`；independent_validation=0

## 1. 44 条 Q(t) 的统计（`WP61_BOUNDARY_CURVE_STATS.csv`）

对 WP47 的 44 个 run 的 `yujiang.bdy` 逐条读取（文件值×100 = Q m³/s，1 h 采样至 336 h）：
锚点 Q(230h)、峰值、峰时、体积（梯形）、10–90% 涨水宽度、退水至 10% 时间、与 B0 的累计绝对差。

- 锚点：2852–15953 m³/s（单锚点族 6 条均为 10500）。
- 体积：3.01–7.33 ×10⁹ m³；峰时 125–252 h。

## 2. 单锚点零空间（`WP61_ANCHOR_NULLSPACE.csv`）

6 条曲线 **Q(230 h)=10500 m³/s 完全相等**，但：

- 峰值 10500–15000 m³/s；峰时 205–250 h
- 总入流体积 3.01–6.41 ×10⁹ m³（max/min = **2.13×**）
- 站点峰水位跨度 0.274 m；站点峰时 212–281 h
- **结论：单锚点 Q(t*) 是 1 个标量约束，剩余函数自由度（峰时/宽度/体积/形状）不可辨识；必须承认整条 Q(t) 多解，不能把单点缩放当作唯一边界。**

## 3. 站点→注入口的 1D 传递（`WP61_TRANSFER_1D.csv`；`WP61_RIVER_NETWORK_CONNECTION.csv`）

河网连接图：注入口 QVAR 点源 (325787.9, 2561783.8) → 站 80701600 (358311.8, 2553415.1)，
injection_distance=33583.3 m（boundary_distance=11099.8 m），坐标冲突 3411.3 m；
注入口是合成直线河道的点源（WP36），不是真实 OSM 中心线，cross_section not_measured。

- 用标准 Muskingum 线性路由（dt=1 h, x=0.2, K∈{0,1,2,4,6,8} h）：
  传递使峰时后移（lag_shift_h）、峰值衰减；K=4 h 时 B0 峰时由 235→见 CSV。
- **站点时刻 ≠ 注入口时刻**：直接用站 10500 作边界同刻 Q 的假设被否；需 1D routing/storage/侧向汇流。
- 侧向汇流/河段储水无观测 → `UNKNOWN`（外证据缺口）。

## 4. 边界函数族结构不确定性（`WP61_BOUNDARY_FAMILY_COMPARISON.csv`）

单锚定 Q(230)=10500 下：gamma/Nash、三角形、分段幂三族共 11 条曲线的体积范围
2.35–10.14 ×10⁹ m³；峰值 10500–15750。
**结构不确定性远大于任何单一族的拟合差异**，不能以单一函数族当作「真边界」。

## 5. 证据冲突与解锁条件（保持，不解锁 B2）

- 10500 m³/s 来源 = 公开公报转引（HYDROLOGICAL_BULLETIN_REPORTED，无评级曲线/不确定度/测流方法）→ Q_PROVENANCE_INSUFFICIENT。
- 10500 日期冲突：门户配置 09-14 vs 站点配置 09-12（未解决，保留标记）。
- 解锁条件：至少 2 个独立时刻 Q 锚点 + 原始测验-评级曲线 + 断面实测 + 传播时间约束；
  在获得之前 B2 不启动，边界曲线多解集保留。
