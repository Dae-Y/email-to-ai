from email_to_ai.cleaners import clean_email_body

def test_organisation_marker_alone_must_not_trigger_removal():
    body = (
        "Dear colleagues,\n"
        "\n"
        "Who should submit\n"
        "\n"
        "Any university staff or research students who are using AI...\n"
        "\n"
        "How to submit\n"
        "\n"
        "Submit your EOI by Monday.\n"
    )
    # Since there is no sign-off marker, it should not trigger signature/footer removal at all!
    cleaned = clean_email_body(body, sender="someone@example.com")

    assert "Who should submit" in cleaned.clean_text
    assert "How to submit" in cleaned.clean_text
    assert cleaned.removed_signature == ""
    assert "Skipped footer removal" not in "\n".join(cleaned.notes)


def test_festival_style_newsletter_preserves_content_before_signoff():
    body = (
        "What we're looking for\n"
        "\n"
        "Who should submit\n"
        "\n"
        "How to submit\n"
        "\n"
        "Thank you for considering a contribution.\n"
        "\n"
        "Kind regards,\n"
        "Professor Morgan Reed\n"
        "Provost\n"
        "Help & support\n"
        "Privacy policy\n"
        "ABN / CRICOS / TEQSA\n"
        "Unsubscribe\n"
    )
    # The sign-off marker "Kind regards," starts the block.
    # The block below is:
    # "Professor Morgan Reed\nProvost\nHelp & support\nPrivacy policy\nABN / CRICOS / TEQSA\nUnsubscribe"
    # This block has:
    # - Line-level sign-off: +2
    # - Job Title "Provost": +2
    # - Compliance markers "ABN", "CRICOS", "TEQSA", "privacy policy", "unsubscribe": +2 (reaches >=6 easily)
    # So it should be removed.
    cleaned = clean_email_body(body, sender="morgan.reed@example.com")

    # Assertions
    assert "Who should submit" in cleaned.clean_text
    assert "How to submit" in cleaned.clean_text
    assert "Thank you for considering a contribution" in cleaned.clean_text
    
    # The corporate footer after Kind regards is removed
    assert "Professor Morgan Reed" not in cleaned.clean_text
    assert "Provost" not in cleaned.clean_text
    assert "ABN / CRICOS / TEQSA" not in cleaned.clean_text
    
    assert "Professor Morgan Reed" in cleaned.removed_signature
    assert "Provost" in cleaned.removed_signature


def test_standard_personal_signature_removal():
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
    assert "Coordinator" in cleaned.removed_signature


def test_protected_meeting_block_after_signoff_is_preserved():
    body = (
        "Please attend the workshop.\n"
        "\n"
        "Kind regards,\n"
        "Sarah\n"
        "\n"
        "Jordan Lee\n"
        "Executive Officer\n"
        "Example University\n"
        "Email | jordan.lee@example.com\n"
        "\n"
        "Microsoft Teams meeting\n"
        "Join: https://teams.microsoft.com/...\n"
        "Meeting ID: 123 456\n"
        "Passcode: abc123\n"
    )
    cleaned = clean_email_body(body, sender="Jordan Lee <jordan.lee@example.com>")

    # Clean body contains text and the meeting details
    assert "Please attend the workshop." in cleaned.clean_text
    assert "Microsoft Teams meeting" in cleaned.clean_text
    assert "Meeting ID: 123 456" in cleaned.clean_text
    assert "Passcode: abc123" in cleaned.clean_text
    
    # Signature is removed
    assert "Jordan Lee" not in cleaned.clean_text
    assert "Executive Officer" not in cleaned.clean_text
    
    # removed_signature contains signature details, but not meeting block
    assert "Jordan Lee" in cleaned.removed_signature
    assert "Executive Officer" in cleaned.removed_signature
    assert "Microsoft Teams meeting" not in cleaned.removed_signature


def test_sentence_containing_thank_you_should_not_trigger_signoff():
    body = (
        "Thank you for considering a contribution. We're looking forward to seeing your ideas.\n"
    )
    cleaned = clean_email_body(body, sender="someone@example.com")

    assert cleaned.clean_text == "Thank you for considering a contribution. We're looking forward to seeing your ideas."
    assert cleaned.removed_signature == ""


def test_strong_signoff_with_basic_details_is_removed():
    body = (
        "Hi Jane,\n"
        "\n"
        "Let's catch up next week.\n"
        "\n"
        "With best wishes,\n"
        "\n"
        "Jordan Lee\n"
        "Jordan Lee\n"
        "Executive Officer\n"
        "jordan.lee@example.com\n"
    )
    # Strong signoff ("With best wishes", score 3) + Name (score 2) + Job Title (score 2) + Email (score 2) = 9
    cleaned = clean_email_body(body, sender="Jordan Lee <jordan.lee@example.com>")

    assert "Let's catch up next week." in cleaned.clean_text
    assert "Jordan Lee" not in cleaned.clean_text
    assert "Executive Officer" not in cleaned.clean_text
    assert "With best wishes" in cleaned.removed_signature


