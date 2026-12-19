"""兼容层：`src/lfp/diagnostics/` 包与既有 `src/lfp/diagnostics.py` 模块同名。

PLAN24-R1 要求新模块放在 ``src/lfp/diagnostics/plan24_r1/``；但仓库原有
``src/lfp/diagnostics.py``（PLAN22 的 peak_timing/qc_flags 等）被旧脚本和
``tests/test_plan22.py`` 以 ``from lfp.diagnostics import ...`` 引用。Python 中
包目录优先于同名 .py 模块，因此这里显式加载旧模块文件并把其公开名字重导出，
保持旧接口可用，同时允许 ``import lfp.diagnostics.plan24_r1``。
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_LEGACY = Path(__file__).resolve().parent.parent / "diagnostics.py"
_spec = importlib.util.spec_from_file_location("_lfp_diagnostics_legacy", _LEGACY)
if _spec is None or _spec.loader is None:  # pragma: no cover
    raise ImportError(f"cannot load legacy diagnostics module: {_LEGACY}")
_mod = importlib.util.module_from_spec(_spec)
sys.modules.setdefault("_lfp_diagnostics_legacy", _mod)
_spec.loader.exec_module(_mod)

for _name in dir(_mod):
    if not _name.startswith("__"):
        globals()[_name] = getattr(_mod, _name)

__all__ = [n for n in dir(_mod) if not n.startswith("__")]
