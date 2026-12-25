"""Unit tests for horosa_skill.xuanshu_contract (isolated XuanShu v0.57.0 hardening)."""
from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from horosa_skill import __version__
from horosa_skill.xuanshu_contract import (
    BASE_COMMIT_SHA,
    BASE_TAG,
    ENGINE_LICENSE,
    ENGINE_PACKAGE,
    atomic_write_artifact,
    build_identity_envelope,
    enforce_synthesis_filled,
    validate_hecan_contract,
    validate_identity_separation,
)


def _valid_hecan_template() -> dict:
    return {
        "ok": True,
        "schema": "horosa.skill.hecan.v1",
        "cross_validation": True,
        "techniques": [
            {"tool": "bazi_birth", "ok": True},
            {"tool": "ziwei_birth", "ok": True},
        ],
        "results": {
            "bazi_birth": {
                "input_normalized": {"date": "1995-06-03", "time": "05:30", "zone": "+08:00", "lat": 31.23, "lon": 121.47},
                "data": {"technique_card": {"technique": "bazi_birth"}},
            },
            "ziwei_birth": {
                "input_normalized": {"date": "1995-06-03", "time": "05:30", "zone": "+08:00", "lat": 31.23, "lon": 121.47},
                "data": {"technique_card": {"technique": "ziwei_birth"}},
            },
        },
        "consistency": {
            "setting_conflicts": [],
            "export_contract_unclean": [],
            "compute_mismatched": [],
            "all_clear": True,
        },
        "synthesis_contract": {
            "instructions": ["disclose divergence"],
            "ai_fillable": {
                "cross_validation": [],
                "convergence": "",
                "divergence": "",
                "final_answer": "",
            },
        },
    }


def test_valid_hecan_template_passes() -> None:
    verdict = validate_hecan_contract(
        _valid_hecan_template(),
        expected_birth={"date": "1995-06-03", "time": "05:30", "zone": "+08:00", "lat": 31.23, "lon": 121.47},
    )
    assert verdict["ok"] is True
    assert verdict["code"] is None
    assert verdict["errors"] == []
    assert verdict["checked_tools"] == ["bazi_birth", "ziwei_birth"]


def test_missing_synthesis_contract_fails_closed() -> None:
    tpl = _valid_hecan_template()
    tpl.pop("synthesis_contract")
    verdict = validate_hecan_contract(tpl)
    assert verdict["ok"] is False
    assert verdict["code"] == "xuanshu.contract.missing_synthesis_contract"


def test_missing_required_fillable_field_fails_closed() -> None:
    tpl = _valid_hecan_template()
    tpl["synthesis_contract"]["ai_fillable"].pop("divergence")
    verdict = validate_hecan_contract(tpl)
    assert verdict["ok"] is False
    assert verdict["code"] == "xuanshu.contract.missing_field"
    assert any(e["field"] == "synthesis_contract.ai_fillable.divergence" for e in verdict["errors"])


def test_missing_technique_card_fails_closed() -> None:
    tpl = _valid_hecan_template()
    tpl["results"]["ziwei_birth"]["data"].pop("technique_card")
    verdict = validate_hecan_contract(tpl)
    assert verdict["ok"] is False
    assert verdict["code"] == "xuanshu.contract.missing_card"
    assert any(e["details"]["tool"] == "ziwei_birth" for e in verdict["errors"])


def test_mismatched_chart_against_expected_birth_fails_closed() -> None:
    tpl = _valid_hecan_template()
    tpl["results"]["ziwei_birth"]["input_normalized"]["time"] = "07:30"
    verdict = validate_hecan_contract(
        tpl,
        expected_birth={"date": "1995-06-03", "time": "05:30", "zone": "+08:00"},
    )
    assert verdict["ok"] is False
    assert verdict["code"] == "xuanshu.contract.chart_mismatch"
    assert any(e["details"]["tool"] == "ziwei_birth" for e in verdict["errors"])


def test_pairwise_mismatched_charts_fail_closed() -> None:
    tpl = _valid_hecan_template()
    tpl["results"]["ziwei_birth"]["input_normalized"]["date"] = "1995-06-04"
    verdict = validate_hecan_contract(tpl)
    assert verdict["ok"] is False
    assert verdict["code"] == "xuanshu.contract.chart_mismatch"


def test_single_technique_cannot_claim_cross_validation_or_all_clear() -> None:
    tpl = _valid_hecan_template()
    tpl["techniques"] = [{"tool": "bazi_birth", "ok": True}]
    tpl["cross_validation"] = True
    tpl["consistency"]["all_clear"] = True
    verdict = validate_hecan_contract(tpl)
    codes = {e["code"] for e in verdict["errors"]}
    assert verdict["ok"] is False
    assert "xuanshu.contract.insufficient_techniques" in codes
    assert "xuanshu.contract.false_all_clear" in codes


