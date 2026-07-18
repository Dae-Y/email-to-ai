from dataclasses import dataclass, field

@dataclass(frozen=True)
class CleanerRuleSet:
    signoff_markers: tuple[str, ...] = field(default_factory=tuple)
    strong_signoff_markers: tuple[str, ...] = field(default_factory=tuple)
    weak_signoff_markers: tuple[str, ...] = field(default_factory=tuple)
    contact_markers: tuple[str, ...] = field(default_factory=tuple)
    job_title_markers: tuple[str, ...] = field(default_factory=tuple)
    organisation_markers: tuple[str, ...] = field(default_factory=tuple)
    compliance_markers: tuple[str, ...] = field(default_factory=tuple)
    protected_content_markers: tuple[str, ...] = field(default_factory=tuple)
    newsletter_footer_markers: tuple[str, ...] = field(default_factory=tuple)
    inline_asset_markers: tuple[str, ...] = field(default_factory=tuple)

@dataclass(frozen=True)
class SignatureScoringConfig:
    removal_threshold: int = 6
    signoff_score: int = 2
    strong_signoff_score: int = 3
    weak_signoff_score: int = 1
    weak_signoff_threshold_bump: int = 2
    sender_name_score: int = 2
    email_score: int = 2
    phone_score: int = 2
    web_score: int = 2
    job_title_score: int = 2
    organisation_score: int = 2
    compliance_score: int = 2
    inline_asset_score: int = 1

def merge_rule_sets(*rule_sets: CleanerRuleSet) -> CleanerRuleSet:
    """
    Merges multiple CleanerRuleSet instances.
    Deduplicates elements while preserving insertion order.
    """
    def merge_tuples(attr_name: str) -> tuple[str, ...]:
        seen = set()
        result = []
        for rs in rule_sets:
            for item in getattr(rs, attr_name, ()):
                if item not in seen:
                    seen.add(item)
                    result.append(item)
        return tuple(result)

    return CleanerRuleSet(
        signoff_markers=merge_tuples("signoff_markers"),
        strong_signoff_markers=merge_tuples("strong_signoff_markers"),
        weak_signoff_markers=merge_tuples("weak_signoff_markers"),
        contact_markers=merge_tuples("contact_markers"),
        job_title_markers=merge_tuples("job_title_markers"),
        organisation_markers=merge_tuples("organisation_markers"),
        compliance_markers=merge_tuples("compliance_markers"),
        protected_content_markers=merge_tuples("protected_content_markers"),
        newsletter_footer_markers=merge_tuples("newsletter_footer_markers"),
        inline_asset_markers=merge_tuples("inline_asset_markers"),
    )
