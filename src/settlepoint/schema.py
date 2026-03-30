"""Database schema migrations, append-only and contiguity-checked.

Migration SQL lives in the era modules (``schema_foundation`` through
``schema_dispatch``); this module aggregates them in version order.
Each entry is ``(version, sql)``; ``store`` applies missing versions in
order, each inside its own transaction. Never edit a shipped migration:
add the next version instead, so existing databases upgrade cleanly.
"""

from __future__ import annotations

from settlepoint.schema_air import MIGRATIONS as AIR_MIGRATIONS
from settlepoint.schema_carbon_accounting import MIGRATIONS as CARBON_ACCOUNTING_MIGRATIONS
from settlepoint.schema_control import MIGRATIONS as CONTROL_MIGRATIONS
from settlepoint.schema_dispatch import MIGRATIONS as DISPATCH_MIGRATIONS
from settlepoint.schema_flow import MIGRATIONS as FLOW_MIGRATIONS
from settlepoint.schema_foundation import MIGRATIONS as FOUNDATION_MIGRATIONS
from settlepoint.schema_hydro_cal import MIGRATIONS as HYDRO_CAL_MIGRATIONS
from settlepoint.schema_lab_capacity import MIGRATIONS as LAB_CAPACITY_MIGRATIONS
from settlepoint.schema_network_ops import MIGRATIONS as NETWORK_OPS_MIGRATIONS
from settlepoint.schema_odour_trade import MIGRATIONS as ODOUR_TRADE_MIGRATIONS
from settlepoint.schema_operations import MIGRATIONS as OPERATIONS_MIGRATIONS
from settlepoint.schema_outfall import MIGRATIONS as OUTFALL_MIGRATIONS
from settlepoint.schema_optimisation import MIGRATIONS as OPTIMISATION_MIGRATIONS
from settlepoint.schema_polishing import MIGRATIONS as POLISHING_MIGRATIONS
from settlepoint.schema_process import MIGRATIONS as PROCESS_MIGRATIONS
from settlepoint.schema_permit_forecast import MIGRATIONS as PERMIT_FORECAST_MIGRATIONS
from settlepoint.schema_pump_chem import MIGRATIONS as PUMP_CHEM_MIGRATIONS
from settlepoint.schema_rehab import MIGRATIONS as REHAB_MIGRATIONS
from settlepoint.schema_resilience import MIGRATIONS as RESILIENCE_MIGRATIONS
from settlepoint.schema_resources import MIGRATIONS as RESOURCES_MIGRATIONS
from settlepoint.schema_reuse import MIGRATIONS as REUSE_MIGRATIONS
from settlepoint.schema_safety import MIGRATIONS as SAFETY_MIGRATIONS
from settlepoint.schema_sediment_dbp import MIGRATIONS as SEDIMENT_DBP_MIGRATIONS
from settlepoint.schema_sludge_logistics import MIGRATIONS as SLUDGE_LOGISTICS_MIGRATIONS
from settlepoint.schema_storm_compliance import MIGRATIONS as STORM_COMPLIANCE_MIGRATIONS
from settlepoint.schema_toxicity import MIGRATIONS as TOXICITY_MIGRATIONS
from settlepoint.schema_trade_charging import MIGRATIONS as TRADE_CHARGING_MIGRATIONS
from settlepoint.schema_treatment import MIGRATIONS as TREATMENT_MIGRATIONS

MIGRATIONS: tuple[tuple[int, str], ...] = (
    *FOUNDATION_MIGRATIONS,
    *OPERATIONS_MIGRATIONS,
    *CONTROL_MIGRATIONS,
    *RESOURCES_MIGRATIONS,
    *SAFETY_MIGRATIONS,
    *PROCESS_MIGRATIONS,
    *TREATMENT_MIGRATIONS,
    *POLISHING_MIGRATIONS,
    *OPTIMISATION_MIGRATIONS,
    *DISPATCH_MIGRATIONS,
    *FLOW_MIGRATIONS,
    *AIR_MIGRATIONS,
    *NETWORK_OPS_MIGRATIONS,
    *REUSE_MIGRATIONS,
    *PUMP_CHEM_MIGRATIONS,
    *ODOUR_TRADE_MIGRATIONS,
    *RESILIENCE_MIGRATIONS,
    *LAB_CAPACITY_MIGRATIONS,
    *TRADE_CHARGING_MIGRATIONS,
    *STORM_COMPLIANCE_MIGRATIONS,
    *CARBON_ACCOUNTING_MIGRATIONS,
    *SLUDGE_LOGISTICS_MIGRATIONS,
    *SEDIMENT_DBP_MIGRATIONS,
    *TOXICITY_MIGRATIONS,
    *OUTFALL_MIGRATIONS,
    *REHAB_MIGRATIONS,
    *PERMIT_FORECAST_MIGRATIONS,
    *HYDRO_CAL_MIGRATIONS,
)

# The version a fully migrated database reports; bump with each new
# migration appended in the era modules.
SCHEMA_VERSION = 106
