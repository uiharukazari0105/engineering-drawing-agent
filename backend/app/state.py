"""Agent 显式状态机：审查 → 修复 → 回归验证 → 回滚/停止。

状态：IDLE → AUDITING → FIXING → VERIFYING → DONE / STOPPED。
约束：预算是硬限制；低置信度或不可自动修复的问题进入人工确认队列。
"""
from __future__ import annotations

import copy
from dataclasses import asdict
from typing import Any

from .audit import audit
from .fix import apply_fix, is_resolved, propose_fix, regression_check
from .graph import affected_constraints, affected_features, build_graph
from .llm import llm_available, propose_repair_candidates
from .models import AutoMode, Fix, FixChange, Severity, Spec, Task
from .validation import validate_model

_SEV_RANK = {Severity.HIGH: 3, Severity.MEDIUM: 2, Severity.LOW: 1}


def _restore(dst: Spec, src: Spec) -> None:
    dst.params = copy.deepcopy(src.params)
    dst.features = copy.deepcopy(src.features)
    dst.constraints = copy.deepcopy(src.constraints)


def run_repair_loop(
    spec: Spec,
    *,
    budget: int = 5,
    auto_threshold: float = 0.55,
    mode: AutoMode = AutoMode.A1,
    task_id: str = "T1",
    approved_issue_ids: set[str] | None = None,
    llm_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """在预算内迭代修复，返回完整过程记录与指标。"""
    task = Task(id=task_id, state="AUDITING", budget=budget, auto_mode=mode, spec=spec)
    approved = approved_issue_ids or set()
    g = build_graph(spec)
    issues = audit(spec)
    task.issues = issues
    llm_attempted = llm_available(llm_config)
    llm_candidates: dict[str, dict[str, Any]] = {}
    if llm_attempted and issues:
        raw_candidates = propose_repair_candidates(
            {
                "task_id": task_id,
                "parameters": {
                    pid: {
                        "value": param.value,
                        "kind": param.kind,
                        "depends_on": param.depends_on,
                    }
                    for pid, param in spec.params.items()
                },
                "allowed_parameters": sorted(spec.params),
                "issues": [
                    {
                        "id": issue.id,
                        "code": issue.code,
                        "layer": issue.layer.value,
                        "severity": issue.severity.value,
                        "confidence": issue.confidence,
                        "location": issue.location,
                        "evidence": issue.evidence,
                        "fixable": issue.fixable,
                        "constraint_id": issue.constraint_id,
                        "fix_hint": issue.fix_hint,
                    }
                    for issue in issues[:12]
                ],
                "constraints": {
                    cid: {
                        "kind": constraint.kind,
                        "params": constraint.params,
                        "target": constraint.target,
                        "tolerance": constraint.tolerance,
                        "severity": constraint.severity.value,
                    }
                    for cid, constraint in spec.constraints.items()
                },
                "budget": budget,
            },
            runtime=llm_config,
        )
        llm_candidates = {
            str(candidate.get("issue_id")): candidate
            for candidate in raw_candidates
            if candidate.get("issue_id")
        }


    order = sorted(
        range(len(issues)),
        key=lambda k: (_SEV_RANK[issues[k].severity], issues[k].fixable),
        reverse=True,
    )

    used = 0
    llm_accepted = 0
    task.state = "FIXING"
    for k in order:
        issue = issues[k]
        if used >= budget:
            task.pending_confirmation.append({"issue": issue.id, "reason": "budget_exhausted"})
            continue
        if not issue.fixable:
            task.pending_confirmation.append(
                {
                    "issue": issue.id,
                    "reason": "not_fixable",
                    "confidence": issue.confidence,
                }
            )
            continue
        if issue.confidence < auto_threshold and issue.id not in approved:
            task.pending_confirmation.append(
                {
                    "issue": issue.id,
                    "reason": "low_confidence",
                    "confidence": issue.confidence,
                }
            )
            continue
        if mode == AutoMode.A2 and issue.id not in approved:
            task.pending_confirmation.append(
                {
                    "issue": issue.id,
                    "reason": "manual_mode",
                    "confidence": issue.confidence,
                }
            )
            continue
        try:
            fix = None
            candidate = llm_candidates.get(issue.id)
            if candidate:
                changes = [
                    FixChange(
                        param=str(change["param"]),
                        old=spec.value(str(change["param"])),
                        new=float(change["new"]),
                    )
                    for change in candidate.get("changes", [])
                    if str(change.get("param")) in spec.params
                ]
                if changes:
                    changed = [change.param for change in changes]
                    fix = Fix(
                        fix_id=f"llm-fix::{issue.id}",
                        issue_id=issue.id,
                        changes=changes,
                        affected_features=sorted(affected_features(g, changed)),
                        affected_constraints=sorted(affected_constraints(g, changed)),
                        note=str(candidate.get("reason") or "模型提出参数修复候选"),
                        source="llm-candidate",
                    )
            if fix is None:
                fix = propose_fix(spec, issue, g)
        except Exception as e:  # 候选生成异常：记录并跳过，不中断整个闭环
            task.pending_confirmation.append(
                {"issue": issue.id, "reason": "propose_error", "detail": f"{type(e).__name__}: {e}"}
            )
            continue
        if fix is None:
            task.pending_confirmation.append({"issue": issue.id, "reason": "no_safe_candidate"})
            continue
        if (
            mode == AutoMode.A1
            and issue.id not in approved
            and len(fix.affected_constraints) > 3
        ):
            task.pending_confirmation.append(
                {
                    "issue": issue.id,
                    "reason": "high_impact",
                    "confidence": issue.confidence,
                    "affected_constraints": fix.affected_constraints,
                }
            )
            continue

        used += 1
        fix.budget_used = used
        snapshot = spec.clone()
        task.state = "VERIFYING"
        # 每轮以"本轮修复前的实况"为回归基线（已解决的约束不再被豁免检查）
        baseline_now = {i.constraint_id for i in audit(spec) if i.constraint_id}
        try:
            apply_fix(spec, fix)
            if fix.rolled_back:
                pass  # apply_fix 内部已整体回滚并写明 note
            else:
                validation = validate_model(spec, use_kernel=True)
                fix.model_rebuilt = validation["kernel_checked"] or validation["summary"] is not None
                fix.geometry_valid = bool(validation["valid"])
                fix.validation_evidence = [
                    item["message"] for item in validation["issues"]
                ] or ["模型重建与几何合法性检查通过"]
                introduced = regression_check(spec, baseline_now)
                if not validation["valid"]:
                    _restore(spec, snapshot)
                    fix.rolled_back = True
                    fix.note = "回滚：模型重建或几何合法性检查失败"
                elif introduced:
                    _restore(spec, snapshot)
                    fix.rolled_back = True
                    fix.note = f"回滚：引入回归 {sorted(introduced)}"
                elif not is_resolved(spec, issue.constraint_id):
                    _restore(spec, snapshot)
                    fix.rolled_back = True
                    fix.note = "回滚：目标问题未解决"
                else:
                    fix.regression_passed = True
                    if fix.source == "llm-candidate":
                        llm_accepted += 1
        except Exception as e:  # 任何未预期异常都必须回滚，避免 spec 半污染/状态卡死
            _restore(spec, snapshot)
            fix.rolled_back = True
            fix.regression_passed = False
            fix.note = f"未预期异常已回滚：{type(e).__name__}: {e}"
        task.fixes.append(fix)
        task.state = "FIXING"

    final_validation = validate_model(spec, use_kernel=True)
    remaining = [i.constraint_id for i in audit(spec) if i.constraint_id]
    task.state = (
        "DONE"
        if not remaining and final_validation["valid"]
        else "STOPPED"
    )

    return {
        "task_id": task.id,
        "state": task.state,
        "auto_mode": mode.value,
        "issues": [asdict(i) for i in task.issues],
        "fixes": [asdict(f) for f in task.fixes],
        "pending_confirmation": task.pending_confirmation,
        "budget": {"used": used, "total": budget},
        "resolved": sum(1 for f in task.fixes if f.regression_passed and not f.rolled_back),
        "remaining": remaining,
        "final_issues_total": len(remaining),
        "final_values": {pid: p.value for pid, p in spec.params.items()},
        "final_validation": final_validation,
        "llm_plan": {
            "attempted": llm_attempted,
            "candidate_count": len(llm_candidates),
            "accepted_count": llm_accepted,
        },
    }
