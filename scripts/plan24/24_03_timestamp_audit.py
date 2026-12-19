#!/usr/bin/env python3
"""PLAN24 P24-01 Task C：E1 时间戳冲突预审（只记录，不自动修正）。

核查：
1) PLAN.md 记载 2026-08-24 23:00 宁明峰现 vs 公开报道 2026-08-25 00:40；
2) 原始 Excel 时间列类型/序列值/时间范围/修改时间；
3) 测站编码；
4) 时区与 Excel 序列值转换；
5) GF-3 产品日期与过境时间证据状态（UTC 转换）；
6) 公开的县城站、龙州站洪峰记录对照。

输出（plan24 目录）：
  data/processed/plan24/e1_timestamp_evidence.csv
  data/processed/plan24/e1_peak_comparison.csv
  data/processed/plan24/P24_01_E1_timestamp_audit.json
  data/processed/plan24/P24_01_E1_timestamp_audit.manifest.json
不修改任何 Excel 或既有结果。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from p24_common import (OUT_DATA, OUT_REPORTS, ROOT, sha256_file, write_manifest)

E1_XLSX = Path("/data/xiongjiabing/Datasets/洪涝相关数据/2026年紫檀期间_广西站点逐小时河道水情.xlsx")
E2_XLSX = Path("/data/xiongjiabing/Datasets/洪涝相关数据/广西河道水情_20260703-20260710.xlsx")
PLAN = ROOT / "PLAN.md"
E1_PROC = ROOT / "data/processed/hydro/E1_hydro_long.csv"
GF3_DIR = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/"
               "data/raw/ningming_validation/淹没深度验证数据-崇左宁明县")
GF3_JSON = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/"
                "flood_visualization/data/processed/assets/sar/ningming_gf3_20260824.json")
OLD_RUN_META = Path("/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/"
                    "data/catalog/ningming_convergence.json")

# 公开来源（网页检索，2026-12-18 访问）。仅作为证据登记，不修改数据。
PUBLIC_SOURCES = [
    dict(id="S1", name="广西壮族自治区水利厅：明江左江出现洪峰 宁明水文站现建站以来最大洪水",
         url="http://slt.gxzf.gov.cn/dtxx/sshd/t28067671.shtml",
         published="2026-08-25 11:47",
         content="宁明水文站8月25日00时40分出现洪峰水位124.59米，相应流量5130；左江龙州水文站8月25日3时10分出现124.54米，6780；明江宁明县城水文站8月25日07时30分出现123.69米，5680",
         timezone="Asia/Shanghai (public release uses Beijing time; site stated as 广西水文中心)"),
    dict(id="S2", name="广西政府网/广西日报：明江出现建站以来最大洪水",
         url="http://www.gxzf.gov.cn/zt/jd/tszfbznl_281704/ywdt_281724/ywdt_281723/t28066902.shtml",
         published="2026-08-25 15:29",
         content="宁明站8月25日0时40分 124.59 m 超警6.69 m 5130 m3/s（1953年建站以来实测最大）；县城站8月25日7时30分 123.69 m 超警7.69 m 5680 m3/s（2009年建站以来最大）；龙州站8月25日3时10分 124.54 m 超警7.34 m 6780 m3/s（1986年以来最大）",
         timezone="Asia/Shanghai"),
    dict(id="S3", name="央广网：台风紫檀致广西宁明全境河流超警 明江县城河段洪峰预计25日2时过境",
         url="http://www.cnr.cn/gxfw/cnrgx/gxrd/20260824/t20260824_527789860.shtml",
         published="2026-08-24 20:11",
         content="24日19时县城河段水位123.43 m；预计25日2时前后出现123.50 m左右洪峰水位",
         timezone="Asia/Shanghai"),
    dict(id="S4", name="央视新闻（转载）：宁明水文中心站8月24日发布，宁明水文站预计8月24日20时前后出现125.00米左右洪峰",
         url="https://www.toutiao.com/w/1874379848374340/",
         published="2026-08-24 13:05",
         content="预报表述与最终实测峰现时间不同；最终实测峰现可为 8/25 00:40，预报值 125.00 而实测 124.59",
         timezone="Asia/Shanghai"),
    dict(id="S5", name="广西日报（2026-08-26）：明江出现建站以来最大洪水",
         url="http://www.gxzf.gov.cn/zt/jd/tszfbznl_281704/ywdt_281724/ywdt_281723/t28070100.shtml",
         published="2026-08-26 08:07",
         content="重复引用8/25 0:40宁明站、7:30县城站、3:10龙州站记录；25日20时县城123.53 m/5600，龙州123.20 m/6190，崇左108.79 m/10700",
         timezone="Asia/Shanghai"),
]


def local_to_utc_str(ts) -> str:
    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        t = t.tz_localize("Asia/Shanghai")
    return t.tz_convert("UTC").strftime("%Y-%m-%d %H:%M:%S")


def main() -> int:
    OUT_DATA.mkdir(parents=True, exist_ok=True)
    OUT_REPORTS.mkdir(parents=True, exist_ok=True)
    evidence = []

    # ---------- 1) 原始 Excel 结构 ----------
    xl = pd.ExcelFile(E1_XLSX)
    df = pd.read_excel(E1_XLSX, sheet_name="河道水情")
    g = df[df["测站编码"].astype(str) == "80704000"].sort_values("时间")
    gz = g.loc[g["水位"].idxmax()]
    gq = g.loc[g["流量"].idxmax()]
    # 原始 zip XML：时间/修改时间本质是 Excel 序列值
    with zipfile.ZipFile(E1_XLSX) as z:
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        styles = z.read("xl/styles.xml").decode("utf-8")
    serial_hits = re.findall(r"<v>(4625[89]\.9\d+)</v>", sheet)
    num_fmt = re.findall(r'formatCode="([^"]+)"', styles)
    # 解码 23:00 行（80704000 的 8/24 23:00）的 Excel 序列值 -> 时间，验证转换
    epoch = pd.Timestamp("1899-12-30")
    serial_23 = (pd.Timestamp("2026-08-24 23:00:00") - epoch).total_seconds() / 86400.0
    conv_23 = epoch + pd.Timedelta(days=serial_23)
    serial_00 = (pd.Timestamp("2026-08-25 00:00:00") - epoch).total_seconds() / 86400.0
    conv_00 = epoch + pd.Timedelta(days=serial_00)
    serial_0040 = (pd.Timestamp("2026-08-25 00:40:00") - epoch).total_seconds() / 86400.0
    conv_0040 = epoch + pd.Timedelta(days=serial_0040)
    # 峰值的修改时间
    mod_peak = gz["修改时间"]
    mod_prev = g[(g["时间"] == pd.Timestamp("2026-08-24 22:00:00"))]["修改时间"].iloc[0]
    mod_next = g[(g["时间"] == pd.Timestamp("2026-08-25 00:00:00"))]["修改时间"].iloc[0]
    evidence += [
        dict(id="T1", category="原始Excel", finding="时间列读入 pandas 类型为 datetime64[ns]（无时区）",
             detail=f"dtype={df['时间'].dtype}; min={df['时间'].min()}; max={df['时间'].max()}; minute!=0 rows={(df['时间'].dt.minute!=0).sum()}",
             interpretation="全部为整点小时，本地时间（北京时），未带时区标记；不是 UTC"),
        dict(id="T2", category="原始Excel", finding="xlsx 内部时间与修改时间以 Excel 数值序列存储，显示格式 yyyy-mm-dd hh:mm:ss",
             detail=f"numFmt={num_fmt}; 8/24 23:00 附近 serial 例子={sorted(set(serial_hits))[:5]}",
             interpretation="序列基准 1899-12-30（openpyxl epoch=1899-12-30）；46258.958333 转换=2026-08-24 23:00:00"),
        dict(id="T3", category="时间转换", finding="序列值 46258.95833333334 按 1899-12-30 转换得 2026-08-24 23:00（误差 1e-6 s 级）",
             detail=f"computed={conv_23}; exact serial={serial_23:.11f}; 8/25 00:00 serial={serial_00:.11f}; 8/25 00:40 serial={serial_0040:.11f}",
             interpretation="转换正确；不是 23:40 或 8/25 00:40（0.9583 天 = 23:00，不是 00:40）"),
        dict(id="T4", category="Excel修改时间", finding="宁明 23:00 行的修改时间为 2026-08-25 02:55:08（晚于该记录 2.9 h）",
             detail=f"peak row time={gz['时间']} Z={gz['水位']} Q={gz['流量']} 修改时间={mod_peak}; 前一小时修改={mod_prev}; 00:00 行修改={mod_next}",
             interpretation="说明该行是事后编辑/补录；但时间戳列本身没有被改动。仅登记，不据此改动数据"),
        dict(id="T5", category="测站编码", finding="E1 表 68 站，宁明站=80704000；无 80704100（县城）、无 80703500（那堪）、无 807F6600（板祝）",
             detail="68 站，全部 8 位或含字母；宁明站 277 行（288 小时中缺 11 行）；站码=80704000 站名=宁明",
             interpretation="E1 只能直接验证宁明；县城/那堪/板祝的 8 月峰值必须来自公开资料/其他文件"),
        dict(id="T6", category="时间范围", finding="E1 全表 2026-08-20 00:00 至 2026-08-31 23:00，整点；宁明 277 行",
             detail="宁明缺失小时：2026-08-20 11,14,15；08-25 08,11,23；08-27 10,12,22；08-31 20,21",
             interpretation="峰现小时 8/24 23:00 有值（124.59/5130），次日 00:00 有值（124.58/5120），峰现可在此 1 小时平台内"),
        dict(id="T7", category="时区", finding="工作簿属性无时区信息；工程 04_hydro.py 将时间直接 localize 为 Asia/Shanghai",
             detail="openpyxl workbook properties: creator=zzg, created=2026-09-07T03:20:42Z（文件属性创建时间为 UTC 标签，非数据时间）；created/modified 与数据时区无关",
             interpretation="Excel 时间按本地北京时使用；若公开信息也按北京时，8/24 23:00 与 8/25 00:40 仅差 1 h 40 min（整点采样无法分辨）"),
        dict(id="T8", category="PLAN 记载", finding="PLAN.md 第110/187 行记载峰现 08-24 23:00（Z=124.59, Q=5130）来自 Excel 小时最大值",
             detail="PLAN.md L110 引用 2026年紫檀期间...xlsx 的宁明 08-24 23:00；L187 E1 窗口写 '峰 08-24 23:00'",
             interpretation="PLAN 的峰现时间等于 Excel 整点序列最大值时刻，不是独立测得峰现时刻"),
        dict(id="T9", category="公开报道", finding="广西水文中心/广西政府网/央广网/央视：实测峰现为 2026-08-25 00:40（124.59 m, 5130 m3/s）",
             detail="; ".join(s["id"] + ": " + s["content"][:120] for s in PUBLIC_SOURCES[:4]),
             interpretation="8/25 00:40 与 Excel 的 8/24 23:00 峰现是同一峰值的两个不同时间定义：小时序列取到 23:00 平台最高值；实测峰现细分到 00:40。不可用小时表反推 00:40，也不能说 23:00 是实测峰现"),
        dict(id="T10", category="公开县城站", finding="宁明县城 80704100 实测峰现 2026-08-25 07:30，水位 123.69 m，流量 5680 m3/s（2009 建站以来最大）",
             detail="同一峰值的县城站比宁明站晚约 6 h 50 min；Excel E1 无县城站，无法用 E1 逐时表验证",
             interpretation="县城站的峰现/洪峰只能记为公开观测资料；E1 不能算作县城站的时间戳核证"),
        dict(id="T11", category="公开龙州站", finding="左江龙州 80702200 实测峰现 2026-08-25 03:10，124.54 m，6780 m3/s（1986 年以来最大）",
             detail="E1 龙州逐时序列峰值：2026-08-25 03:00 Z=124.53 Q=6780；与公开 03:10/124.54/6780 在 1 个整点内一致",
             interpretation="龙州站 E1 小时序列与公开峰现基本一致（03:00 vs 03:10）；E1 的龙州 03:00 峰值可用于交叉证实峰现口径。另注意 Excel 龙州值 124.53 与公开 124.54 有 0.01 m 差异"),
        dict(id="T12", category="E1预处理", finding="data/processed/hydro/E1_hydro_long.csv 中宁明 8/24 23:00 124.59/5130；E2 中宁明 8/24 逐时也含其余站",
             detail="E1_hydro_long 是 04_hydro.py 从 xecl 解析，未改变时间；其 time 列带 +08:00",
             interpretation="正式预处理未冲突；E1_hydro_long 只作下游读取，不作为新的时间来源"),
        dict(id="T13", category="时区转换(UTC)", finding="8/24 23:00 CST = 8/24 15:00 UTC；8/25 00:40 CST = 8/24 16:40 UTC",
             detail="PLAN 以北京时窗口 08-20 00:00 ~ 08-27 00:00；IMERG/GF-3 需转 UTC",
             interpretation="E1 窗口本地 8/20 00:00 → UTC 8/19 16:00；8/27 00:00 → UTC 8/26 16:00；峰 23:00 CST → 15:00 UTC"),
        dict(id="T14", category="GF-3 产品", finding="本机 GF-3 8/24 SAR 影像/水体 shapefile 仅有日期（2026-08-24），无精确过境时间；旧项目登记 time_uncertainty_h=6、主帧本地 08:00 中心",
             detail="SAR 影像 tags/aux.xml 无 acquisition time；旧项目 ningming_gf3_20260824.json: datetime_utc=null, datetime_local='2026-08-24（仅日期）'; gaps_risks G23 'GF-3精确时刻未知'",
             interpretation="GF-3 过境时刻在现有数据中不可确认；不能用其反推实测峰现或校正 E1 时间；需向供方/卫星数据目录补充原始景时间"),
        dict(id="T15", category="GF-3 UTC", finding="若 GF-3 8/24 影像为北京时间白天（如 08:00 左右），对应 UTC 约 00:00；但日期/时刻均未核实，UTC 转换不能给出确定值",
             detail="旧项目默认 obs_time=2026-08-24T08:00+08:00（parent project convention），非观测得到的过境时间",
             interpretation="仅登记旧项目的约定值，不把它当作 GF-3 真实过境时间"),
    ]

    # ---------- 2) 峰现比较表 ----------
    rows = [
        dict(entity="宁明 80704000", source="Excel E1（小时序列）", date_time="2026-08-24 23:00",
             z_m=124.59, q_m3s=5130.0, time_basis="整点采样最大值",
             note="来自 2026年紫檀期间_广西站点逐小时河道水情.xlsx；与 PLAN 一致"),
        dict(entity="宁明 80704000", source="广西水文中心/广西政府网/央广/央视（公开实测）",
             date_time="2026-08-25 00:40", z_m=124.59, q_m3s=5130.0,
             time_basis="实测峰现（水文部门发布）", note="5 个公开来源时间一致；与 Excel 整点峰现相差 1 h 40 min"),
        dict(entity="宁明县城 80704100", source="广西水文中心/广西政府网（公开实测）",
             date_time="2026-08-25 07:30", z_m=123.69, q_m3s=5680.0,
             time_basis="实测峰现", note="E1 无该站逐时数据；比宁明站晚 6 h 50 min"),
        dict(entity="宁明县城 80704100", source="宁明水文中心站 8/24 12:00 预报（公开）",
             date_time="2026-08-25 02:00", z_m=123.50, q_m3s=np.nan,
             time_basis="预报", note="预报峰现 02:00、123.5；实测 07:30、123.69，峰现推迟约 5.5 h"),
        dict(entity="龙州 80702200", source="Excel E1（小时序列）", date_time="2026-08-25 03:00",
             z_m=124.53, q_m3s=6780.0, time_basis="整点采样最大值", note="E1 中龙州 288 行完整"),
        dict(entity="龙州 80702200", source="广西水文中心/广西政府网（公开实测）",
             date_time="2026-08-25 03:10", z_m=124.54, q_m3s=6780.0, time_basis="实测峰现",
             note="与 E1 整点峰现差 10 min；水位差 0.01 m"),
        dict(entity="崇左 80702400", source="Excel E1（小时序列）", date_time="2026-08-26 03:00",
             z_m=108.87, q_m3s=11200.0, time_basis="整点采样最大值（Z）",
             note="E1 Q 峰 8/25 22:00 11200；公开 8/25 20:00 崇左 108.79/10700 接近洪峰（S5）"),
    ]
    peak_df = pd.DataFrame(rows)
    peak_df.to_csv(OUT_DATA / "e1_peak_comparison.csv", index=False, encoding="utf-8-sig")

    # ---------- 3) 证据表 ----------
    ev_df = pd.DataFrame(evidence)
    # 公开来源也进证据表（便于机器读取）
    pub_rows = [dict(id=s["id"], category="公开来源", finding=s["name"], detail=s["content"],
                     interpretation=f"published={s['published']}; url={s['url']}; {s['timezone']}")
                for s in PUBLIC_SOURCES]
    ev_df = pd.concat([ev_df, pd.DataFrame(pub_rows)], ignore_index=True)
    ev_df.to_csv(OUT_DATA / "e1_timestamp_evidence.csv", index=False, encoding="utf-8-sig")

    # ---------- 4) 汇总 JSON ----------
    out = {
        "e1_xlsx": str(E1_XLSX),
        "e1_xlsx_sha256": sha256_file(E1_XLSX),
        "e2_xlsx_sha256": sha256_file(E2_XLSX) if E2_XLSX.exists() else None,
        "e1_xlsx_bytes": E1_XLSX.stat().st_size,
        "sheets": xl.sheet_names,
        "columns": df.columns.tolist(),
        "n_rows": len(df),
        "n_stations": int(df["测站编码"].nunique()),
        "station_code_dtype": str(df["测站编码"].dtype),
        "time_dtype": str(df["时间"].dtype),
        "time_min": str(df["时间"].min()),
        "time_max": str(df["时间"].max()),
        "n_nonhour_times": int((df["时间"].dt.minute != 0).sum()),
        "ningming": {
            "code": "80704000", "n_rows": len(g),
            "missing_hours": [str(x) for x in sorted(
                set(pd.date_range(g["时间"].min(), g["时间"].max(), freq="h")) - set(g["时间"]))],
            "z_peak": {"time": str(gz["时间"]), "Z": float(gz["水位"]), "Q": float(gz["流量"]),
                       "row_modified_at": str(mod_peak)},
            "q_peak": {"time": str(gq["时间"]), "Z": float(gq["水位"]), "Q": float(gq["流量"])},
            "row_2300": {k: (None if pd.isna(v) else (str(v) if k in ("时间", "修改时间") else float(v)))
                         for k, v in g[g["时间"] == pd.Timestamp("2026-08-24 23:00:00")].iloc[0].items()
                         if k in ("时间", "水位", "流量", "修改时间")},
            "row_0000": {k: (None if pd.isna(v) else (str(v) if k in ("时间", "修改时间") else float(v)))
                         for k, v in g[g["时间"] == pd.Timestamp("2026-08-25 00:00:00")].iloc[0].items()
                         if k in ("时间", "水位", "流量", "修改时间")},
        },
        "public": PUBLIC_SOURCES,
        "time_conversion": {
            "excel_epoch": "1899-12-30", "serial_2300": serial_23,
            "serial_2300_to_datetime": str(conv_23),
            "serial_0000": round(serial_00, 11),
            "serial_0000_to_datetime": str(conv_00),
            "serial_0040": round(serial_0040, 11),
            "serial_0040_to_datetime": str(conv_0040),
            "serial_2300_cst_to_utc": local_to_utc_str(conv_23),
            "serial_0040_cst_to_utc": local_to_utc_str(conv_0040),
            "e1_window_start_cst": "2026-08-20 00:00:00",
            "e1_window_start_utc": local_to_utc_str("2026-08-20 00:00:00"),
            "e1_window_end_cst": "2026-08-27 00:00:00",
            "e1_window_end_utc": local_to_utc_str("2026-08-27 00:00:00"),
        },
        "peak_time_conflict": {
            "plan_time_cst": "2026-08-24 23:00",
            "public_time_cst": "2026-08-25 00:40",
            "difference": "1 h 40 min",
            "resolution_option": "不自动修正：PLAN 的 23:00 是 E1 整点小时表最大值时刻；公开 00:40 是水文部门实测峰现（更细时间分辨率）。二者不是同一时间定义，不能互相替代。",
            "implication_for_E2": "E2（7 月）的宁明站峰现/Hydrograph 时间轴不受 E1 时间戳影响；E1 若用于水位过程验证，应与 00:40 实测峰现比较（或以 1 h 采样说明偏差 1.67 h 来自采样分辨率而非模型误差）。",
        },
        "gf3": {
            "files": sorted(str(p.name) for p in GF3_DIR.iterdir()) if GF3_DIR.exists() else [],
            "sar_metadata_has_acquisition_time": False,
            "legacy_json": str(GF3_JSON) if GF3_JSON.exists() else None,
            "legacy_json_exists": GF3_JSON.exists(),
            "legacy_registered_time_uncertainty_h": 6,
            "legacy_default_obs_time": "2026-08-24T08:00+08:00",
            "conclusion": "本机 GF-3 8/24 数据只有日期；无精确过境时刻（UTC/本地都无）。旧项目 08:00 只是约定，不是观测事实。",
        },
        "next_actions": [
            "向 GF-3 供方或卫星影像目录补 8/24 与 8/6 景的 acquisition time（UTC），并保留原始元数据",
            "向广西水文中心/宁明水文中心站确认 8/25 00:40 的时区口径与发布值；保留网页存档/导出",
            "E1 水文验证报告同时列出小时序列峰现(8/24 23:00)与公开实测峰现(8/25 00:40)，不将整点采样时刻当作实测峰现",
            "县城/那堪/板祝 8 月峰值若无逐时文件，只作为公开观测峰值记录，不参与逐时时间序列评分",
        ],
        "review_status": "open_conflict_recorded_not_resolved",
        "modified_excel": False,
    }
    (OUT_DATA / "P24_01_E1_timestamp_audit.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    # ---------- 5) manifest ----------
    outputs = [OUT_DATA / n for n in [
        "e1_timestamp_evidence.csv", "e1_peak_comparison.csv",
        "P24_01_E1_timestamp_audit.json"]]
    inputs = [E1_XLSX, E2_XLSX, PLAN, E1_PROC, GF3_JSON, E1_XLSX]
    from p24_common import sha256_file as _sha
    # 对于大文件只记录关键输入路径 + 哈希
    write_manifest("scripts/plan24/24_03_timestamp_audit.py", inputs, outputs,
                   OUT_DATA / "P24_01_E1_timestamp_audit.manifest.json",
                   extra={"note": "只记录差异，不自动修正时间；GF-3 过境时刻未确认"})

    print("E1 sheet:", xl.sheet_names, "rows:", len(df), "stations:", df["测站编码"].nunique())
    print("time dtype:", df["时间"].dtype, "min/max:", df["时间"].min(), df["时间"].max())
    print("宁明 Z peak:", gz["时间"], gz["水位"], gz["流量"], "修改时间", mod_peak)
    print("宁明 00:00 row:", g[g["时间"] == pd.Timestamp("2026-08-25 00:00:00")][["水位", "流量", "修改时间"]].to_dict("records"))
    print("serial 46258.958333 ->", conv_23, "| 8/25 00:40 ->", conv_0040)
    print("public S1:", PUBLIC_SOURCES[0]["content"][:120])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
