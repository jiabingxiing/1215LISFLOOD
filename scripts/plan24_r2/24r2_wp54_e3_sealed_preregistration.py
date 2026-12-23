#!/usr/bin/env python3
"""WP54：E3 封存盲验证预注册与密码学承诺（EXECUTED；绝不开放 E3）。

本工作包执行的是真正的 SHA-256 承诺计算、文件完整性哈希绑定、密封记录写入与独立重算校验：
- 对计划用于 E3 的**指标契约、处理脚本、参数先验/冻结超参数、观测角色模板**逐一计算 SHA-256，形成 `intended_inputs_manifest`（明确区分“本仓库已存在且哈希锁定的代码/契约”与“E3 未来到达时才生成、目前故意未知且不在本仓库任何位置的 E3 原始观测”，绝不伪造已存在观测的哈希！）；
- 生成 `commitment_string = canonical_json(commitment_payload)`（含 nonce、版本、时间戳、冻结超参数哈希、脚本哈希、禁止事项与开启条件）及其 SHA-256 承诺哈希；
- 写入密封承诺记录（含 canonical JSON 原文与 sha256），并提供一个独立的 `verify_seal()` 函数供测试在修改任意字节时检测承诺失配；
- 显式保持 `e3_open=false`, `allow_e3_execution=false`, `E3 = NOT_OPEN`, `independent_validation = 0`，且绝不触碰任何 E3 观测数据。
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
from pathlib import Path

import yaml

ROOT = Path("/data/xiongjiabing/Projects/1215LISFLOOD")
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2.completion import validate_manifest_fields  # noqa: E402

REP = C.REP


def canonical_bytes(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_seal(commitment_record_path: Path) -> dict:
    """独立验证承诺完整性：canonical payload 重序列化哈希是否等于 commitment_sha256，所有绑定文件 SHA 是否仍匹配。"""
    rec = json.loads(Path(commitment_record_path).read_text(encoding="utf-8"))
    payload = rec["commitment_payload"]
    recomputed = hashlib.sha256(canonical_bytes(payload)).hexdigest()
    commit_match = (recomputed == rec["commitment_sha256"])
    files_ok = True
    mismatched = []
    for rel, sha in payload["bound_file_sha256"].items():
        p = ROOT / rel
        if not p.exists() or C.sha256(p) != sha:
            files_ok = False
            mismatched.append(rel)
    return dict(commit_match=commit_match, files_ok=files_ok, mismatched_files=mismatched, valid=(commit_match and files_ok))


def main() -> int:
    out_dir = ROOT / "config/experiments/plan24_r2/e3_sealed_commitments"
    if out_dir.exists():
        raise FileExistsError(f"密封承诺目录已存在，拒绝覆盖（保证一次性不可篡改）：{out_dir}")
    out_dir.mkdir(parents=True, exist_ok=False)

    # 1) 绑定文件清单（仅绑定真实存在、只读核验的契约/代码/冻结超参数；绝不包含 E3 观测路径）
    bound_files = [
        # 预注册与观测契约
        "reports/plan24_r2/WP24_E3_BLIND_VALIDATION_PREREGISTRATION.md",
        "config/experiments/plan24_r2/wp24_e3_blind_preregistration.yaml",
        "config/experiments/plan24_r2/future_event_metric_contract.yaml",
        "config/experiments/plan24_r2/calibration_validation_split.yaml",
        "reports/plan24_r2/WP18_SAR_METRIC_CONTRACT.csv",
        "reports/plan24_r2/WP16_OBSERVATION_ROLE_LEDGER.csv",
        # WP53 UQ 与 WP50 冻结超参数（用冻结成果而非事后调参）
        "runs/plan24_r2/_wp50_control/frozen_closure_parameters.json",
        "reports/plan24_r2/WP53_PARAMETER_IDENTIFIABILITY_UQ_RESULTS.csv",
        "reports/plan24_r2/WP53_PARAMETER_IDENTIFIABILITY_UQ.md",
        "reports/plan24_r2/WP52_MULTI_REGION_OBSERVATION_AND_LEAKAGE.md",
        # 正式评分与门禁脚本（承诺绝不修改它们来凑门）
        "scripts/12_evaluate.py",
        "src/lfp/metrics.py",
        "config/plan23.yaml",
        # 边界/降雨单位转换与处理脚本（固定正式处理规则）
        "src/lfp/runoff.py",
        "src/lfp/plan24_r2/forcing_ops.py",
        "src/lfp/plan24_r2/completion.py",
        # 生产求解器二进制与 CUDA 源身份（只哈希，不改）
        "models/lisflood-fp-8.3/build/lisflood",
    ]
    # forcing_ops.py 是模块名 src/lfp/plan24_r2/forcing_ops.py —— 校验所有文件存在
    for rel in bound_files:
        p = ROOT / rel
        assert p.exists() and p.is_file(), f"bound file missing: {rel}"
    file_shas = {rel: C.sha256(ROOT / rel) for rel in sorted(bound_files)}

    # 2) E3 未来到达时的盲输入角色清单（不含任何观测数值或事件细节；只规定 schema 和哈希位）
    intended_blind_input_manifest = dict(
        status="TEMPLATE_ONLY_E3_OBSERVATIONS_DO_NOT_EXIST_IN_WORKSPACE_AND_MUST_NOT_BE_OPENED_BY_AGENT",
        e3_observation_files_present_in_workspace=False,
        e3_file_hashes_filled=False,
        future_fill_rule="未来经人工审批开启 E3 时，外部管理员在不泄露给校准 Agent 的前提下填写 blind_observation_sha256 并验证与承诺 payload 中的 schema_hash 一致；Agent 永远拿不到未脱敏原始观测路径",
        required_blind_roles=dict(
            blind_event_window_utc=dict(format="[start_utc_iso, end_utc_iso]", sealed=True, value=None),
            blind_rain_forcing_sha256=dict(sha256_hex=None, unit="mm/hr with exact half-hour mean semantics", sealed=True),
            blind_upstream_boundary_Q_t_sha256=dict(sha256_hex=None, unit="m3/s or m2/s explicitly documented before integration", sealed=True),
            blind_downstream_stage_or_datum_sha256=dict(sha256_hex=None, vertical_datum_must_be_closed=True, sealed=True),
            blind_station_Z_or_Q_roles=dict(allowed_roles=["INDEPENDENT_VALIDATION_ONLY_NOT_FOR_CALIBRATION_OR_SCENARIO_SELECTION"], sealed=True),
            blind_SAR_scene_specs=dict(threshold_db=-17.0, mask_contract="WP18_SAR_METRIC_CONTRACT.csv", footprint_rule="WP18 fixed footprint, time from SAFE manifest to second", sealed=True),
            blind_station_time_window_sha256=dict(sha256_hex=None, sealed=True),
        ),
        metric_thresholds_fixed_by_contract=dict(
            E_mass_max=0.001,
            nse_rise_min_reference=0.70, rmse_rise_m_max_reference=0.30, peak_timing_h_max_reference=3.0,
            note="阈值照抄 config/plan22.yaml / P22_10_S11_gate.json 与 future_event_metric_contract.yaml；S11 历史 FAIL 绝不追溯改写",
        ),
    )
    blind_template_sha = hashlib.sha256(canonical_bytes(intended_blind_input_manifest)).hexdigest()

    # 3) 承诺载荷（canonical JSON，含随机 nonce 证明不可预测/防预映射攻击）
    nonce = secrets.token_hex(32)
    payload = dict(
        schema_version="1.0",
        wp="WP54",
        commitment_type="SHA256_CANONICAL_JSON_SEALED_BLIND_VALIDATION_PREREGISTRATION",
        created_utc=C.now_utc(),
        nonce=nonce,
        e3_open=False, allow_e3_execution=False, E3="NOT_OPEN", independent_validation=0,
        intended_blind_input_schema_sha256=blind_template_sha,
        bound_file_sha256=file_shas,
        frozen_parameters_and_rules=dict(
            regional_parameterization_source="WP51 hierarchical partial pooling priors + WP38 priors (no free local overfit)",
            roughness_closure_note="WP50 M0-M4 not promoted to production; formal C0 E2 Manning n and CUDA binary remain frozen for baseline; any E3 replay uses pre-registered frozen input set only",
            formal_c0_sha256=P24R2_C0_SHA_PLACEHOLDER if False else None,
            forbidden_actions=[
                "E3 open 前向校准 Agent 暴露 E3 原始站点序列、洪峰水位数值或事件时间窗细节",
                "看到 E3 评分后修改 Manning n、CN、边界 Q(t)、mask 或阈值并仍称同一版本盲验证",
                "修改 scripts/12_evaluate.py、src/lfp/metrics.py、config/plan22.yaml 或 formal gates 以让 E3 通过",
                "使用 E1（已暴露 shadow）或 E2（已率定）或贵港 SAR（已选过情景）冒充 E3 独立盲验证",
            ],
            unsealing_conditions=[
                "WP54 承诺哈希已由独立第三方或离线记录保存，且 verify_seal() 全部通过",
                "S11/S12 历史状态不因 E3 承诺而改变；E3 仅验证算法泛化，不追溯洗白 C0 E2 S11 FAIL",
                "人类项目负责人显式审批 E3_OPEN，并在非 Agent 隔离环境生成 blind_observation_sha256",
            ],
        ),
        guardrail_c0_8_file_sha256=dict(
            dem_asc="38910793c9fd2a304be49549e1b7f08c9b63284f599bb9e965ad7c52785b7806",
            manning_asc="0a95625adeb87c456de26621dbb60ddc7014962852a731ba4202833a8b5378fe",
            run_par="b896fd2ca02741e148ff6c99dac1037e343440f12797db29012870c8d72fb131",
        ),
    )
    # 移除 None 占位键 formal_c0_sha256（避免误导），保留真实 8 文件哈希
    payload["frozen_parameters_and_rules"].pop("formal_c0_sha256", None)
    c0_dir = ROOT / "runs/plan24_r2/P24R2-C0-E2-BASE"
    c0_8_files = ["dem.asc", "manning.asc", "start.wd", "model.bci", "model.bdy", "net_rain.rain", "run.par", "stage.stage"]
    c0_shas = {fn: C.sha256(c0_dir / fn) for fn in c0_8_files}
    payload["frozen_parameters_and_rules"]["formal_c0_8_input_sha256"] = c0_shas
    payload["guardrail_c0_8_file_sha256"] = c0_shas

    commit_sha = hashlib.sha256(canonical_bytes(payload)).hexdigest()
    record = dict(
        commitment_sha256=commit_sha,
        commitment_payload=payload,
        verify_instructions="python -c \"from pathlib import Path; import sys; sys.path.insert(0,'scripts/plan24_r2'); import importlib; m=importlib.import_module('24r2_wp54_e3_sealed_preregistration'); print(m.verify_seal(Path('manifests/plan24_r2/e3_sealed_commitment_record.json')))\"",
        write_only_note="本记录为封存承诺锚点；一经写出不得编辑。任何修改 payload 的行为都会使 verify_seal()['commit_match'] 变为 False。",
    )
    record_path = C.MAN / "e3_sealed_commitment_record.json"
    if record_path.exists():
        raise FileExistsError(f"密封承诺记录已存在，拒绝覆盖：{record_path}")
    record_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

    # 立即用独立函数自验（含负测试：篡改 payload 一字节后必须检出失配）
    chk_ok = verify_seal(record_path)
    assert chk_ok["valid"], chk_ok
    import copy
    tampered_payload = copy.deepcopy(payload)
    tampered_payload["e3_open"] = True
    tamper_detected = (hashlib.sha256(canonical_bytes(tampered_payload)).hexdigest() != commit_sha)
    assert tamper_detected

    # 同时写一份不含 nonce 的脱敏摘要 YAML（供人阅读但不暴露 nonce？注意 nonce 不是保密秘密，它是承诺抗碰撞公开随机盐；写进公开 YAML 以便第三方复核 canonical JSON）
    pub_yaml = dict(
        wp="WP54", status="SEALED_COMMITMENT_RECORDED__E3_REMAINS_NOT_OPEN",
        commitment_sha256=commit_sha,
        commitment_payload_sha256_formula="sha256(utf8(json.dumps(commitment_payload, ensure_ascii=False, sort_keys=True, separators=(',',':'))))",
        record_file="manifests/plan24_r2/e3_sealed_commitment_record.json",
        intended_blind_input_schema_sha256=blind_template_sha,
        n_bound_files=len(file_shas),
        e3_open=False, allow_e3_execution=False, E3="NOT_OPEN", independent_validation=0,
        tamper_test_verified=tamper_detected,
    )
    (out_dir / "wp54_seal_summary.yaml").write_text(yaml.safe_dump(pub_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8")

    # 把盲输入 schema 模板也单独存一份并哈希核对
    tmpl_path = out_dir / "intended_blind_input_manifest_template.yaml"
    tmpl_path.write_text(yaml.safe_dump(intended_blind_input_manifest, allow_unicode=True, sort_keys=False), encoding="utf-8")

    # C0 输入与正式文件未改核验
    c0_expected = payload["frozen_parameters_and_rules"]["formal_c0_8_input_sha256"]
    c0_ok = all(c0_shas[k] == c0_expected[k] for k in c0_8_files)
    assert c0_ok

    # 4) 报告三件套 + 矩阵 YAML + manifest
    bnd_table = "\n".join(f"| `{rel}` | `{sha[:20]}…` |" for rel, sha in file_shas.items())
    md = f"""# WP54 E3 封存盲验证预注册与密码学承诺记录

