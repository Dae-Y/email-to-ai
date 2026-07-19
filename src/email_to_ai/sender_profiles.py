import email.utils
import re


def parse_sender_identity(sender_str: str) -> dict:
    if not sender_str:
        return {
            "display_name": "",
            "email": "",
            "domain": "",
            "identity_key": "name:unknown_sender",
            "confidence": "low"
        }
    
    name, email_addr = email.utils.parseaddr(sender_str)
    
    name = name.strip().strip('"\'')
    email_addr = email_addr.strip().lower()
    
    if email_addr and "@" not in email_addr:
        name = sender_str.strip()
        email_addr = ""
        
    # Fallback if parseaddr failed but an email pattern exists in sender_str
    if not email_addr and "@" in sender_str:
        match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', sender_str)
        if match:
            email_addr = match.group(0).lower()
            if not name:
                name = sender_str.replace(match.group(0), "").strip().strip('"\'<> ')

    if not email_addr:
        display_name = name or sender_str.strip()
        
        # Try to infer domain (medium confidence)
        domain_match = re.search(r'\b([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})\b', display_name)
        if domain_match:
            domain = domain_match.group(1).lower()
            clean_display_name = display_name.replace(domain_match.group(0), "").strip().strip('"\'<> ()[]{}')
            normalized_name = re.sub(r"[^\w\s\-]+", "", clean_display_name.lower())
            normalized_name = re.sub(r"\s+", "_", normalized_name).strip("_-")
            if not normalized_name:
                normalized_name = "unknown"
            return {
                "display_name": clean_display_name or display_name,
                "email": "",
                "domain": domain,
                "identity_key": f"name_domain:{normalized_name}@{domain}",
                "confidence": "medium"
            }
        
        # Low confidence fallback
        normalized_name = re.sub(r"[^\w\s\-]+", "", display_name.lower())
        normalized_name = re.sub(r"\s+", "_", normalized_name).strip("_-")
        if not normalized_name:
            normalized_name = "unknown_sender"
        return {
            "display_name": display_name,
            "email": "",
            "domain": "",
            "identity_key": f"name:{normalized_name}",
            "confidence": "low"
        }
    
    domain = email_addr.split("@")[-1] if "@" in email_addr else ""
    display_name = name or email_addr.split("@")[0]
    
    return {
        "display_name": display_name,
        "email": email_addr,
        "domain": domain,
        "identity_key": f"email:{email_addr}",
        "confidence": "high"
    }


