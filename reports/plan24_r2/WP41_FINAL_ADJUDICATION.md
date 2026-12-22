# WP41：最终裁定（WP32–WP41 证据整合）

- 状态：`READONLY_SYNTHESIS__FINAL_ADJUDICATION`；时间 2026-12-22T11:22:10+00:00
- 本轮总模式：`CONTINUE_UNTIL_ALL_FEASIBLE_TASKS_COMPLETE`；**未 commit/push，未 reset/clean/覆盖**。
- 门禁不变：S11 FAIL、S12 LOCKED、E1 shadow-only、E3 NOT_OPEN、WP06 GATE_NOT_PASSED。
  正式 C0/E2/WP12 旧输出永久保留；WP33–WP40 新结果全部为诊断/设计。

## 1. 各 WP 结论一句话

| WP | 结论 |
|---|---|
| WP32 | 工作区冻结/清单；门禁不变量保持 |
| WP33 | IMERG mm/hr 时间片与单位语义、net_rain.rain 写入、求解器读取路径审计通过；**CN65_RUNOFF_TRANSFORM=BLOCKED_SEMANTICS** |
| WP34 | R1 修正雨量诊断：E_mass 0.002465→0.001636（仍 FAIL）；R0/R1 可见水文响应；R2 CN 敏感为未验证敏感性 |
| WP35 | 20 个旧 WP12 成员全部 `STALE_FOR_REVISED_RAIN_FORCING`；19 个新诊断成员重建并完成 240 h；B_alpha1.0 ≡ WP34 R1 |
| WP36 | 贵港 B0 注入口为合成直线河道（不在 OSM 中心线）；B1 CPU 对照完成；B2 `BLOCKED_INSUFFICIENT_Q_PROVENANCE`；新发现锚点日期冲突 |
| WP37 | S1 按真实成像 234.706 h 对齐：CSI 0.0746（234 h）、0.0735（240 h）、0.0737（状态插值括号）；**0 独立验证**；235 h NOT_AVAILABLE |
| WP38 | 区域层级部分汇聚设计（无 β 拟合）；留一事件/区域/类别验证协议预注册；类别证据为启发式 |
| WP39 | 5 个 CPU 局部原型（84 算例复用）断面/交换/成本证据；真实参数未识别；交换质量闭合未证明；burn-in 冲突 |
| WP40 | 完整正值 n 网格扫描（19 场景 × 18 n）：9 场景有均匀标量 oracle 解、9 个 FAIL_MODEL_FORM（卡在 P2 空间水位）、1 个 INVALID_REFERENCE（fine mass 0.0054）；严格 family holdout 0/2；M2 仅数学性质，M3/M4 未全量求解 |
| WP41 | 本裁定 |

## 2. 可以继续推进的部分（算法可行性）

1. **降雨语义/单位契约（WP33）**：`net_rain.rain` 以 mm/hr 一小时槽位平均率写入、求解器按该率读取；
   已知解 K1/K2/K3 测试与 LISFLOOD 读取路径审计通过；量纲错误不再复现（旧 E2 保留只读）。
2. **诊断版本的完整可追溯性（WP34/WP35）**：R1 与新 19 个成员有完整 manifest/输入哈希/求解器哈希/
   终态/健康检查；旧版本明确标记 STALE，不混用。
3. **局部河网架构可行性（WP13/WP39）**：`subgrid_channel` 与 `supergrid_channel_1d` 在 CPU 局部原型可行
   （84/84 rc=0）；`SGC` 质量闭合误差最低；但真实参数未识别、交换闭合未证明。
4. **等效阻力闭合的离线数学性质（WP14/WP40）**：M2 SPD 张量 12/12 性质通过；完整正值 n 网格扫描给出
   标量闭合的能力上界；严格 family split 可复用。
5. **SAR 精确时间与空间诊断（WP29/WP37）**：真实成像时刻对齐（234.706 h）、footprint/阈值/掩膜不确定性
   可复算；可作为空间诊断与未来独立验证协议的观测算子基础。

## 3. 不能推进的原因（阻塞清单）

