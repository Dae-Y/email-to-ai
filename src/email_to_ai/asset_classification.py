import re
from pathlib import Path
from email_to_ai.utils import get_image_dimensions

def finalize_repeated_brand_classification(emails):
    # Group attachments by content_hash
    hash_groups = {}
    for email in emails:
        for attachment in email.attachments:
            h = attachment.content_hash
            if not h:
                continue
            if h not in hash_groups:
                hash_groups[h] = []
            hash_groups[h].append((email, attachment))

    doc_extensions = {
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
        ".csv", ".txt", ".rtf", ".odt", ".ods", ".odp"
    }

    # Brand/logo keywords
    brand_keywords = {
        "logo", "icon", "badge", "brand", "sign", "award", "social",
        "facebook", "linkedin", "instagram", "youtube", "twitter",
        "x-logo", "mailtrack", "pixel"
    }

    photo_keywords = {
        "photo", "screenshot", "scan", "map", "diagram", "invoice",
        "contract", "plan", "report", "chart", "figure", "site"
    }

    generic_patterns = {
        "image001", "image002", "image003", "image004", "image005", "outlook-"
    }

    for h, group in hash_groups.items():
        if not group:
            continue

        categories = {att.asset_category for _, att in group}
        unique_emails = {email.source_name for email, _ in group}
        
        ref_email, ref_att = group[0]
        
        score = 0
        reasons = []
        
        # 1. Occurrence count
        num_emails = len(unique_emails)
        if num_emails >= 6:
            score += 6
            reasons.append(f"Appears in {num_emails} unique emails (+6)")
        elif num_emails >= 3:
            score += 4
            reasons.append(f"Appears in {num_emails} unique emails (+4)")
        else:
            if num_emails == 1:
                score -= 5
                reasons.append("Appears in only 1 email (-5)")

        # 2. Generic filename pattern
        orig_name_lower = ref_att.original_filename.lower()
        if any(pat in orig_name_lower for pat in generic_patterns):
            score += 3
            reasons.append("Generic filename pattern matched (+3)")
            has_generic_filename = True
        else:
            has_generic_filename = False

        # 3. Dimensions (logo-like)
        width, height = None, None
        if Path(ref_att.stored_path).exists():
            try:
                img_bytes = Path(ref_att.stored_path).read_bytes()
                width, height = get_image_dimensions(img_bytes)
            except Exception:
                pass
                
        has_logo_dimensions = False
        if width is not None and height is not None:
            if width <= 128 and height <= 128:
                score += 3
                reasons.append(f"Logo-like small square dimensions {width}x{height} (+3)")
                has_logo_dimensions = True
            elif width <= 700 and height <= 220:
                score += 3
                reasons.append(f"Logo-like banner dimensions {width}x{height} (+3)")
                has_logo_dimensions = True

        # 4. File size is small/medium
        if ref_att.size_bytes < 80 * 1024:
            score += 3
            reasons.append(f"File size {ref_att.size_bytes} B < 80KB (+3)")

        # 5. Content ID or filename contains generic terms
        cid_lower = ref_att.content_id.lower()
        matched_terms = [t for t in brand_keywords if t in orig_name_lower or t in cid_lower]
        if matched_terms:
            score += 2
            reasons.append(f"Filename/CID contains brand terms: {', '.join(matched_terms)} (+2)")
            has_brand_terms = True
        else:
            has_brand_terms = False

        # 6. Already has at least one boilerplate_inline_asset reference
        has_preexisting_boilerplate = "boilerplate_inline_asset" in categories
        if has_preexisting_boilerplate:
            score += 2
            reasons.append("Pre-existing boilerplate classification in group (+2)")

        # 7. Organisation/Sender repetition
        senders = [email.sender for email, _ in group if email.sender]
        domains = []
        for s in senders:
            if "@" in s:
                parts = s.split("@")
                if len(parts) > 1:
                    domain_part = parts[1].strip(">").strip().lower()
                    domains.append(domain_part)
        
        from collections import Counter
        sender_counts = Counter(senders)
        domain_counts = Counter(domains)
        if any(c >= 2 for c in sender_counts.values()) or any(c >= 2 for c in domain_counts.values()):
            score += 2
            reasons.append("Repeated within same sender/organisation (+2)")

        # 8. Signature context
        in_sig = False
        for email, att in group:
            sig = getattr(email, "removed_signature", "")
            if sig:
                if att.content_id and att.content_id in sig:
                    in_sig = True
                    break
                if att.original_filename and att.original_filename in sig:
                    in_sig = True
                    break
        if in_sig:
            score += 2
            reasons.append("Referenced in removed signature metadata (+2)")

        # Guardrails:
        # -100 if any normal attachment
        trigger_guardrail = False
        if "attachment" in categories:
            score -= 100
            reasons.append("Normal attachment category guardrail triggered (-100)")
            trigger_guardrail = True

        # -100 if document-like extension
        suffix = Path(ref_att.original_filename).suffix.lower()
        if suffix in doc_extensions:
            score -= 100
            reasons.append(f"Document extension '{suffix}' guardrail triggered (-100)")
            trigger_guardrail = True

        # -8 if photo-like
        is_photo_like = False
        photo_reasons = []
        if ref_att.size_bytes > 150 * 1024:
            is_photo_like = True
            photo_reasons.append("size > 150KB")
        if any(orig_name_lower.startswith(prefix) for prefix in ["img_", "dsc_"]):
            is_photo_like = True
            photo_reasons.append("camera-like filename prefix")
        if re.search(r"\b\d{8}_\d{6}\b", orig_name_lower):
            is_photo_like = True
            photo_reasons.append("camera date-time filename pattern")
        if width is not None and height is not None:
            if width >= 500 and height >= 350:
                is_photo_like = True
                photo_reasons.append(f"large dimensions {width}x{height}")

        if is_photo_like:
            score -= 8
            reasons.append(f"Photo-like properties matched ({', '.join(photo_reasons)}) (-8)")
            trigger_guardrail = True

        # -5 if filename suggests photo/screenshot/scan/contract/etc.
        has_photo_filename = any(kw in orig_name_lower for kw in photo_keywords)
        if has_photo_filename:
            score -= 5
            reasons.append("Filename matches photo/diagram/report keywords (-5)")

        has_strong_logo_signal = (
            has_preexisting_boilerplate or 
            has_generic_filename or 
            has_logo_dimensions or 
            has_brand_terms
        )

        should_upgrade = (
            score >= 9 and 
            num_emails >= 3 and 
            not trigger_guardrail and 
            has_strong_logo_signal
        )

        if should_upgrade:
            for _, att in group:
                att.asset_category = "boilerplate_inline_asset"
                att.ai_visible = False
                att.boilerplate_score = max(att.boilerplate_score, score)
                att.boilerplate_reasons = reasons
                att.asset_note = "group-level repeated brand/logo-like asset; moved to boilerplate_assets"
