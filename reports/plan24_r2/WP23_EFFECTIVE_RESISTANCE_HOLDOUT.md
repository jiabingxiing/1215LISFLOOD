# WP23：等效阻力闭合的独立 pattern-family holdout（预注册，未执行）

- 状态：`HOLDOUT_PROTOCOL_ONLY__NO_NEW_RUNS`
- 配套：`config/experiments/plan24_r2/wp23_holdout_protocol.yaml`、`WP23_PATTERN_FAMILY_HOLDOUT_SPLIT.csv`

## 1. 当前证据的解释（§9.1，不得夸大）

- WP06 静态标量 n 闭合仍 **`GATE_NOT_PASSED`**（25/44 对照通过原 P1–P4；13/19 场景有解，6 场景无解）。失败场景应按 WP10 分类：`NO_CONVERGENCE_COARSE`（SER, ANGLE_A00）、`FAIL_SCALAR_ERROR`（A15/A30/A45）、`INVALID_COMPARISON`（PARTIAL_WET_Qlow）——**不能统一宣称“无标量解”**。
- WP14 M2 的 19/19 SPD、被动、旋转协变、各向同性退化等测试**只是指定数学性质通过**（property tests），不是泛化证据。
- M2 的 train/validation/holdout 分族结果**不足以证明泛化**（holdout 1/8 pass）；M1 对角闭合在斜向场景丢失交叉项（θ=45° |T_xy|/T_xx=23.1%），不能作为通用模型。
- **M4 只是研究候选优先级，不是已验证算法。**

## 2. 执行要求（§9.2，预注册）

1. 先读取 WP14 原始 M2/M3/M4 **确切定义**（不得只据摘要补方程）。
2. 复查 fine reference 收敛、边界条件、稳态/瞬态定义、时间采样（WP14 fine convergence: 5m vs 10m Q≤0.03%、h≤2.2%；仅 UNI_LOW t50 30% 例外）。
3. 按 **pattern family** 划分 train/validation/holdout；**禁止同一图案的旋转/参数变体同时泄漏到训练和测试**。
4. 覆盖：串联、并联、斜向、棋盘、旋转、湿干、部分湿润、不同水深和流量。
5. 比较：静态标量、方向对角、SPD 张量、多通道/孔隙率等已定义候选。
6. 检查：瞬态细网格误差、耗散/被动性、旋转协变、共享面通量、干湿稳定、守恒、独立 pattern holdout 误差。
7. **M2/M4 未通过预注册泛化门槛前不改 GPU 内核，不启动 R1/R2 全尺度矩阵。**

## 3. 现有分族与 holdout 缺口（`WP23_PATTERN_FAMILY_HOLDOUT_SPLIT.csv`）

沿用 WP14 分族（train 14/15 pass、validation 10/21、holdout 1/8 → 极不均衡）：

- train: UNI_LOW, UNI_HIGH, PAR, ROT90, SLOPE_S001, SLOPE_S005, OFFSET
- validation: ANGLE_A00/A15/A30/A60/A75/A90, PARTIAL_WET_Qhigh/Qmid/Qlow
- holdout: **SER, ANGLE_A45, MOSAIC**

**缺口（必须新预注册才能称独立 holdout）**：holdout 只有 3 场景且 SER/A45 全 fail（0/2 无解）、MOSAIC 1/2；且同一图案的变体若同时出现在训练集/测试集即泄漏。
→ 下一轮必须扩 holdout family（不与 train 同族旋转/参数变体），并**冻结分族**后才可报告“泛化”。
**本轮不执行新 holdout 试验**，只作协议。

## 4. 硬门禁

- 不修改正式 CUDA ACC；不启动 R1/R2 全尺度矩阵（WP06 未通过）。
- 不把 property test 当泛化证明；不把 M4 当已验证算法。
