from email_to_ai.cleaners.rules import CleanerRuleSet

UNIVERSITY_RULE_SET = CleanerRuleSet(
    signoff_markers=(),
    contact_markers=(),
    job_title_markers=(
        "professor",
        "lecturer",
        "provost",
    ),
    organisation_markers=(
        "university",
        "faculty",
        "department",
        "office",
        "library",
    ),
    compliance_markers=(
        "cricos",
        "abn",
        "acn",
        "teqsa",
    ),
    protected_content_markers=(
        "who should submit",
        "how to submit",
        "how to apply",
        "how to register",
        "submit your",
        "expression of interest",
        "selection criteria",
    ),
    newsletter_footer_markers=(),
    inline_asset_markers=(),
)