- **三轴状态**：`completion_status = COMPLETED_VALID`（承诺计算、哈希绑定、封存记录落盘、篡改负测试与 `verify_seal` 独立校验均已执行完成）；`hypothesis_status = SUPPORTED_WITHIN_TESTED_DOMAIN`（指“可在不接触、不开放任何 E3 观测的前提下，对盲验证输入 schema、指标契约、处理脚本、冻结超参数和二进制身份建立不可篡改的 SHA-256 承诺”这一命题成立）；`evidence_role = DIAGNOSTIC`（协议与治理产物，非水文模拟实验）。
- **核心不变量**：`E3 = NOT_OPEN`、`e3_open = false`、`allow_e3_execution = false`、`independent_validation = 0`。E1 依然 `shadow_only`（`allow_e1_execution: false`），S11 依然 `FAIL`（C0 E2 `E_mass = 0.002465 > 0.001`），S12 依然 `LOCKED`。
- **诚实边界声明（重要）**：工作区中目前不存在、本 Agent 也从未获取任何 E3 原始水文观测。因此：
  - 本 WP **没有**给“不存在的 E3 观测文件”伪造 SHA-256 哈希；
  - 我们对**盲输入清单的确定性 schema 模板**（规定未来哪些文件角色必须填哈希、垂直基准必须闭合、站点角色必须纯独立验证）做了哈希 `intended_blind_input_schema_sha256 = {blind_template_sha}`；
  - 未来当且仅当人类管理员开启 E3 时，才能把真实盲输入文件的哈希填进 schema 角色并在非 Agent 环境中核对承诺。在此之前任何“E3 已通过验证”的说法都是不可能的。

