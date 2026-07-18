from email_to_ai.cleaners.rules import CleanerRuleSet

CORPORATE_NEWSLETTER_RULE_SET = CleanerRuleSet(
    signoff_markers=(),
    contact_markers=(),
    job_title_markers=(),
    organisation_markers=(),
    compliance_markers=(
        "unsubscribe",
        "privacy policy",
    ),
    protected_content_markers=(),
    newsletter_footer_markers=(
        "this email is published by",
        "view in browser",
        "help & support",
    ),
    inline_asset_markers=(),
)
