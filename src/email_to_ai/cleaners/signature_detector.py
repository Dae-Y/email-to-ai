import re
from dataclasses import dataclass, field
from email_to_ai.sender_profiles import parse_sender_identity
from email_to_ai.cleaners.rules import CleanerRuleSet, SignatureScoringConfig
from email_to_ai.cleaners.rule_sets import get_default_rule_set

@dataclass
class SignatureCandidateScore:
    score: int
    reasons: list[str] = field(default_factory=list)
    has_explicit_identity: bool = False

def normalize_line_for_matching(line: str) -> str:
    """
    Strip whitespace and punctuation like commas, periods, colons, semi-colons, dashes, etc. Lowercase the line.
    """
    return line.strip().strip(".,:;!?_-").lower().strip()

def is_strong_signoff(line: str, rule_set: CleanerRuleSet = None) -> bool:
    if rule_set is None:
        rule_set = get_default_rule_set()

    normalized = normalize_line_for_matching(line)
    # Fallback legacy behavior: if both strong and weak lists are empty, treat everything in signoff_markers as strong
    if not rule_set.strong_signoff_markers and not rule_set.weak_signoff_markers:
        return normalized in rule_set.signoff_markers

    return normalized in rule_set.strong_signoff_markers

def is_weak_signoff(line: str, rule_set: CleanerRuleSet = None) -> bool:
    if rule_set is None:
        rule_set = get_default_rule_set()

    normalized = normalize_line_for_matching(line)
    return normalized in rule_set.weak_signoff_markers

def is_line_level_signoff(line: str, rule_set: CleanerRuleSet = None) -> bool:
    """
    Match only short line-level sign-offs.

    CRITICAL PRODUCT PHILOSOPHY:
    - Signature/footer detection must primarily start from line-level sign-off markers.
    - Organisation or compliance markers alone must never trigger footer removal.
    - Low-confidence or unknown content blocks remain inside the clean body.
    """
    if rule_set is None:
        rule_set = get_default_rule_set()

    normalized = normalize_line_for_matching(line)
    return (
        normalized in rule_set.signoff_markers
        or normalized in rule_set.strong_signoff_markers
        or normalized in rule_set.weak_signoff_markers
    )

def is_protected_content_line(line: str, rule_set: CleanerRuleSet = None) -> bool:
    """
    Check if the line contains protected/actionable content markers.

    CRITICAL PRODUCT PHILOSOPHY:
    - Protected/actionable content stays in clean body (never deleted, never sent to sender profiles).
    """
    if rule_set is None:
        rule_set = get_default_rule_set()

    normalized = line.strip().lower()
    for marker in rule_set.protected_content_markers:
        if marker in normalized:
            return True
    return False

def find_protected_content_start(lines: list[str], start_index: int, end_index: int, rule_set: CleanerRuleSet = None) -> int | None:
    """
    Find the index where protected content starts inside the candidate tail range.
    """
    for idx in range(start_index, end_index):
        if is_protected_content_line(lines[idx], rule_set):
            return idx
    return None

def line_has_cid_reference(line: str, rule_set: CleanerRuleSet = None) -> bool:
    """
    Check if the line contains cid or inline image references.
    """
    if rule_set is None:
        rule_set = get_default_rule_set()

    stripped = line.strip()
    for pattern in rule_set.inline_asset_markers:
        if pattern in stripped.lower():
            return True
    # Standard cid patterns regex check to guarantee backward compatibility
    cid_patterns = [
        r"^\s*\[?cid:[^\]\s)]+\]?\s*$",
        r"<img[^>]+src=[\"']cid:[^\"']+[\"'][^>]*>",
    ]
    for pattern in cid_patterns:
        if re.search(pattern, stripped, flags=re.IGNORECASE):
            return True
    return False