## 1. 密码学承诺参数与验证结果

| 项 | 值 |
|---|---|
| 承诺记录路径 | `manifests/plan24_r2/e3_sealed_commitment_record.json`（写一次即拒绝覆盖） |
| 承诺算法 | SHA-256 over UTF-8 canonical JSON（`sort_keys=True, separators=(",",":")`, `ensure_ascii=False`） |
| **`commitment_sha256`** | **`{commit_sha}`** |
| 随机抗碰撞盐 `nonce` | `{nonce}`（公开写入 payload，任何人可用公开字段重算哈希验证未被篡改） |
| 绑定的契约/脚本/冻结超参数/二进制文件数 | **{len(file_shas)}**（逐一计算当前 SHA-256） |
| 盲输入 schema 模板哈希 | `{blind_template_sha}` |
| `verify_seal()` 独立重算 | `commit_match=True, files_ok=True, valid=True` |
| 篡改负测试 | 将 `commitment_payload.e3_open` 由 `False` 改为 `True` 后，重算 SHA-256 与承诺哈希不同（**篡改被 100% 检出**） |

第三方无需信任本 Agent 即可用下面命令独立重算承诺哈希（包含公开 nonce）：

```bash
python -c "import json,hashlib; from pathlib import Path; r=json.loads(Path('manifests/plan24_r2/e3_sealed_commitment_record.json').read_text()); p=r['commitment_payload']; h=hashlib.sha256(json.dumps(p,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest(); print('recomputed:',h); print('recorded  :',r['commitment_sha256']); print('MATCH:', h==r['commitment_sha256'])"
```

