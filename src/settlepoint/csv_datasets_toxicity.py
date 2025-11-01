"""CSV dataset definitions for whole-effluent toxicity testing.

Each dataset is a fixed, literal query with bound plant/since/
until filter parameters; ``csv_export`` merges these into the
closed export registry. Toxicity rows reach their plant through
the programme that owns the test.
"""

from __future__ import annotations

# dataset -> (columns, query with plant/since/until nullable parameters)
TOXICITY_DATASETS: dict[str, tuple[tuple[str, ...], str]] = {
    "toxicity_tests": (
        (
            "plant_code",
            "programme_code",
            "code",
            "sampled_on",
            "started_on",
            "laboratory",
            "control_survival_pct",
            "temperature_c",
            "dissolved_oxygen_mg_l",
            "ph",
            "status",
        ),
        "SELECT p.plant_code, t.programme_code, t.code, t.sampled_on,"
        " t.started_on, t.laboratory, t.control_survival_pct,"
        " t.temperature_c, t.dissolved_oxygen_mg_l, t.ph, t.status"
        " FROM toxicity_tests t"
        " JOIN toxicity_programmes p ON p.code = t.programme_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR t.sampled_on >= ?) AND (? IS NULL OR t.sampled_on <= ?)"
        " ORDER BY t.sampled_on, t.programme_code, t.code",
    ),
    "toxicity_dilutions": (
        (
            "plant_code",
            "programme_code",
            "test_code",
            "sampled_on",
            "effluent_pct",
            "replicates",
            "mean_response",
            "sd_response",
        ),
        "SELECT p.plant_code, t.programme_code, d.test_code, t.sampled_on,"
        " d.effluent_pct, d.replicates, d.mean_response, d.sd_response"
        " FROM toxicity_dilutions d"
        " JOIN toxicity_tests t ON t.code = d.test_code"
        " JOIN toxicity_programmes p ON p.code = t.programme_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR t.sampled_on >= ?) AND (? IS NULL OR t.sampled_on <= ?)"
        " ORDER BY t.sampled_on, d.test_code, d.effluent_pct",
    ),
    "toxicity_retests": (
        (
            "plant_code",
            "programme_code",
            "test_code",
            "code",
            "requested_on",
            "reason",
            "owner",
            "due_on",
            "status",
            "replacement_test_code",
            "completed_on",
        ),
        "SELECT p.plant_code, t.programme_code, r.test_code, r.code,"
        " r.requested_on, r.reason, r.owner, r.due_on, r.status,"
        " r.replacement_test_code, r.completed_on"
        " FROM toxicity_retests r"
        " JOIN toxicity_tests t ON t.code = r.test_code"
        " JOIN toxicity_programmes p ON p.code = t.programme_code"
        " WHERE (? IS NULL OR p.plant_code = ?)"
        " AND (? IS NULL OR r.requested_on >= ?) AND (? IS NULL OR r.requested_on <= ?)"
        " ORDER BY r.requested_on, r.code",
    ),
}
