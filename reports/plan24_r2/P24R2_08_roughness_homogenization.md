# P24R2-08 等效 Manning 糙率算法设计与微基准验证

## 0. 工作包交付格式（10 项）

1. **状态：** `PASS`
2. **实际执行命令与退出码：** `.venv/bin/python scripts/plan24_r2/24r2_08_microbenchmark.py --gpu 2`（rc=0；24 个小域 run 全部 rc=0，串行，GPU 2）。
3. **代码与配置：** 新增 `scripts/plan24_r2/24r2_08_microbenchmark.py` 与 `tests/plan24_r2/test_roughness_aggregation.py`；未修改求解器。
4. **正式文件未改证明：** 微基准全部为合成小域（runs/plan24_r2/P24R2_08_microbenchmark/），不触碰正式输入。
5. **输入/输出哈希：** `manifests/plan24_r2/P24R2_08_microbenchmark_manifest.json`。
6. **测试：** `tests/plan24_r2/test_roughness_aggregation.py`；全量结果见 P24R2-11。
7. **量化结果：** 见 §2。
8. **证据等级：** ACC 摩阻审计 `OBSERVED`（代码位置）；微基准 `REPRODUCED`（固定种子、固定输入、逐 run manifest）；结论 `DIAGNOSTIC`。
9. **未解决问题：** 见 §4。
10. **下一步允许性：** 允许进入 P24R2-09（糙率场生成）：主方法=harmonic（并联输水能力守恒）、对照方法=rms（串联阻力）。

## 1. ACC 摩阻审计（OBSERVED）

- 面上 n：`Manning = 0.5·(n_owner + n_nghbr)`（`compute_q.cu:133-141`）；无效邻面（边界/非活动）取 `n_owner`。
- 摩阻项：`q_new = (θ·q_old − g·dt·hflow·Sf)/(1 + g·dt·hflow·n²·|qvect|/hflow^(10/3))·length`（`compute_q.cu:237`；无 limiter 变体 :159/:187）。
- n 场加载：`LoadManningsn`（`input.cpp:914`）逐格读；NoData(-9999)→FPn 回退；CUDA ACC 用 non_uniform_n（`cuda_acc_nugrid_simulate.cu:110-112`）。
- 结论：等效 n 的聚合必须作用于**格尺度** n 场（面平均由模型自行处理）；混合公式的假设与适用条件见表。

## 2. 微基准结果（10 m 细网格真值 vs 50 m 聚合；V(t) 相对 RMSE，越小越好）

| 场景 | harmonic | rms | arithmetic | 最优 |
|---|---:|---:|---:|---|
| UNI_LOW | 0.0176 | 0.0176 | 0.0176 | harmonic |
| UNI_HIGH | 0.0030 | 0.0030 | 0.0030 | harmonic |
| PAR | 0.0971 | 0.0174 | 0.0292 | rms |
| SER | 0.0320 | 0.1007 | 0.0848 | harmonic |
| MOSAIC | 0.0070 | 0.0099 | 0.0101 | harmonic |
| CHAN_FP | 0.0076 | 0.0076 | 0.0076 | harmonic |

最终 h 场差（粗−细，max/RMS）与逐 run manifest：`reports/plan24_r2/roughness_microbenchmark_results.csv`。
均匀保持检查（聚合后 n 不变）：{'UNI_LOW': {'expected': 0.03, 'coarse_unique': [0.03], 'kept': True}, 'UNI_HIGH': {'expected': 0.15, 'coarse_unique': [0.15], 'kept': True}}；置换不变性（分数次序无关）：True。

## 3. 主方法、经验结果与不确定性包络

- **经验最优（V(t) 相对 RMSE）：** 平行条带=rms、串联条带=harmonic、斑块镶嵌=harmonic、主槽+漫滩与均匀场对公式不敏感（<0.8 %）。
- **与经典并联/串联理论的偏差：** 理论上并联应优 harmonic、串联应优 rms；实测瞬态 ACC 结果为 PAR→rms、SER→harmonic，与稳态等深假设不符。机制（INFERRED）：瞬态波前位置受分段阻力控制；ACC 面上 n=两格算术平均在混合界面引入额外平均；各斑块水深不等使等深并联假设失效。该偏差不构成选优依据，只构成不确定性。
- **主方法 = harmonic（并联输水能力守恒）**：E2 洪泛区为斑块镶嵌（MOSAIC，非组织化条带），该情形 harmonic 最优且物理可解释（粗格内斑块共享坡度、漫滩扩散流等深近似）；**对照方法 = rms（串联阻力）**。两者构成本阶段的不确定性包络；arithmetic 仅作参考不进入对照矩阵。
- 若 R1/R2/R3 在两法下的结论不同，按计划规则保留不确定性、不进入精细率定。

## 4. 未解决问题

- 微基准域小（2 km）、坡度均匀，不能覆盖 E2 域的全部流态（回水、河槽-漫滩强交换）；结论以 `DIAGNOSTIC` 级进入 P24R2-09。
- ACC 面平均（两格算术平均）在粗格 n 场之上再引入半格尺度的平均——该语义不修改，其影响包含在微基准误差内。
- 主槽+漫滩混合格的生成规则在 P24R2-09 用 channel_protection_mask 固化，微基准只做数值行为预演。