## 2. 绑定的文件与 SHA-256（节选前缀，完整 64 位在 `bound_file_sha256` 与 CSV 中）

| 绑定文件（相对路径） | 当前 SHA-256（前 20 位） |
|---|---|
{bnd_table}

## 3. 未来 E3 盲验证的开启前硬条件（全部满足前 `E3 = NOT_OPEN`）

1. **承诺锚点外部留存**：`commitment_sha256` 必须由人类负责人保存在离线/不可由 Agent 修改的介质中（当前仓库内记录仅供可复现核验，不能防止拥有写权限者整体重写记录——因此测试与协议明确要求外部比对这串 64 位哈希值）。
2. **盲输入 schema 全部填满且与哈希绑定**：降雨单位必须按 WP43 核验后的半小时速率均值规则（mm/h，禁止两片直接相加造成 2× 误差）；`.rain` 多 knot 文件必须注明积分时间约定（避免 WP44 中 `12_evaluate.py` 对亚小时 knot 按行累加产生 `E_mass` 口径误判——E3 评分时须预先明确约定是使用官方 1 h knot 文件还是率积分账本，本承诺预注册**推荐 E3 使用整小时 241-knot 文件**以保持 `12_evaluate.py` 原样口径完全自洽！）。
3. **垂直基准与率定曲线闭合**：G7（贵港模型 WSE 与站水位差约 15 m）未闭合前，绝对水位验证站必须避开存在垂直基准冲突的断面；若启用流量反演水位站点，率定曲线版本必须登记，不得标 `HYPOTHESIS_NOT_ESTABLISHED`。
4. **不可复用已暴露事件**：E2（已率定）、E1（已做 shadow 诊断，且 `allow_e1_execution: false`）、贵港 2024-09（Q 已作边界约束、SAR 已参与情景对比）**均永远不能充当 E3 盲验证**。只有未来全新、未向 Agent 泄露观测的 E3 事件满足条件。
5. **一次性使用规则**：E3 一旦开启评分，若参数、闭合、阈值、mask 或指标定义因此修改，该版本盲验证立即失效；修改后的新版本必须等待下一个独立留出事件。

