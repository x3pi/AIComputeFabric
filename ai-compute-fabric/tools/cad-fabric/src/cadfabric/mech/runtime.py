"""Builds a mechanical `Project` from the user's settings: one place for `cadfabric mech ...` and for the pipeline steps.

Settings decide the advisor (planner), the local model (worker), the budget and the options; the arguments override them for one run.
"""
from . import engine, models


def make_project(cfg, project_dir, log=print, *, box_cls, advisor=None, advisor_model=None, advisor_effort=None, followup_effort=None,
                 budget_usd=None, fix_rounds=None, bon=None, requirements=True, auto_check=True, auto_eng=None, web=None, route=None,
                 should_stop=None):
    advisor = advisor or cfg["planner"]
    adv_model = advisor_model or cfg.get("planner_model") or None
    adv_effort = advisor_effort or cfg.get("planner_effort") or None
    fu_effort = followup_effort or cfg.get("followup_effort", "auto")
    w_model = cfg.get("worker_model") or None
    w_effort = cfg.get("worker_effort") or None
    budget = budget_usd if budget_usd is not None else cfg.get("mech_budget_usd", 10.0)
    bon_k = bon if bon is not None else int(cfg.get("mech_worker_bon") or 1)
    use_auto_eng = bool(cfg.get("mech_auto_eng", False) if auto_eng is None else auto_eng)
    use_web = bool(cfg.get("mech_web_search", False) if web is None else web)
    kw = {}
    if should_stop is not None:
        kw["should_stop"] = should_stop
    return engine.Project(
        project_dir,
        worker=lambda s, u: models.worker(cfg, s, u, model=w_model, effort=w_effort),
        worker_batch=(lambda s, u, k: models.worker_batch(cfg, s, u, k=k, model=w_model, effort=w_effort)) if bon_k > 1 else None,
        strong=lambda s, u, st=None, web=False: models.strong(cfg, advisor, s, u, model=adv_model, effort=adv_effort, stage=st, followup_effort=fu_effort, web=web),
        box=box_cls, log=log, budget_usd=budget, fix_rounds=fix_rounds, worker_bon=bon_k,
        requirements=requirements, auto_check=(requirements and auto_check), auto_eng=use_auto_eng, web_search=use_web,
        local=lambda s, u, st=None: models.strong(cfg, "nothink", s, u, stage=st),
        route=(route or cfg.get("mech_route", "advisor")) if advisor not in ("qwen", "nothink", "think") else "advisor", **kw)
