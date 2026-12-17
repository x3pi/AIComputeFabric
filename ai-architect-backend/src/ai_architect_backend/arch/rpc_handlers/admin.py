"""RPC handlers for model registry admin overview, config updates, and connection tests."""
from __future__ import annotations

from typing import Any, Callable

ProgressFn = Callable[[str, int | float, str], None]


def _admin_get_overview(_args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import model_registry

    return model_registry.get_admin_overview()


def _admin_save_config(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import model_registry

    patch = args.get("patch") if isinstance(args.get("patch"), dict) else args
    updated = model_registry.save_model_config(patch)
    return {"ok": True, "config": updated, "catalog": model_registry.discover_runtime_catalog()}


def _admin_test_model(args: dict[str, Any], _emit_progress: ProgressFn) -> dict[str, Any]:
    from ... import model_registry

    return model_registry.test_model_connection(
        provider=str(args.get("provider") or "auto"),
        model=str(args.get("model") or ""),
        effort=str(args.get("effort") or ""),
    )


HANDLERS = {
    "admin_get_overview": _admin_get_overview,
    "admin_save_config": _admin_save_config,
    "admin_test_model": _admin_test_model,
}
