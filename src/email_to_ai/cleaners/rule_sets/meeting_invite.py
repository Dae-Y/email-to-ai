from email_to_ai.cleaners.rules import CleanerRuleSet

MEETING_INVITE_RULE_SET = CleanerRuleSet(
    signoff_markers=(),
    contact_markers=(),
    job_title_markers=(),
    organisation_markers=(),
    compliance_markers=(),
    protected_content_markers=(
        "microsoft teams meeting",
        "teams meeting",
        "zoom",
        "webex",
        "join:",
        "meeting id",
        "passcode",
    ),
    newsletter_footer_markers=(),
    inline_asset_markers=(),
)
