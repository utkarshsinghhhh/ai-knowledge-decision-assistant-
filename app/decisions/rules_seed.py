"""Seeded policy rules for the two demo organizations.

These are the deterministic "System 1" facts the LLM is allowed to reference.
In production they would be extracted from the documents and approved by an admin.
"""

NORTHFIELD_RULES = [
    {
        "rule_key": "merit_gpa_min",
        "kind": "boolean",
        "label": "CGPA of 8.0 or above",
        "config": {"field": "gpa", "op": ">=", "value": 8.0},
        "source": ("Scholarship_Rules_2026.pdf", 1),
    },
    {
        "rule_key": "merit_year_min",
        "kind": "boolean",
        "label": "Second year or above",
        "config": {"field": "year", "op": ">=", "value": 2},
        "source": ("Scholarship_Rules_2026.pdf", 1),
    },
    {
        "rule_key": "merit_attendance_min",
        "kind": "boolean",
        "label": "Attendance of 75% or above",
        "config": {"field": "attendance_pct", "op": ">=", "value": 75},
        "source": ("Scholarship_Rules_2026.pdf", 1),
    },
    {
        "rule_key": "merit_no_full_scholarship",
        "kind": "boolean",
        "label": "No other full-tuition scholarship",
        "config": {
            "field": "existing_scholarships",
            "op": "not_in",
            "value": ["full_tuition", "full"],
        },
        "source": ("Scholarship_Rules_2026.pdf", 1),
    },
    {
        "rule_key": "scholarship_category",
        "kind": "choice",
        "label": "Applicable scholarship category",
        "config": {
            "options": [
                {
                    "value": "merit",
                    "requires": [
                        {"field": "gpa", "op": ">=", "value": 8.0},
                        {"field": "year", "op": ">=", "value": 2},
                        {"field": "attendance_pct", "op": ">=", "value": 75},
                        {
                            "field": "existing_scholarships",
                            "op": "not_in",
                            "value": ["full_tuition", "full"],
                        },
                    ],
                },
                {
                    "value": "sports_topup",
                    "requires": [
                        {"field": "existing_scholarships", "op": "in", "value": ["sports", "sports_topup"]}
                    ],
                },
                {
                    "value": "need_based",
                    "requires": [{"field": "family_income", "op": "<=", "value": 800000}],
                },
                {
                    "value": "emergency",
                    "requires": [{"field": "emergency", "op": "==", "value": True}],
                },
            ]
        },
        "source": ("Scholarship_Rules_2026.pdf", 1),
    },
    {
        "rule_key": "merit_support_score",
        "kind": "score",
        "label": "Strength of policy support",
        "config": {
            "factors": [
                {"field": "gpa", "weight": 0.5, "scale": [6.0, 8.5]},
                {"field": "attendance_pct", "weight": 0.2, "scale": [50, 100], "default": 75},
                {"field": "extracurricular", "weight": 0.2, "scale": [0, 10], "default": 5},
                {"field": "financial_need", "weight": 0.1, "scale": [0, 10], "default": 5},
            ]
        },
        "source": ("Scholarship_Rules_2026.pdf", 1),
    },
]


CRESCENT_RULES = [
    {
        "rule_key": "mcm_gpa_min",
        "kind": "boolean",
        "label": "CGPA of 8.5 or above",
        "config": {"field": "gpa", "op": ">=", "value": 8.5},
        "source": ("CIT_Scholarship_Policy.pdf", 1),
    },
    {
        "rule_key": "mcm_final_year_only",
        "kind": "boolean",
        "label": "Final year student only",
        "config": {"field": "year", "op": "==", "value": 4},
        "source": ("CIT_Scholarship_Policy.pdf", 1),
    },
    {
        "rule_key": "mcm_income_max",
        "kind": "boolean",
        "label": "Family income of ₹6,00,000 or below",
        "config": {"field": "family_income", "op": "<=", "value": 600000},
        "source": ("CIT_Scholarship_Policy.pdf", 1),
    },
    {
        "rule_key": "mcm_no_other_scholarship",
        "kind": "boolean",
        "label": "No other institute scholarship",
        "config": {
            "field": "existing_scholarships",
            "op": "not_in",
            "value": ["mcm", "sports_quota", "girl_student_merit"],
        },
        "source": ("CIT_Scholarship_Policy.pdf", 1),
    },
    {
        "rule_key": "scholarship_category",
        "kind": "choice",
        "label": "Applicable scholarship category",
        "config": {
            "options": [
                {
                    "value": "mcm",
                    "requires": [
                        {"field": "gpa", "op": ">=", "value": 8.5},
                        {"field": "year", "op": "==", "value": 4},
                        {"field": "family_income", "op": "<=", "value": 600000},
                    ],
                },
                {
                    "value": "sports_quota",
                    "requires": [
                        {
                            "field": "existing_scholarships",
                            "op": "in",
                            "value": ["sports_state", "sports_national"],
                        }
                    ],
                },
                {
                    "value": "girl_student_merit",
                    "requires": [
                        {"field": "gender", "op": "==", "value": "female"},
                        {"field": "gpa", "op": ">=", "value": 8.0},
                    ],
                },
            ]
        },
        "source": ("CIT_Scholarship_Policy.pdf", 1),
    },
    {
        "rule_key": "mcm_support_score",
        "kind": "score",
        "label": "Strength of policy support",
        "config": {
            "factors": [
                {"field": "gpa", "weight": 0.7, "scale": [6.0, 8.5]},
                {"field": "family_income", "weight": 0.2, "scale": [0, 600000], "invert": True},
                {"field": "attendance_pct", "weight": 0.1, "scale": [50, 100], "default": 85},
            ]
        },
        "source": ("CIT_Scholarship_Policy.pdf", 1),
    },
]