def test_weak_signoff_with_rich_identity_evidence_is_removed():
    body = (
        "Hi Dae,\n"
        "\n"
        "The document is attached.\n"
        "\n"
        "Thanks,\n"
        "\n"
        "Riley Morgan\n"
        "General Manager Sales\n"
        "T: +61 419 907 077\n"
        "E: riley.morgan@example.com\n"
    )
    # Weak signoff ("Thanks", score 1) + Name (score 2) + Job Title (score 2) + Phone (score 2) + Email (score 2) = 9
    cleaned = clean_email_body(body, sender="Riley Morgan <riley.morgan@example.com>")

    assert "The document is attached." in cleaned.clean_text
    assert "Riley Morgan" not in cleaned.clean_text
    assert "General Manager Sales" not in cleaned.clean_text
    assert "Thanks," in cleaned.removed_signature


def test_weak_signoff_without_explicit_identity_is_not_removed():
    body = (
        "Hi Paul,\n"
        "\n"
        "Thanks for sending this through.\n"
        "\n"
        "Can you also confirm the current tariff and contract expiry?\n"
    )
    # The words "Thanks for sending this through." do not form a line-level sign-off.
    cleaned = clean_email_body(body, sender="paul@example.com")

    assert "Thanks for sending this through." in cleaned.clean_text
    assert "confirm the current tariff" in cleaned.clean_text
    assert cleaned.removed_signature == ""


def test_sentence_with_thank_you_for_your_help_remains():
    body = (
        "Hi all,\n"
        "\n"
        "Thank you for your help with this issue.\n"
        "\n"
        "The next step is to review the attached contract.\n"
    )
    cleaned = clean_email_body(body, sender="paul@example.com")

    assert "Thank you for your help with this issue." in cleaned.clean_text
    assert "The next step is to review the attached contract." in cleaned.clean_text
    assert cleaned.removed_signature == ""


def test_weak_words_regression_tests():
    # Test cases where weak words appear inside body text sentences
    
    # 1. "Best option is to wait..."
    body1 = (
        "Hi Paul,\n"
        "\n"
        "Best option is to wait for the updated contract.\n"
        "\n"
        "Speak soon.\n"
    )
    cleaned1 = clean_email_body(body1, sender="paul@example.com")
    assert "Best option is to wait for the updated contract." in cleaned1.clean_text
    assert cleaned1.removed_signature == ""

    # 2. "Cheers for that, can you also confirm..."
    body2 = (
        "Hi Dae,\n"
        "\n"
        "Cheers for that, can you also confirm the tariff?\n"
        "\n"
        "Thanks,\n"
    )
    cleaned2 = clean_email_body(body2, sender="casey@example.com")
    # "Cheers for that..." remains, but "Thanks," is a weak signoff on its own line and lacks identity evidence below it, so it shouldn't trigger removal of "Cheers for that"
    assert "Cheers for that, can you also confirm the tariff?" in cleaned2.clean_text
    assert cleaned2.removed_signature == ""


def test_replied_content_with_signature_removes_only_latest_signature():
    body = (
        "Hi Dae,\n"
        "\n"
        "I've updated the contract details.\n"
        "\n"
        "Kind regards,\n"
        "Jane Smith\n"
        "Project Manager\n"
        "jane@example.com\n"
        "\n"
        "-----Original Message-----\n"
        "From: Casey <casey@example.com>\n"
        "Sent: Monday, 30 May 2026 10:00 AM\n"
        "To: Jane <jane@example.com>\n"
        "Subject: RE: Contract\n"
        "\n"
        "Hi Jane,\n"
        "\n"
        "Can you send the contract?\n"
        "\n"
        "Regards,\n"
        "Dae\n"
        "Developer\n"
        "casey@example.com\n"
    )
    cleaned = clean_email_body(body, sender="Jane Smith <jane@example.com>")

    # The clean text should preserve the main message body and the forwarded/replied message,
    # but remove the latest signature ("Kind regards,\nJane Smith\nProject Manager\njane@example.com").
    assert "I've updated the contract details." in cleaned.clean_text
    assert "Jane Smith" not in cleaned.clean_text.split("-----Original Message-----")[0]
    assert "Project Manager" not in cleaned.clean_text.split("-----Original Message-----")[0]
    
    # Original message and its signature remain intact inside the clean body (under forwarded headers, or as part of history)
    assert "-----Original Message-----" in cleaned.clean_text
    assert "Can you send the contract?" in cleaned.clean_text
    assert "Regards,\nDae" in cleaned.clean_text

