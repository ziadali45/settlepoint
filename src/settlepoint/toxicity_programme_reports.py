"""Programme compliance and history reporting for WET tests.

Per-programme views over the evaluated tests: the latest valid
verdict with exceedance history, and the full evaluated history.
Summary, trend, compare and the filtered exceedance/invalid lists
stay in ``toxicity_reports``, whose shared aggregate helpers this
module reuses; every verdict comes from ``toxicity_evaluation``.
"""

from __future__ import annotations

from typing import Any

from settlepoint import ranking, specs, toxicity
from settlepoint.store import Store
from settlepoint.toxicity_evaluation import evaluated_tests
from settlepoint.toxicity_reports import _constants, _exceedances, _units

Row = dict[str, Any]


def programme_compliance(store: Store, programme_code: str, as_of: str | None = None) -> Row:
    """Latest valid verdict plus exceedance history for a programme."""
    reference = specs.as_of_day(as_of)
    programme = toxicity.get_programme(store, programme_code)
    evaluations = [
        e
        for e in evaluated_tests(store, str(programme["code"]))
        if str(e["sampled_on"]) <= reference.isoformat()
    ]
    valid = [e for e in evaluations if e["valid"] and not e["partial"]]
    latest_valid = valid[-1] if valid else None
    units = _units(valid)
    exceedances = _exceedances(evaluations)
    return {
        "programme_code": programme["code"],
        "plant_code": programme["plant_code"],
        "species": programme["species"],
        "test_kind": programme["test_kind"],
        "endpoint": programme["endpoint"],
        "status": programme["status"],
        "as_of": reference.isoformat(),
        "tu_limit": float(programme["tu_limit"]),
        "control_min_survival_pct": float(programme["control_min_survival_pct"]),
        "tests": len(evaluations),
        "valid_tests": len(valid),
        "invalid_tests": sum(1 for e in evaluations if not e["valid"]),
        "exceedance_tests": len(exceedances),
        "exceedance_rate_pct": ranking.pct(len(exceedances), len(valid), 2),
        "mean_toxic_units": ranking.mean(units, 4),
        "max_toxic_units": round(max(units), 4) if units else None,
        "latest_valid_test": latest_valid["test_code"] if latest_valid else None,
        "latest_sampled_on": latest_valid["sampled_on"] if latest_valid else None,
        "latest_toxic_units": latest_valid["toxic_units"] if latest_valid else None,
        "latest_tu_fraction_of_limit": (
            latest_valid["tu_fraction_of_limit"] if latest_valid else None
        ),
        "compliant": bool(latest_valid and latest_valid["compliant"]),
        **_constants(),
        "partial": latest_valid is None,
    }


def programme_history(store: Store, programme_code: str) -> Row:
    """Every evaluated test for one programme, oldest first."""
    programme = toxicity.get_programme(store, programme_code)
    evaluations = evaluated_tests(store, str(programme["code"]))
    entries = [
        {
            "test_code": e["test_code"],
            "sampled_on": e["sampled_on"],
            "valid": e["valid"],
            "partial": e["partial"],
            "compliant": e["compliant"],
            "toxic_units": e["toxic_units"],
            "tu_limit": e["tu_limit"],
            "tu_fraction_of_limit": e["tu_fraction_of_limit"],
            "noec_pct": e["noec_pct"],
            "loec_pct": e["loec_pct"],
            "problems": e["problems"],
        }
        for e in evaluations
    ]
    return {
        "programme_code": programme["code"],
        "plant_code": programme["plant_code"],
        "test_kind": programme["test_kind"],
        "endpoint": programme["endpoint"],
        "tu_limit": float(programme["tu_limit"]),
        "tests": entries,
        **_constants(),
        "partial": not entries,
    }
