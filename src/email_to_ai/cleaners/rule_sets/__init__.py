from email_to_ai.cleaners.rules import CleanerRuleSet, merge_rule_sets
from email_to_ai.cleaners.rule_sets.default import DEFAULT_RULE_SET
from email_to_ai.cleaners.rule_sets.university import UNIVERSITY_RULE_SET
from email_to_ai.cleaners.rule_sets.corporate_newsletter import CORPORATE_NEWSLETTER_RULE_SET
from email_to_ai.cleaners.rule_sets.meeting_invite import MEETING_INVITE_RULE_SET

__all__ = [
    "DEFAULT_RULE_SET",
    "UNIVERSITY_RULE_SET",
    "CORPORATE_NEWSLETTER_RULE_SET",
    "MEETING_INVITE_RULE_SET",
    "get_default_rule_set",
]

def get_default_rule_set() -> CleanerRuleSet:
    """
    Combines default + university + corporate_newsletter + meeting_invite.
    """
    return merge_rule_sets(
        DEFAULT_RULE_SET,
        UNIVERSITY_RULE_SET,
        CORPORATE_NEWSLETTER_RULE_SET,
        MEETING_INVITE_RULE_SET,
    )
