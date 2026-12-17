"""Modular JSON-RPC command handler registry for `aa_rpc_worker`."""
from __future__ import annotations

from typing import Any, Callable

from . import (
    admin,
    bim_cad_spatial,
    gauntlet_handover,
    interior_archviz,
    multimodal_dxf,
    projects,
    revisions_history_tx,
    structure_mep_boq,
)

ProgressFn = Callable[[str, int | float, str], None]
RpcHandler = Callable[[dict[str, Any], ProgressFn], dict[str, Any]]

_DOMAIN_MODULES = (
    projects,
    interior_archviz,
    structure_mep_boq,
    revisions_history_tx,
    bim_cad_spatial,
    multimodal_dxf,
    gauntlet_handover,
    admin,
)

RPC_HANDLERS: dict[str, RpcHandler] = {}
for _mod in _DOMAIN_MODULES:
    for _cmd, _fn in _mod.HANDLERS.items():
        if _cmd in RPC_HANDLERS:
            raise RuntimeError(f"Duplicate RPC command registered: {_cmd!r}")
        RPC_HANDLERS[_cmd] = _fn

__all__ = ["ProgressFn", "RpcHandler", "RPC_HANDLERS"]
