from email_to_ai.cleaners.rules import CleanerRuleSet, merge_rule_sets, SignatureScoringConfig
from email_to_ai.cleaners import clean_email_body
from email_to_ai.cleaners.rule_sets import get_default_rule_set

def test_merge_rule_sets_deduplicates():
    rs1 = CleanerRuleSet(
        signoff_markers=("regards", "thanks"),
        job_title_markers=("manager",)
    )
    rs2 = CleanerRuleSet(
        signoff_markers=("thanks", "cheers"),
        job_title_markers=("officer",)
    )
    merged = merge_rule_sets(rs1, rs2)

    # Asserts
    assert merged.signoff_markers == ("regards", "thanks", "cheers")
    assert merged.job_title_markers == ("manager", "officer")

def test_custom_rule_set_injection():
    # Define a highly customized rule set
    custom_rules = CleanerRuleSet(
        signoff_markers=("aloha", "over and out"),
        job_title_markers=("astronaut",),
        organisation_markers=("nasa",),
        contact_markers=("email",)
    )
    custom_config = SignatureScoringConfig(
        removal_threshold=4
    )

    body = (
        "Ground control to Major Tom.\n"
        "\n"
        "Over and out,\n"
        "Tom\n"
        "Taylor Morgan\n"
        "Astronaut\n"
        "NASA\n"
    )

    # Score should be:
    # - sign-off "Over and out": +2
    # - Sender display name: +2
    # - Job title "Astronaut": +2
    # - Organisation "NASA": +2
    # Total = 8 >= threshold 4, so it should clean!
    cleaned = clean_email_body(
        body,
        sender="Taylor Morgan <taylor.morgan@example.com>",
        rule_set=custom_rules,
        config=custom_config
    )

    assert "Ground control to Major Tom." in cleaned.clean_text
    assert "Taylor Morgan" not in cleaned.clean_text
    assert "Astronaut" not in cleaned.clean_text
    assert "NASA" not in cleaned.clean_text
    assert "Over and out," in cleaned.removed_signature

def test_standard_default_rule_set_fallback():
    # If no rule_set is provided, get_default_rule_set() is used and matches university markers correctly.
    body = (
        "Hi Dae,\n"
        "\n"
        "That sounds good.\n"
        "\n"
        "Kind regards,\n"
        "Tracy\n"
        "\n"
        "Taylor Parker\n"
        "Peer Learning Coordinator\n"
        "Example University\n"
        "Email | taylor.parker@example.com\n"
        "CRICOS Provider Code 00301J\n"
    )
    cleaned = clean_email_body(body, sender="Taylor Parker <taylor.parker@example.com>")

    assert "That sounds good." in cleaned.clean_text
    assert "Taylor Parker" not in cleaned.clean_text
    assert "Peer Learning Coordinator" not in cleaned.clean_text
    assert "Taylor Parker" in cleaned.removed_signature
