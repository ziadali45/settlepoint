"""CSV dataset definitions for trade-effluent charging depth.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these into the
closed export registry.
"""

from __future__ import annotations

# dataset -> (columns, query with plant/since/until nullable parameters)
TRADE_CHARGING_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "charge_strength_samples": (
        (
            "plant_code",
            "consent_code",
            "campaign_code",
            "code",
            "sampled_on",
            "sample_kind",
            "aliquots",
            "composite_hours",
            "bod_mg_l",
            "ss_mg_l",
            "status",
        ),
        "SELECT c.plant_code, camp.consent_code, s.campaign_code, s.code,"
        " s.sampled_on, camp.sample_kind, s.aliquots, s.composite_hours,"
        " s.bod_mg_l, s.ss_mg_l, s.status FROM charge_strength_samples s"
        " JOIN charge_sampling_campaigns camp ON camp.code = s.campaign_code"
        " JOIN trade_consents c ON c.code = camp.consent_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR s.sampled_on >= ?) AND (? IS NULL OR s.sampled_on <= ?)"
        " ORDER BY s.sampled_on, s.campaign_code, s.code",
    ),
    "charge_adjustments": (
        (
            "plant_code",
            "customer_code",
            "consent_code",
            "charge_code",
            "code",
            "kind",
            "reason_code",
            "amount_cents",
            "status",
            "requested_by",
            "decided_by",
            "applied_on",
        ),
        "SELECT c.plant_code, c.customer_code, ch.consent_code, a.charge_code,"
        " a.code, a.kind, a.reason_code, a.amount_cents, a.status,"
        " a.requested_by, a.decided_by, a.applied_on FROM charge_adjustments a"
        " JOIN consent_charges ch ON ch.code = a.charge_code"
        " JOIN trade_consents c ON c.code = ch.consent_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR ch.period_start >= ?)"
        " AND (? IS NULL OR ch.period_end <= ?)"
        " ORDER BY ch.period_start, a.charge_code, a.code",
    ),
    "charge_reconciliations": (
        (
            "plant_code",
            "consent_code",
            "charge_code",
            "code",
            "period_start",
            "period_end",
            "estimated_volume_m3",
            "actual_volume_m3",
            "estimated_cents",
            "actual_cents",
            "variance_cents",
            "status",
        ),
        "SELECT c.plant_code, r.consent_code, r.charge_code, r.code,"
        " r.period_start, r.period_end, r.estimated_volume_m3,"
        " r.actual_volume_m3, r.estimated_cents, r.actual_cents,"
        " r.variance_cents, r.status FROM charge_reconciliations r"
        " JOIN trade_consents c ON c.code = r.consent_code"
        " WHERE (? IS NULL OR c.plant_code = ?)"
        " AND (? IS NULL OR r.period_start >= ?)"
        " AND (? IS NULL OR r.period_end <= ?)"
        " ORDER BY r.period_start, r.consent_code, r.code",
    ),
}