def normalize_signature_for_fingerprint(text: str) -> str:
    if not text:
        return ""
    
    text = text.lower()
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    
    # Remove cid image patterns
    text = re.sub(r'!\[.*?\]\(cid:.*?\)', ' ', text)
    text = re.sub(r'\[?cid:[^\]\s)]+\]?', ' ', text)
    text = re.sub(r'<img[^>]+src=[\"\' ]*cid:[^\"\' >]+[\"\' ]*[^>]*>', ' ', text)
    
    # Convert markdown links
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'\1 \2', text)
    
    # Normalize mailto
    text = re.sub(r'mailto:', '', text)
    
    # Replace email addresses and URLs
    text = re.sub(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', 'EMAIL', text)
    text = re.sub(r'https?://[^\s()<>]+', 'URL', text)
    text = re.sub(r'www\.[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', 'URL', text)
    
    # Replace long numbers
    text = re.sub(r'\b\d{5,}\w*\b', 'NUMBER', text)
    
    # Remove Markdown formatting
    text = text.replace("*", " ").replace("_", " ").replace("`", " ")
    text = re.sub(r'^>\s*', ' ', text, flags=re.MULTILINE)
    
    # Remove low-value punctuation
    text = re.sub(r'[|,:;\-\(\)\[\]\{\}!?\.*_/\\#%+=\'"]+', ' ', text)
    
    # Collapse whitespace
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def signature_tokens(text: str) -> set[str]:
    norm = normalize_signature_for_fingerprint(text)
    return {t for t in norm.split(" ") if t}


def signature_similarity(a: str, b: str) -> float:
    tokens_a = signature_tokens(a)
    tokens_b = signature_tokens(b)
    if not tokens_a and not tokens_b:
        return 1.0
    if not tokens_a or not tokens_b:
        return 0.0
    return len(tokens_a & tokens_b) / len(tokens_a | tokens_b)


def has_identity_marker(text: str) -> bool:
    if not text:
        return False
    
    lower_text = text.lower()
    
    if "@" in lower_text or "email" in lower_text:
        return True
        
    if "http" in lower_text or "www." in lower_text or ".com" in lower_text or ".org" in lower_text or ".edu" in lower_text:
        return True
        
    # Phone numbers
    if re.search(r'\+?\b\d[\d\s\-()]{6,}\d\b', lower_text):
        for match in re.finditer(r'\+?\b\d[\d\s\-()]{6,}\d\b', lower_text):
            digit_count = sum(c.isdigit() for c in match.group(0))
            if digit_count >= 8:
                return True
                
    job_titles = {"manager", "director", "facilitator", "coordinator", "engineer", "analyst", "consultant", "professor", "lecturer"}
    org_words = {"university", "company", "department", "library", "team", "office", "council", "strata", "pty", "ltd"}
    compliance_words = {"cricos", "abn", "acn", "confidentiality", "disclaimer"}
    
    words = set(re.findall(r'\b\w+\b', lower_text))
    if words & job_titles or words & org_words or words & compliance_words:
        return True
        
    return False


def should_include_in_sender_profiles(text: str) -> bool:
    if not text or not text.strip():
        return False
        
    if has_identity_marker(text):
        return True
        
    tokens = signature_tokens(text)
    raw_len = len(text)
    
    if len(tokens) < 8 or raw_len < 60:
        return False
        
    return True


def score_signature_block(sig: str) -> float:
    score = 0.0
    score += len(sig) * 0.001
    
    if has_identity_marker(sig):
        score += 10.0
    if "@" in sig:
        score += 5.0
    if "http" in sig or "www." in sig:
        score += 5.0
        
    # Formatting/noise penalties
    if "cid:" in sig:
        score -= 20.0
    if "![" in sig:
        score -= 15.0
    if "<img" in sig:
        score -= 15.0
    if "mailto:" in sig:
        score -= 10.0
    if "%7d" in sig or "name.here" in sig.lower():
        score -= 15.0
        
    markdown_chars = sig.count("_") + sig.count("*") + sig.count("[") + sig.count("](")
    score -= markdown_chars * 1.5
    
    html_brackets = sig.count("<") + sig.count(">")
    score -= html_brackets * 1.0
    
    return score


def clean_signature_for_display(text: str) -> str:
    if not text:
        return ""
        
    # 1. Remove NUL/control characters
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)

    # 2. Remove cid image patterns and any HTML images
    text = re.sub(r'!\[.*?\]\(cid:.*?\)', '', text)
    text = re.sub(r'\[?cid:[^\]\s)]+\]?', '', text)
    text = re.sub(r'<img[^>]+src=[\"\' ]*cid:[^\"\' >]+[\"\' ]*[^>]*>', '', text)
    text = re.sub(r'<img[^>]*>', '', text)

    # 3. Convert email<mailto:url> artifacts first
    # e.g., alex.smith@example.com<mailto:Name.Here%7d@example.com> -> alex.smith@example.com
    text = re.sub(r'([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)<mailto:[^>]+>', r'\1', text)
    text = re.sub(r'<mailto:[^>]+>', '', text)

    # 4. Remove standard Markdown image references
    text = re.sub(r'!\[.*?\]\(.*?\)', '', text)

    # 5. Convert Markdown links [text](url) into readable text
    def replace_link(match):
        link_text = match.group(1)
        url_target = match.group(2)
        if url_target.lower().startswith("mailto:"):
            clean_url = url_target[7:]
            if link_text.strip(" _*").lower() in clean_url.lower():
                return clean_url
            return link_text
        
        clean_text_stripped = link_text.strip(" _*").lower()
        if clean_text_stripped in url_target.lower():
            return link_text
            
        return f"{link_text} ({url_target})"

    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', replace_link, text)

    # 6. Remove Markdown bold/italics/backtick wrappers
    text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)
    text = re.sub(r'\*([^*]+)\*', r'\1', text)
    text = re.sub(r'__([^_]+)__', r'\1', text)
    text = re.sub(r'_([^_]+)_', r'\1', text)
    text = re.sub(r'`([^`]+)`', r'\1', text)

    # 7. Remove blockquote markers at start of line
    text = re.sub(r'^>\s*', '', text, flags=re.MULTILINE)

    # 8. Clean up trailing/weird Outlook/HTML artifacts
    text = re.sub(r'Name\.Here%7d', '', text, flags=re.IGNORECASE)
    text = re.sub(r'Name\.Here', '', text, flags=re.IGNORECASE)
    text = text.replace("%7d", "")

    # 9. Normalize whitespace and collapse excessive blank lines
    lines = [line.strip() for line in text.split("\n")]
    
    cleaned_lines = []
    prev_was_empty = False
    for line in lines:
        if not line:
            if not prev_was_empty:
                cleaned_lines.append("")
                prev_was_empty = True
        else:
            cleaned_lines.append(line)
            prev_was_empty = False
            
    text = "\n".join(cleaned_lines).strip()
    return text


