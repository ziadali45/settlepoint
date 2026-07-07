"""Dual-sourcing and shortage risk for chemical supply.

Cover, consumption and reorder points live in
``chem_supply_risk``; this module scores how exposed a plant is
when supply fails: whether two independent suppliers can cover a
chemical, and the shortage risk score built from cover, sourcing
and primary-supplier reliability.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from settlepoint import chem_supply_risk, chemicals, plants, specs
from settlepoint.store import Store

Row = dict[str, Any]


def _dual_payload(
    plant_code: str, chemical_code: str, reference: date, contracts: list[Row]
) -> Row:
    """Dual-sourcing verdict from already-fetched active contracts."""
    suppliers = sorted({str(contract["supplier_code"]) for contract in contracts})
    primaries = [c for c in contracts if c["role"] == "primary"]
    alternates = [c for c in contracts if c["role"] == "alternate"]
    problems = []
    if not primaries:
        problems.append("no_primary_contract")
    if not alternates:
        problems.append("no_alternate_contract")
    if len(suppliers) < 2:
        problems.append("single_supplier")
    expiring = [
        str(contract["code"])
        for contract in contracts
        if contract["ends_on"] is not None
        and (specs.parse_date(str(contract["ends_on"]), "ends_on") - reference).days <= 30
    ]
    if expiring:
        problems.append("contract_expiring_within_30_days")
    return {
        "plant_code": plant_code,
        "chemical_code": chemical_code,
        "as_of": reference.isoformat(),
        "active_contracts": len(contracts),
        "suppliers": suppliers,
        "supplier_count": len(suppliers),
        "primary_contracts": [str(c["code"]) for c in primaries],
        "alternate_contracts": [str(c["code"]) for c in alternates],
        "expiring_contracts": expiring,
        "dual_sourced": len(suppliers) >= 2 and bool(primaries) and bool(alternates),
        "problems": problems,
        "partial": not contracts,
    }


def dual_sourcing_check(
    store: Store, plant_code: str, chemical_code: str, *, as_of: str | None = None
) -> Row:
    """Whether two independent suppliers can cover this chemical."""
    reference = specs.as_of_day(as_of)
    plant = plants.get_plant(store, plant_code)
    chemical = chemicals.get_chemical(store, chemical_code)
    contracts = chem_supply_risk.active_contracts(
        store, str(plant["code"]), str(chemical["code"]), reference.isoformat()
    )
    return _dual_payload(str(plant["code"]), str(chemical["code"]), reference, contracts)