def score_signature_candidate(
    sig_lines: list[str],
    sender: str | None = None,
    rule_set: CleanerRuleSet = None,
    config: SignatureScoringConfig = None,
) -> SignatureCandidateScore:
    """
    Score a candidate signature tail block based on deterministic positive evidence.

    CRITICAL PRODUCT PHILOSOPHY:
    - Organisation, job title, and compliance markers are EVIDENCE only. They must never independently trigger signature removal.
    - Signature detection requires a valid sign-off marker first, followed by enough positive evidence score.
    - If the total score is less than config.removal_threshold, the block is kept in the clean body (conservative fallback).
    - raw_emails remains the source of truth (always unmodified).
    """
    if rule_set is None:
        rule_set = get_default_rule_set()
    if config is None:
        config = SignatureScoringConfig()

    score = 0
    reasons = []
    has_explicit_identity = False

    if not sig_lines:
        return SignatureCandidateScore(score=score, reasons=reasons, has_explicit_identity=has_explicit_identity)

    # 1. Line-level sign-off marker exists
    is_strong = is_strong_signoff(sig_lines[0], rule_set)
    is_weak = is_weak_signoff(sig_lines[0], rule_set)

    if is_strong:
        score += config.strong_signoff_score
        reasons.append("Strong line-level sign-off marker exists")
    elif is_weak:
        score += config.weak_signoff_score
        reasons.append("Weak line-level sign-off marker exists")
    elif is_line_level_signoff(sig_lines[0], rule_set):
        score += config.signoff_score
        reasons.append("Line-level sign-off marker exists")

    # Combine tail lines (excluding the sign-off line itself) for matching evidence
    sig_tail_lines = sig_lines[1:]
    sig_tail_text = "\n".join(sig_tail_lines)
    sig_tail_text_lower = sig_tail_text.lower()

    # 2. Sender display name or sender name token (+2)
    if sender:
        identity = parse_sender_identity(sender)
        display_name = identity.get("display_name", "").strip()
        if display_name:
            if len(display_name) >= 3 and display_name.lower() in sig_tail_text_lower:
                score += config.sender_name_score
                reasons.append(f"Sender display name '{display_name}' appears after sign-off")
                has_explicit_identity = True
            else:
                # Tokenize and match individual name tokens (length >= 3)
                name_tokens = [t.strip().lower() for t in re.split(r'\W+', display_name) if t.strip()]
                matched_tokens = []
                for t in name_tokens:
                    if len(t) >= 3:
                        if re.search(rf"\b{re.escape(t)}\b", sig_tail_text_lower):
                            matched_tokens.append(t)
                if matched_tokens:
                    score += config.sender_name_score
                    reasons.append(f"Sender name token(s) {matched_tokens} appear after sign-off")
                    has_explicit_identity = True

    # 3. Email address appears (+2)
    if re.search(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', sig_tail_text):
        score += config.email_score
        reasons.append("Email address appears")
        has_explicit_identity = True

    # 4. Phone/tel appears (+2)
    has_phone = False
    if re.search(r'\+?\b\d[\d\s\-()]{6,}\d\b', sig_tail_text_lower):
        for match in re.finditer(r'\+?\b\d[\d\s\-()]{6,}\d\b', sig_tail_text_lower):
            digit_count = sum(c.isdigit() for c in match.group(0))
            if digit_count >= 8:
                has_phone = True
                break
    if not has_phone:
        phone_words = [w for w in rule_set.contact_markers if w in {"tel", "phone", "mob", "ph", "telephone", "mobile"}]
        if phone_words:
            phone_pattern = rf"\b({'|'.join(phone_words)})\b"
            if re.search(phone_pattern, sig_tail_text_lower):
                if re.search(rf"\b({'|'.join(phone_words)})[:\s\-+]*\d+", sig_tail_text_lower):
                    has_phone = True
    if has_phone:
        score += config.phone_score
        reasons.append("Phone/tel appears")
        has_explicit_identity = True

    # 5. Web/url appears (+2)
    has_web = False
    if re.search(r'https?://', sig_tail_text_lower) or re.search(r'\bwww\.', sig_tail_text_lower):
        has_web = True
    if not has_web:
        web_words = [w for w in rule_set.contact_markers if w in {"web", "mailto:"}]
        if web_words:
            if any(w in sig_tail_text_lower for w in web_words) or any(rf"\b{w}\b" in sig_tail_text_lower for w in web_words):
                has_web = True
    if has_web:
        score += config.web_score
        reasons.append("Web/url appears")

    # 6. Job title appears (+2)
    found_jobs = []
    for job in rule_set.job_title_markers:
        if re.search(rf"\b{re.escape(job)}\b", sig_tail_text_lower):
            found_jobs.append(job)
    if found_jobs:
        score += config.job_title_score
        reasons.append(f"Job title marker appears: {found_jobs}")

    # 7. Organisation marker appears after sign-off (+2)
    found_orgs = []
    for org in rule_set.organisation_markers:
        if re.search(rf"\b{re.escape(org)}\b", sig_tail_text_lower):
            found_orgs.append(org)
    if found_orgs:
        score += config.organisation_score
        reasons.append(f"Organisation marker appears: {found_orgs}")

    # 8. Compliance/disclaimer marker appears after sign-off (+2)
    found_comps = []
    all_comp_markers = list(rule_set.compliance_markers) + list(rule_set.newsletter_footer_markers)
    for comp in all_comp_markers:
        if " " in comp:
            if comp in sig_tail_text_lower:
                found_comps.append(comp)
        else:
            if re.search(rf"\b{re.escape(comp)}\b", sig_tail_text_lower):
                found_comps.append(comp)
    if found_comps:
        score += config.compliance_score
        reasons.append(f"Compliance/disclaimer marker appears: {found_comps}")

    # 9. Inline logo/image placeholder appears after sign-off (+1)
    has_cid = False
    for line in sig_tail_lines:
        if line_has_cid_reference(line, rule_set):
            has_cid = True
            break
    if not has_cid:
        if "![" in sig_tail_text or "<img" in sig_tail_text:
            has_cid = True
    if has_cid:
        score += config.inline_asset_score
        reasons.append("Inline logo/image placeholder appears")

    return SignatureCandidateScore(score=score, reasons=reasons, has_explicit_identity=has_explicit_identity)

def detect_and_remove_signature(
    lines: list[str],
    sender: str | None = None,
    rule_set: CleanerRuleSet = None,
    config: SignatureScoringConfig = None,
) -> tuple[list[str], list[str], list[str]]:
    """
    Scans the email body from bottom to top (preferring the last plausible sign-off marker)
    within the current email message (before any forwarded/reply headers).

    CRITICAL PRODUCT PHILOSOPHY:
    - Signature detection is highly conservative.
    - Low-confidence candidates (score < config.removal_threshold) remain completely inside the clean body.
    - Actionable, protected blocks (e.g., meeting links, Teams/Zoom invites) are never deleted and always reattached to the body.
    - raw_emails is preserved unchanged.

    Returns a tuple of:
    - kept_lines (list[str])
    - removed_lines (list[str])
    - notes (list[str])
    """
    if rule_set is None:
        rule_set = get_default_rule_set()
    if config is None:
        config = SignatureScoringConfig()

    if not lines:
        return lines, [], []

    # Find the first forwarded header in the email body to delimit the "current email".
    forwarded_header_patterns = [
        r"^-{2,}\s*original message\s*-{2,}$",
        r"^from:\s+",
        r"^sent:\s+",
        r"^to:\s+",
        r"^cc:\s+",
        r"^subject:\s+",
        r"^date:\s+",
        r"^on .+ wrote:$",
        r"^>+",
    ]

    first_forwarded_idx = None
    for idx, line in enumerate(lines):
        normalized = line.strip().lower()
        matched = False
        for pattern in forwarded_header_patterns:
            if re.search(pattern, normalized, flags=re.IGNORECASE):
                matched = True
                break
        if matched:
            first_forwarded_idx = idx
            break

    search_end = first_forwarded_idx if first_forwarded_idx is not None else len(lines)
    skipped_any = False

    # Scan bottom to top
    for index in range(search_end - 1, 1, -1):
        line = lines[index]
        if is_line_level_signoff(line, rule_set):
            p_start = find_protected_content_start(lines, index, search_end, rule_set)

            sig_end_idx = p_start if p_start is not None else search_end
            sig_lines = lines[index : sig_end_idx]

            candidate_score = score_signature_candidate(sig_lines, sender, rule_set, config)

            is_weak = is_weak_signoff(line, rule_set)
            required_threshold = config.removal_threshold
            if is_weak:
                if not candidate_score.has_explicit_identity:
                    required_threshold = config.removal_threshold + config.weak_signoff_threshold_bump

            if candidate_score.score >= required_threshold:
                # Remove it!
                notes = []
                if p_start is not None:
                    removed_lines = lines[index : p_start]
                    # Original body before sign-off + blank line + protected content onward
                    kept_lines = lines[:index] + [""] + lines[p_start:]
                    notes.append("Removed probable signature/footer block after sign-off marker.")
                    notes.append("Preserved protected content after signature candidate.")
                else:
                    removed_lines = lines[index : search_end]
                    kept_lines = lines[:index]
                    if first_forwarded_idx is not None:
                        kept_lines = kept_lines + [""] + lines[first_forwarded_idx:]
                    notes.append("Removed probable signature/footer block after sign-off marker.")
                return kept_lines, removed_lines, notes
            else:
                skipped_any = True

    if skipped_any:
        return lines, [], ["Skipped footer removal because confidence score was below threshold."]

    return lines, [], []