def choose_canonical_block(variants: list[str]) -> str:
    if not variants:
        return ""
    return max(variants, key=score_signature_block)


def build_sender_profiles(emails: list) -> list[dict]:
    raw_signatures = []
    for email in emails:
        sig = getattr(email, "removed_signature", "")
        if sig and sig.strip():
            if should_include_in_sender_profiles(sig):
                sender = email.sender or "Unknown Sender"
                sender_info = parse_sender_identity(sender)
                raw_signatures.append({
                    "email": email,
                    "sender_info": sender_info,
                    "sig": sig,
                    "subject": email.subject or "(No subject)",
                    "source_format": email.file_type or "unknown"
                })

    if not raw_signatures:
        return []

    # Group by identity_key
    by_identity = {}
    for item in raw_signatures:
        key = item["sender_info"]["identity_key"]
        if key not in by_identity:
            by_identity[key] = []
        by_identity[key].append(item)

    all_profiles = []
    for key, items in by_identity.items():
        confidence = items[0]["sender_info"]["confidence"]
        threshold = 0.85 if confidence == "low" else 0.70
        sender_profiles = []
        
        for item in items:
            sig = item["sig"]
            matched_profile = None
            for prof in sender_profiles:
                sim = signature_similarity(sig, prof["canonical_removed_block"])
                if sim >= threshold:
                    matched_profile = prof
                    break
            
            if matched_profile:
                matched_profile["occurrences"] += 1
                matched_profile["source_formats"].add(item["source_format"])
                if item["subject"] not in matched_profile["subjects"]:
                    matched_profile["subjects"].append(item["subject"])
                matched_profile["variants"].append(sig)
                matched_profile["canonical_removed_block"] = choose_canonical_block(matched_profile["variants"])
            else:
                new_prof = {
                    "sender_info": item["sender_info"],
                    "canonical_removed_block": sig,
                    "occurrences": 1,
                    "source_formats": {item["source_format"]},
                    "subjects": [item["subject"]],
                    "variants": [sig]
                }
                sender_profiles.append(new_prof)
                
        all_profiles.extend(sender_profiles)

    # Sort all_profiles: displays case-insensitive display_name, then descending occurrences
    all_profiles = sorted(
        all_profiles,
        key=lambda p: (p["sender_info"]["display_name"].lower(), -p["occurrences"])
    )
    
    return all_profiles


def render_sender_profiles_markdown(profiles: list[dict]) -> str:
    chunks = [
        "# Sender Profiles and Removed Signature Blocks",
        "",
        "This file stores probable repeated sender identity/signature/footer information once, instead of repeating it inside every clean AI-ready email body.",
        ""
    ]

    if not profiles:
        chunks.append("No repeated sender identity/signature/footer blocks were detected and removed.")
        return "\n".join(chunks)

    for idx, prof in enumerate(profiles, start=1):
        sender_info = prof["sender_info"]
        if sender_info["email"]:
            title_name = f"{sender_info['display_name']} <{sender_info['email']}>"
        else:
            title_name = sender_info["display_name"]

        chunks.append(f"## Profile {idx}: {title_name}")
        chunks.append("")
        chunks.append(f"Identity key: {sender_info['identity_key']}")
        chunks.append(f"Confidence: {sender_info['confidence']}")
        chunks.append(f"Occurrences: {prof['occurrences']}")
        chunks.append("")
        
        chunks.append("Seen in source formats:")
        for fmt in sorted(list(prof["source_formats"])):
            chunks.append(f"- {fmt}")
        chunks.append("")
        
        chunks.append("Seen in subjects:")
        for subj in prof["subjects"]:
            chunks.append(f"- {subj}")
        chunks.append("")
        
        num_variants = len(set(prof["variants"]))
        chunks.append(f"Variants detected: {num_variants}")
        chunks.append("")
        chunks.append("Canonical removed block:")
        chunks.append("")
        chunks.append(clean_signature_for_display(prof["canonical_removed_block"]))
        chunks.append("")

    return "\n".join(chunks)