| 编号 | 阻塞 | 具体证据 | 解锁条件 |
|---|---|---|---|
| B1 | E2 E_mass 仍 FAIL | WP34 R1 E_mass=0.001636 | 质量平衡未闭合前不得称校准成功 |
| B2 | 区域独立验证 = 0 | WP16/WP19/WP21；E3 NOT_OPEN | 至少 1 个未参与选择的独立事件；E3 需冻结后才可申请 |
| B3 | 贵港 Q(t) 不可辨识 | WP27：单锚点；WP36：锚点日期冲突 | 原始水文年鉴/评级曲线/更多实测 Q(h) |
| B4 | 贵港边界转移几何未建立 | WP36：B0 合成直线、站距 33.6 km、距 OSM 中心线 239 m | 真实河道几何 + 边界转移实验 |
| B5 | 河道几何/断面无实测 | WP03/WP08：109/109 无实测 | 实测断面/测深/岸顶 |
| B6 | 土壤/岩性/喀斯特、排水、潮位缺失 | WP31/WP38：3 特征 MISSING | 区域 GIS 数据与排水/潮位资料 |
| B7 | 区域 β 不可识别 | WP38：仅 1 个校准事件 | ≥3 个可校准事件或独立流域 |
| B8 | M2/M3/M4 未实现/未全量求解 | WP14/WP30/WP40 | 离线 C++ 参考算子 + unseen family + 不同尺度 |
| B9 | 1D–2D 交换闭合未证明 | WP39：B/C 无连接面 Q 输出 | C++ 增加通量输出或离线诊断 |
| B10 | 合成/SAR 证据有限 | WP37 CSI 0.0746；footprint 20.6% | 独立 SAR/新事件；更高分辨率 masks |
| B11 | CN65 损失语义未定 | WP33：BLOCKED_SEMANTICS | 明确损失模型 + 连续土壤湿度 |

## 4. 下一轮最小必要工作（证据需求，不是承诺）

1. 取得原始水文年鉴/评级曲线，解决贵港 10500 锚点日期冲突与 Q(t) 形状。
2. 为贵港/宁明取得实测断面/测深与河道中心线，建立真实无烧槽滩地 DEM 与独立 channel 几何。
3. 收集土壤/岩性/喀斯特、排水管网/涵洞/泵站、潮位/回水数据，补齐 3 个 MISSING 特征。
4. 开启 E3 前，冻结全部方案与观测算子；E3 只作独立盲验证。
5. 至少在 ≥3 个可校准事件或独立流域上，按严格 family-level split 重做区域 β 拟合；
   当前不拟合、不外推。
6. M2/M3/M4 先做 C++ 离线参考算子，再考虑小域 GPU 原型；不得直接改正式 CUDA。
7. 1D–2D/SGC 只允许在局部原型/离线层面继续；不得启动全流域 SGC/1D 矩阵，不得调 n 声称改善 E2。

## 5. 最终判定

- **当前状态 = `PARTIAL_PROGRESS_WITH_BLOCKERS`**：WP32–WP41 中所有不依赖被阻塞数据的任务已完成
  （WP33–WP40 全部执行/设计完成；WP34/WP35 新诊断版本；WP36/WP37 只读审计与诊断；WP38/WP39/WP40 设计/离线）。
- **不得声称**：E2 改善、独立验证、区域参数可迁移、M2/M3/M4 通过、B2 边界可用。
- **可以声称**：降雨量纲语义已纠正并可复算；诊断版本可追溯；SAR 时间/空间诊断已按真实时间建立；
  局部通道架构可行性已验证但真实参数未识别；标量糙率闭合在异质族上失败。
- WP35 备注：WP35 manifest: {"old_members": "STALE_FOR_REVISED_RAIN_FORCING", "new_members": "19 REBUILT_240H", "identity": "B_alpha1.0 REUSE_WP34_R1", "anchor_violations": "3/20 (P_WIDTH_X1P5, C1, C3)", "anchor_violation_nature": "STRUCTURAL_PERTURBATION_LEAK_BEFORE_T48", "discharge_80703400": "MISSING_NOT_AVAILABLE_ROLE_RECORD__SERIES_EXISTS", "era5_two_d_spatial_mask": "UNRESOLVED_12PT_AOI_VS_6X9", "independent_validation": "NONE"}