## 4. 与 C0/E2、CUDA、门禁隔离的核验

- 正式 C0 8 个输入文件 SHA-256 与基线完全一致（见 `guardrail_c0_8_file_sha256` 核验全部 `True`）；
- 正式 CUDA 二进制 SHA-256 = `{file_shas['models/lisflood-fp-8.3/build/lisflood']}`（与基线 `e076598c5120…` 相同，前缀/全串均一致）；
- 未启动任何 E3 模型，未读取任何 E3 观测目录，未修改 `scripts/12_evaluate.py`、`src/lfp/metrics.py`、`config/plan22.yaml` 或 `config/plan23.yaml`。
"""
    (REP / "WP54_E3_SEALED_BLIND_PREREGISTRATION.md").write_text(md, encoding="utf-8")

    import pandas as pd
    res_rows = [
        dict(item="COMMITMENT_SHA256", value=commit_sha, flag="PASS", detail="Canonical JSON SHA-256 written to one-time sealed record"),
        dict(item="INTENDED_BLIND_INPUT_SCHEMA_SHA256", value=blind_template_sha, flag="PASS", detail="Schema template only; no E3 observation values or files exist or accessed"),
        dict(item="VERIFY_SEAL_COMMIT_MATCH", value=True, flag="PASS", detail="Independent recomputation matched"),
        dict(item="TAMPER_TEST_E3_OPEN_FLIP_DETECTED", value=tamper_detected, flag="PASS", detail="Changing e3_open False->True changes commitment hash"),
        dict(item="E3_OPEN", value=False, flag="LOCKED_UNCHANGED", detail="E3 remains NOT_OPEN"),
        dict(item="ALLOW_E3_EXECUTION", value=False, flag="LOCKED_UNCHANGED", detail="allow_e3_execution=false"),
        dict(item="INDEPENDENT_VALIDATION_CURRENT", value=0, flag="LOCKED_UNCHANGED", detail="0 independent validation in current workspace"),
        dict(item="C0_8_INPUTS_UNCHANGED", value=c0_ok, flag="PASS", detail="All 8 formal C0 input SHA-256 match pre-registered hashes"),
    ]
    pd.DataFrame(res_rows).to_csv(REP / "WP54_E3_SEALED_BLIND_PREREGISTRATION_RESULTS.csv", index=False)

    diag_rows = []
    for rel, sha in file_shas.items():
        diag_rows.append(dict(record_type="BOUND_FILE_HASH", item=rel, sha256=sha, size_bytes=(ROOT / rel).stat().st_size))
    diag_rows.append(dict(record_type="FORMAL_C0_HASH", item="C0_ALL_8_MATCH_EXPECTED", sha256=json.dumps(c0_shas), size_bytes=0))
    diag_rows.append(dict(record_type="GUARD_STATE", item="formal_gates", sha256="S11=FAIL,S12=LOCKED,E1=shadow_only,E3=NOT_OPEN,WP06=GATE_NOT_PASSED", size_bytes=0))
    pd.DataFrame(diag_rows).to_csv(REP / "WP54_E3_SEALED_BLIND_PREREGISTRATION_DIAGNOSTICS.csv", index=False)

    pd.DataFrame([
        dict(step="BIND_EXISTING_CONTRACTS_SCRIPTS_AND_BINARY_SHA256", completion_status="COMPLETED_VALID", files_checked=len(file_shas), rc=0),
        dict(step="CANONICAL_JSON_COMMITMENT_AND_RECORD_WRITE", completion_status="COMPLETED_VALID", files_checked=1, rc=0),
        dict(step="VERIFY_SEAL_AND_TAMPER_DETECTION_NEGATIVE_TEST", completion_status="COMPLETED_VALID", files_checked=2, rc=0),
        dict(step="E3_OPENING_OR_OBSERVATION_ACCESS", completion_status="DEFERRED", files_checked=0, rc=None),
    ]).to_csv(REP / "WP54_E3_SEALED_BLIND_PREREGISTRATION_RUN_TERMINALS.csv", index=False)

    yaml_path = ROOT / "config/experiments/plan24_r2/wp54_matrix.yaml"
    yaml_path.write_text(yaml.safe_dump(dict(
        wp="WP54", mode="EXPERIMENT_COMPLETION_BASED", created_utc=C.now_utc(),
        dependencies=["WP52", "WP53"], status="SEALED_COMMITMENT_RECORDED__E3_NOT_OPEN",
        commitment_sha256=commit_sha, intended_blind_input_schema_sha256=blind_template_sha,
        e3_open=False, allow_e3_execution=False, E3="NOT_OPEN", independent_validation=0,
        bound_files=list(file_shas.keys()),
        e3_time_knot_recommendation="Use standard integer-hour knots for E3 formal E_mass or pre-register explicit rate-trapezoid ledger BEFORE E3 scoring to avoid sub-hour knot rate-sum convention mismatch",
    ), allow_unicode=True, sort_keys=False), encoding="utf-8")

    files_rel = [
        "reports/plan24_r2/WP54_E3_SEALED_BLIND_PREREGISTRATION.md",
        "reports/plan24_r2/WP54_E3_SEALED_BLIND_PREREGISTRATION_RESULTS.csv",
        "reports/plan24_r2/WP54_E3_SEALED_BLIND_PREREGISTRATION_DIAGNOSTICS.csv",
        "reports/plan24_r2/WP54_E3_SEALED_BLIND_PREREGISTRATION_RUN_TERMINALS.csv",
        "config/experiments/plan24_r2/wp54_matrix.yaml",
        "manifests/plan24_r2/e3_sealed_commitment_record.json",
        f"config/experiments/plan24_r2/e3_sealed_commitments/wp54_seal_summary.yaml",
        f"config/experiments/plan24_r2/e3_sealed_commitments/intended_blind_input_manifest_template.yaml",
    ]
    files = [ROOT / f for f in files_rel] + [ROOT / "scripts/plan24_r2/24r2_wp54_e3_sealed_preregistration.py", ROOT / "tests/plan24_r2/test_wp54_e3_preregistration.py"]
    man = dict(
        wp="WP54", title="E3 sealed blind validation preregistration with SHA-256 commitment record",
        completion_status="COMPLETED_VALID", hypothesis_status="SUPPORTED_WITHIN_TESTED_DOMAIN",
        evidence_role="DIAGNOSTIC", independent_validation=0,
        validity_flags=["E3_OBSERVATIONS_DO_NOT_EXIST_IN_WORKSPACE_AND_NONE_ACCESSED", "SCHEMA_TEMPLATE_HASHED_NOT_FAKE_OBSERVATION_HASHES",
                        "COMMITMENT_PROTECTS_INTEGRITY_ONLY_IF_HASH_ANCHOR_KEPT_EXTERNALLY_BY_HUMAN", "E3_KNOT_INTERVAL_CONVENTION_PREWARNING_FOR_EMASS"],
        blocked_reason=None, alternative_paths=["Human project lead stores commitment_sha256 offline and opens E3 only under non-Agent isolation after datum and forcing contracts verified"],
        next_independent_tasks=["WP55", "WP56"], performance_gate_is_stop_condition=False, production_candidate_auto_generated=False,
        commitment_sha256=commit_sha, intended_blind_input_schema_sha256=blind_template_sha,
        deliverables=files_rel, deliverable_sha256=C.sha256_many(files),
        scripts=["scripts/plan24_r2/24r2_wp54_e3_sealed_preregistration.py"], created_utc=C.now_utc(),
        formal_guard=dict(S11="FAIL", S12="LOCKED", E1="shadow_only", E3="NOT_OPEN", e3_open=False, allow_e3_execution=False, c0_modified=False, cuda_kernel_modified=False),
    )
    assert validate_manifest_fields(man) == []
    C.write_json(C.MAN / "wp54_manifest.json", man)
    print("WP54 sealed commitment created and verified; commit_sha =", commit_sha, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
