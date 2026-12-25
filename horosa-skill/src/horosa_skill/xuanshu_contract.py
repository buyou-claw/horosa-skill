"""Minimal contract-hardening helpers for XuanShu integration over horosa-skill v0.57.0.

This module intentionally does NOT alter any calculation algorithm, MCP tool truth value,
or existing upstream envelope shape. It provides three pure, non-invasive guards/helpers:

1. ``validate_hecan_contract`` / ``enforce_synthesis_filled`` — fail-closed checks for
   ``synthesis_contract``, per-technique ``technique_card`` presence, and natal chart
   coordinate agreement (structured error codes, never silent partial pass).
2. ``build_identity_envelope`` / ``validate_identity_separation`` — explicit field
   separation between upper-layer agent/product identity and the underlying Horosa engine.
3. ``atomic_write_artifact`` — sibling temp file + atomic ``os.replace`` (via
   ``fsretry.replace``) with ``sha256``, ``file_size``, and explicit ``degraded_from`` /
   ``degrade_reason`` markers on ordinary render fallback.
"""
from __future__ import annotations

import hashlib
import os
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from horosa_skill import __version__, fsretry

BASE_TAG = "v0.57.0"
BASE_COMMIT_SHA = "ebf15a7d3944c1ff0dc4823423f74d12ba4756c6"
ENGINE_NAME = "星阙 Horosa"
ENGINE_PACKAGE = "horosa-skill"
ENGINE_LICENSE = "AGPL-3.0-only"

REQUIRED_FILLABLE_FIELDS: tuple[str, ...] = (
    "cross_validation",
    "convergence",
    "divergence",
    "final_answer",
)
NATAL_COMPARE_FIELDS: tuple[str, ...] = ("date", "time", "zone", "lat", "lon")
_TMP_PREFIX = ".xuanshu-artifact-"