def test_enforce_synthesis_filled_guards_empty_slots_and_citations() -> None:
    empty_res = enforce_synthesis_filled(_valid_hecan_template()["synthesis_contract"])
    assert empty_res["ok"] is False
    codes = {e["code"] for e in empty_res["errors"]}
    assert "xuanshu.contract.empty_cross_validation" in codes
    assert "xuanshu.contract.empty_field" in codes

    filled = {
        "ai_fillable": {
            "cross_validation": [
                {"tool": "bazi_birth", "conclusion": "日主丙火", "evidence_lines": ["四柱:己卯 丁卯 丙申 甲午"]},
                {"tool": "ziwei_birth", "conclusion": "命宫癸酉", "evidence_lines": ["宫位总览:命宫"]},
            ],
            "convergence": "两派均提示表达欲强。",
            "divergence": "八字侧重火木流通，紫微侧重命宫紫微贪狼组合。",
            "final_answer": "综合对照两盘，结论与分歧如上。",
        }
    }
    assert enforce_synthesis_filled(filled)["ok"] is True

    missing_ev = {
        "ai_fillable": {
            **filled["ai_fillable"],
            "cross_validation": [{"tool": "bazi_birth", "conclusion": "日主丙火", "evidence_lines": []}],
        }
    }
    ev_res = enforce_synthesis_filled(missing_ev)
    assert ev_res["ok"] is False
    assert ev_res["code"] == "xuanshu.contract.missing_evidence"


def test_identity_envelope_separates_agent_and_engine() -> None:
    rev = "a" * 40
    env = build_identity_envelope(revision_sha=rev)
    assert env["identity"]["product"] == {"name": "玄枢", "name_en": "XuanShu"}
    assert env["identity"]["agent"]["name"] == "玄枢"
    assert env["identity"]["engine"] == {
        "name": "星阙 Horosa",
        "package": ENGINE_PACKAGE,
        "version": __version__,
        "license": ENGINE_LICENSE,
        "base_tag": BASE_TAG,
        "base_commit_sha": BASE_COMMIT_SHA,
        "revision_sha": rev,
    }
    assert validate_identity_separation(env)["ok"] is True

    conflated = build_identity_envelope(agent_name="星阙 Horosa")
    bad = validate_identity_separation(conflated)
    assert bad["ok"] is False
    assert bad["code"] == "xuanshu.identity.conflated"


def test_atomic_write_artifact_writes_sha256_and_size(tmp_path: Path) -> None:
    target = tmp_path / "out" / "report.json"
    body = '{"ok": true, "value": "玄枢"}\n'
    meta = atomic_write_artifact(target, body, format_name="json")
    raw = body.encode("utf-8")
    assert meta == {
        "path": str(target),
        "format": "json",
        "file_size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "atomic": True,
    }
    assert target.read_bytes() == raw
    assert list(target.parent.glob(".xuanshu-artifact-*.tmp")) == []


def test_atomic_write_artifact_fallback_marks_degraded_fields(tmp_path: Path) -> None:
    target = tmp_path / "report.pdf"

    def boom() -> bytes:
        raise RuntimeError("font missing")

    fallback = "# Fallback report\n"
    meta = atomic_write_artifact(
        target,
        boom,
        format_name="pdf",
        fallback_content=fallback,
        fallback_suffix=".md",
        fallback_format="markdown",
    )
    fb_path = tmp_path / "report.md"
    assert not target.exists()
    assert fb_path.read_text(encoding="utf-8") == fallback
    assert meta["path"] == str(fb_path)
    assert meta["requested_output_path"] == str(target)
    assert meta["format"] == "markdown"
    assert meta["degraded_from"] == "pdf"
    assert "RuntimeError: font missing" in meta["degrade_reason"]
    assert meta["file_size"] == len(fallback.encode("utf-8"))
    assert meta["sha256"] == hashlib.sha256(fallback.encode("utf-8")).hexdigest()


def test_atomic_write_artifact_propagates_base_exception(tmp_path: Path) -> None:
    target = tmp_path / "cancelled.pdf"

    def cancel() -> bytes:
        raise KeyboardInterrupt("cancelled")

    with pytest.raises(KeyboardInterrupt):
        atomic_write_artifact(target, cancel, format_name="pdf", fallback_content="unused")
    assert not target.exists()
    assert not tmp_path.joinpath("cancelled.md").exists()