def _err(code: str, message: str, *, field: str | None = None, details: dict[str, Any] | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {"code": code, "message": message}
    if field is not None:
        item["field"] = field
    if details:
        item["details"] = details
    return item


def _extract_card(row: Mapping[str, Any], results: Mapping[str, Any]) -> Mapping[str, Any] | None:
    direct = row.get("technique_card")
    if isinstance(direct, Mapping):
        return direct
    tool = row.get("tool")
    if isinstance(tool, str) and isinstance(results.get(tool), Mapping):
        env = results[tool]
        data = env.get("data")
        if isinstance(data, Mapping) and isinstance(data.get("technique_card"), Mapping):
            return data["technique_card"]
    return None


def _extract_birth(row: Mapping[str, Any], results: Mapping[str, Any]) -> Mapping[str, Any] | None:
    direct = row.get("input_normalized")
    if isinstance(direct, Mapping):
        return direct
    tool = row.get("tool")
    if isinstance(tool, str) and isinstance(results.get(tool), Mapping):
        inp = results[tool].get("input_normalized")
        if isinstance(inp, Mapping):
            return inp
    return None


def _norm_coord(field: str, value: Any) -> str:
    if value is None:
        return ""
    if field in ("lat", "lon"):
        try:
            return f"{float(value):.4f}"
        except (TypeError, ValueError):
            return str(value).strip()
    return str(value).strip()


def validate_hecan_contract(
    template: Any,
    *,
    expected_birth: Mapping[str, Any] | None = None,
    require_card: bool = True,
    require_cross_validation: bool = False,
) -> dict[str, Any]:
    """Validate a ``horosa_hecan`` template strictly without silent partial pass.

    Returns a structured verdict ``{ok, code, message, errors, warnings, checked_tools}``.
    """
    errors: list[dict[str, Any]] = []
    warnings: list[str] = []
    checked_tools: list[str] = []

    if not isinstance(template, Mapping):
        err = _err(
            "xuanshu.contract.invalid_envelope",
            "合参载荷必须是映射对象 / Hecan template must be a mapping.",
            field="template",
        )
        return {
            "ok": False,
            "code": err["code"],
            "message": err["message"],
            "errors": [err],
            "warnings": [],
            "checked_tools": [],
        }

    contract = template.get("synthesis_contract")
    if not isinstance(contract, Mapping):
        errors.append(
            _err(
                "xuanshu.contract.missing_synthesis_contract",
                "缺少 synthesis_contract 契约对象 / Missing synthesis_contract object.",
                field="synthesis_contract",
            )
        )
    else:
        fillable = contract.get("ai_fillable")
        if not isinstance(fillable, Mapping):
            errors.append(
                _err(
                    "xuanshu.contract.missing_ai_fillable",
                    "synthesis_contract 缺少 ai_fillable 槽位对象 / Missing synthesis_contract.ai_fillable.",
                    field="synthesis_contract.ai_fillable",
                )
            )
        else:
            for key in REQUIRED_FILLABLE_FIELDS:
                if key not in fillable:
                    errors.append(
                        _err(
                            "xuanshu.contract.missing_field",
                            f"synthesis_contract.ai_fillable 缺少必填字段 {key} / Missing required field {key}.",
                            field=f"synthesis_contract.ai_fillable.{key}",
                        )
                    )
            if "cross_validation" in fillable and not isinstance(fillable["cross_validation"], list):
                errors.append(
                    _err(
                        "xuanshu.contract.invalid_field_type",
                        "synthesis_contract.ai_fillable.cross_validation 必须为列表 / Must be a list.",
                        field="synthesis_contract.ai_fillable.cross_validation",
                    )
                )

    techniques = template.get("techniques")
    if not isinstance(techniques, list) or not techniques:
        errors.append(
            _err(
                "xuanshu.contract.missing_techniques",
                "缺少有效的 techniques 列表 / Missing non-empty techniques list.",
                field="techniques",
            )
        )
        techniques_list: list[Any] = []
    else:
        techniques_list = techniques

    results_raw = template.get("results")
    results: Mapping[str, Any] = results_raw if isinstance(results_raw, Mapping) else {}
    succeeded: list[str] = []
    birth_samples: list[tuple[str, dict[str, str]]] = []

    for idx, row in enumerate(techniques_list):
        if not isinstance(row, Mapping):
            errors.append(
                _err(
                    "xuanshu.contract.invalid_technique_row",
                    f"techniques[{idx}] 不是对象 / Technique row is not a mapping.",
                    field=f"techniques[{idx}]",
                )
            )
            continue
        tool = str(row.get("tool") or "").strip()
        if not tool:
            errors.append(
                _err(
                    "xuanshu.contract.missing_field",
                    f"techniques[{idx}] 缺少 tool / Missing tool name.",
                    field=f"techniques[{idx}].tool",
                )
            )
            continue
        checked_tools.append(tool)
        if row.get("ok") is True:
            succeeded.append(tool)
            if require_card and _extract_card(row, results) is None:
                errors.append(
                    _err(
                        "xuanshu.contract.missing_card",
                        f"技法 {tool} 缺少技法依据卡 technique_card / Missing technique_card for {tool}.",
                        field=f"techniques[{idx}].technique_card",
                        details={"tool": tool},
                    )
                )
            birth = _extract_birth(row, results)
            if birth is not None:
                coords = {k: _norm_coord(k, birth.get(k)) for k in NATAL_COMPARE_FIELDS if birth.get(k) is not None}
                if coords:
                    birth_samples.append((tool, coords))

    cross_flag = template.get("cross_validation")
    if cross_flag is True and len(succeeded) < 2:
        errors.append(
            _err(
                "xuanshu.contract.insufficient_techniques",
                f"cross_validation=true 但成功技法仅 {len(succeeded)} 个 / Fewer than 2 succeeded techniques.",
                field="cross_validation",
                details={"succeeded": succeeded},
            )
        )
    if require_cross_validation and len(succeeded) < 2:
        errors.append(
            _err(
                "xuanshu.contract.insufficient_techniques",
                f"需要至少 2 个成功技法以完成合参（当前 {len(succeeded)} 个）/ At least 2 succeeded techniques required.",
                field="techniques",
                details={"succeeded": succeeded},
            )
        )

    consistency = template.get("consistency")
    if not isinstance(consistency, Mapping):
        errors.append(
            _err(
                "xuanshu.contract.missing_consistency",
                "缺少 consistency 四项一致性摘要 / Missing consistency block.",
                field="consistency",
            )
        )
    else:
        for key in ("setting_conflicts", "export_contract_unclean", "compute_mismatched", "all_clear"):
            if key not in consistency:
                errors.append(
                    _err(
                        "xuanshu.contract.missing_field",
                        f"consistency 缺少字段 {key} / Missing consistency.{key}.",
                        field=f"consistency.{key}",
                    )
                )
        if len(succeeded) < 2 and consistency.get("all_clear") is True:
            errors.append(
                _err(
                    "xuanshu.contract.false_all_clear",
                    "成功技法不足 2 个时 consistency.all_clear 不得为 true / all_clear cannot be true with <2 techniques.",
                    field="consistency.all_clear",
                )
            )

    # Check chart coordinate agreement against expected_birth and pairwise among techniques.
    if expected_birth is not None:
        exp_norm = {k: _norm_coord(k, expected_birth.get(k)) for k in NATAL_COMPARE_FIELDS if expected_birth.get(k) is not None}
        for tool, coords in birth_samples:
            diff = {
                k: {"expected": exp_norm[k], "actual": coords[k]}
                for k in exp_norm
                if k in coords and exp_norm[k] != coords[k]
            }
            if diff:
                errors.append(
                    _err(
                        "xuanshu.contract.chart_mismatch",
                        f"技法 {tool} 盘面坐标与预期生辰不一致 / Chart coordinates mismatch expected birth for {tool}.",
                        field=f"results.{tool}.input_normalized",
                        details={"tool": tool, "diff": diff},
                    )
                )
    elif len(birth_samples) >= 2:
        ref_tool, ref_coords = birth_samples[0]
        for tool, coords in birth_samples[1:]:
            diff = {
                k: {ref_tool: ref_coords[k], tool: coords[k]}
                for k in ref_coords
                if k in coords and ref_coords[k] != coords[k]
            }
            if diff:
                errors.append(
                    _err(
                        "xuanshu.contract.chart_mismatch",
                        f"技法 {ref_tool} 与 {tool} 盘面坐标不一致 / Chart coordinates differ between {ref_tool} and {tool}.",
                        field="techniques",
                        details={"reference_tool": ref_tool, "tool": tool, "diff": diff},
                    )
                )

    if len(succeeded) == 1 and not require_cross_validation:
        warnings.append("单技法结果不可视为交叉印证 / Single-technique result is not a cross-validation.")

    ok = not errors
    return {
        "ok": ok,
        "code": None if ok else errors[0]["code"],
        "message": None if ok else errors[0]["message"],
        "errors": errors,
        "warnings": warnings,
        "checked_tools": checked_tools,
    }


def enforce_synthesis_filled(synthesis_contract: Any) -> dict[str, Any]:
    """Ensure a filled ``synthesis_contract`` contains explicit conclusions and divergence disclosure."""
    errors: list[dict[str, Any]] = []
    if not isinstance(synthesis_contract, Mapping):
        err = _err(
            "xuanshu.contract.missing_synthesis_contract",
            "缺少 synthesis_contract / Missing synthesis_contract.",
            field="synthesis_contract",
        )
        return {"ok": False, "code": err["code"], "message": err["message"], "errors": [err]}

    fillable = synthesis_contract.get("ai_fillable")
    if not isinstance(fillable, Mapping):
        err = _err(
            "xuanshu.contract.missing_ai_fillable",
            "缺少 synthesis_contract.ai_fillable / Missing ai_fillable.",
            field="synthesis_contract.ai_fillable",
        )
        return {"ok": False, "code": err["code"], "message": err["message"], "errors": [err]}

    cv = fillable.get("cross_validation")
    if not isinstance(cv, list) or not cv:
        errors.append(
            _err(
                "xuanshu.contract.empty_cross_validation",
                "cross_validation 列表为空 / cross_validation must be a non-empty list.",
                field="synthesis_contract.ai_fillable.cross_validation",
            )
        )
    else:
        for idx, item in enumerate(cv):
            if not isinstance(item, Mapping):
                errors.append(
                    _err(
                        "xuanshu.contract.invalid_field_type",
                        f"cross_validation[{idx}] 必须为对象 / Entry must be a mapping.",
                        field=f"synthesis_contract.ai_fillable.cross_validation[{idx}]",
                    )
                )
                continue
            if not str(item.get("conclusion") or "").strip():
                errors.append(
                    _err(
                        "xuanshu.contract.empty_conclusion",
                        f"cross_validation[{idx}] 缺少 conclusion / Missing conclusion.",
                        field=f"synthesis_contract.ai_fillable.cross_validation[{idx}].conclusion",
                    )
                )
            ev = item.get("evidence_lines")
            if not isinstance(ev, list) or not [x for x in ev if str(x).strip()]:
                errors.append(
                    _err(
                        "xuanshu.contract.missing_evidence",
                        f"cross_validation[{idx}] 缺少 evidence_lines 出处 / Missing evidence_lines citations.",
                        field=f"synthesis_contract.ai_fillable.cross_validation[{idx}].evidence_lines",
                    )
                )

    for text_key in ("convergence", "divergence", "final_answer"):
        if not str(fillable.get(text_key) or "").strip():
            errors.append(
                _err(
                    "xuanshu.contract.empty_field",
                    f"synthesis_contract.ai_fillable.{text_key} 不可为空（无分歧须显式说明） / Field {text_key} must be non-empty.",
                    field=f"synthesis_contract.ai_fillable.{text_key}",
                )
            )

    ok = not errors
    return {
        "ok": ok,
        "code": None if ok else errors[0]["code"],
        "message": None if ok else errors[0]["message"],
        "errors": errors,
    }


def build_identity_envelope(
    *,
    product_name: str = "玄枢",
    product_name_en: str = "XuanShu",
    agent_name: str = "玄枢",
    agent_name_en: str = "XuanShu",
    agent_role: str = "确定性排盘解读助手",
    revision_sha: str | None = None,
) -> dict[str, Any]:
    """Build SPEC §1.1 identity metadata keeping engine and agent strictly separate."""
    engine: dict[str, Any] = {
        "name": ENGINE_NAME,
        "package": ENGINE_PACKAGE,
        "version": __version__,
        "license": ENGINE_LICENSE,
        "base_tag": BASE_TAG,
        "base_commit_sha": BASE_COMMIT_SHA,
    }
    if revision_sha is not None:
        engine["revision_sha"] = revision_sha
    return {
        "identity": {
            "product": {"name": product_name, "name_en": product_name_en},
            "agent": {"name": agent_name, "name_en": agent_name_en, "role": agent_role},
            "engine": engine,
        }
    }


def validate_identity_separation(payload: Any) -> dict[str, Any]:
    """Verify product, agent, and engine metadata are distinct structured objects."""
    errors: list[dict[str, Any]] = []
    if not isinstance(payload, Mapping) or not isinstance(payload.get("identity"), Mapping):
        err = _err(
            "xuanshu.identity.missing_envelope",
            "缺少 identity 元信息对象 / Missing identity object.",
            field="identity",
        )
        return {"ok": False, "code": err["code"], "message": err["message"], "errors": [err]}

    ident = payload["identity"]
    for block in ("product", "agent", "engine"):
        if not isinstance(ident.get(block), Mapping):
            errors.append(
                _err(
                    "xuanshu.identity.missing_block",
                    f"identity 缺少 {block} 分字段 / Missing identity.{block}.",
                    field=f"identity.{block}",
                )
            )
    if errors:
        return {"ok": False, "code": errors[0]["code"], "message": errors[0]["message"], "errors": errors}

    agent = ident["agent"]
    engine = ident["engine"]
    if not str(agent.get("name") or "").strip():
        errors.append(
            _err(
                "xuanshu.identity.missing_field",
                "identity.agent.name 不可为空 / identity.agent.name must be non-empty.",
                field="identity.agent.name",
            )
        )
    if engine.get("package") != ENGINE_PACKAGE:
        errors.append(
            _err(
                "xuanshu.identity.engine_mismatch",
                f"identity.engine.package 必须为 {ENGINE_PACKAGE} / identity.engine.package must equal {ENGINE_PACKAGE}.",
                field="identity.engine.package",
            )
        )
    if engine.get("license") != ENGINE_LICENSE:
        errors.append(
            _err(
                "xuanshu.identity.license_mismatch",
                f"identity.engine.license 必须为 {ENGINE_LICENSE} / identity.engine.license must equal {ENGINE_LICENSE}.",
                field="identity.engine.license",
            )
        )
    if str(agent.get("name") or "").strip() and str(agent.get("name")).strip() == str(engine.get("name") or "").strip():
        errors.append(
            _err(
                "xuanshu.identity.conflated",
                "上层 agent.name 与底层 engine.name 不得混为一谈 / Agent identity must be distinct from engine name.",
                field="identity.agent.name",
            )
        )
    ok = not errors
    return {
        "ok": ok,
        "code": None if ok else errors[0]["code"],
        "message": None if ok else errors[0]["message"],
        "errors": errors,
    }


def _atomic_write_bytes(target_path: Path, data: bytes) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(target_path.parent), prefix=_TMP_PREFIX, suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
        fsretry.replace(tmp_path, target_path)
        return target_path
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def atomic_write_artifact(
    target_path: Path | str,
    content: bytes | str | Callable[[], bytes | str],
    *,
    format_name: str,
    fallback_content: bytes | str | None = None,
    fallback_suffix: str = ".md",
    fallback_format: str = "markdown",
) -> dict[str, Any]:
    """Write an artifact atomically via sibling temp file + ``os.replace``.

    If ``content`` is a callable and raises an ordinary ``Exception`` while ``fallback_content``
    is provided, the fallback artifact is written atomically instead and the returned metadata
    carries explicit ``degraded_from`` and ``degrade_reason`` fields. ``BaseException``
    (cancellation, ``KeyboardInterrupt``, ``SystemExit``) always propagates untouched.
    """
    target = Path(target_path)
    primary_fmt = format_name.strip().lower()
    if not primary_fmt:
        raise ValueError("format_name 不能为空 / format_name must be non-empty")

    try:
        raw = content() if callable(content) else content
        payload = raw.encode("utf-8") if isinstance(raw, str) else bytes(raw)
        final_path = _atomic_write_bytes(target, payload)
        return {
            "path": str(final_path),
            "format": primary_fmt,
            "file_size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "atomic": True,
        }
    except Exception as exc:
        if fallback_content is None:
            raise
        fb_raw = fallback_content
        fb_bytes = fb_raw.encode("utf-8") if isinstance(fb_raw, str) else bytes(fb_raw)
        suffix = fallback_suffix if fallback_suffix.startswith(".") else f".{fallback_suffix}"
        fallback_path = target.with_suffix(suffix)
        final_path = _atomic_write_bytes(fallback_path, fb_bytes)
        return {
            "path": str(final_path),
            "requested_output_path": str(target),
            "format": fallback_format.strip().lower(),
            "file_size": len(fb_bytes),
            "sha256": hashlib.sha256(fb_bytes).hexdigest(),
            "atomic": True,
            "degraded_from": primary_fmt,
            "degrade_reason": f"{type(exc).__name__}: {exc}",
        }
