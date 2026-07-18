import csv
from pathlib import Path
from email_to_ai.pipeline import process_directory
from email_to_ai.sender_profiles import (
    parse_sender_identity,
    normalize_signature_for_fingerprint,
    signature_similarity,
    should_include_in_sender_profiles,
    score_signature_block,
    clean_signature_for_display
)

EML_TEMPLATE_PROFILES = """From: {sender}
To: recipient@example.com
Subject: {subject}
Date: Mon, 26 May 2026 22:12:49 +0800
MIME-Version: 1.0
Content-Type: text/plain; charset="utf-8"
Content-Transfer-Encoding: 7bit

{body}
"""


def test_sender_identity_extraction():
    # Test 1: Full email address
    res = parse_sender_identity("Alex Smith <alex.smith@example.com>")
    assert res["display_name"] == "Alex Smith"
    assert res["email"] == "alex.smith@example.com"
    assert res["domain"] == "example.com"
    assert res["identity_key"] == "email:alex.smith@example.com"
    assert res["confidence"] == "high"

    # Test 2: Double quotes in display name
    res = parse_sender_identity('"Alex Smith" <alex.smith@example.com>')
    assert res["display_name"] == "Alex Smith"
    assert res["email"] == "alex.smith@example.com"
    assert res["confidence"] == "high"

    # Test 3: No display name but email domain can be inferred
    res = parse_sender_identity("Alex Smith (example.com)")
    assert res["email"] == ""
    assert res["domain"] == "example.com"
    assert res["identity_key"] == "name_domain:alex_smith@example.com"
    assert res["confidence"] == "medium"

    # Test 4: Low confidence fallback
    res = parse_sender_identity("No Email Name")
    assert res["email"] == ""
    assert res["domain"] == ""
    assert res["identity_key"] == "name:no_email_name"
    assert res["confidence"] == "low"


def test_signature_normalization_and_similarity():
    sig_plain = (
        "Kind regards,\n"
        "Alex Smith (he/him)\n"
        "\n"
        "Peer Learning Facilitator, UniPASS | COMP1000 | Learning Success | University Library\n"
        "\n"
        "Example University\n"
        "Email | alex.smith@example.com\n"
        "Web | https://www.example.com/students/study-support/skills/unipass/\n"
        "Example University footer notice.\n"
        "CRICOS Provider Code 00301J"
    )

    sig_md_cid = (
        "Kind regards,\n"
        "Alex Smith (he/him)\n"
        "\n"
        "Peer Learning Facilitator, UniPASS | COMP1000 | Learning Success | University Library\n"
        "![](cid:943109a2-e78e-41ee-87ab-9cb80e6365cf)\n"
        "Example University\n"
        "Email | _alex.smith_[@example.com](mailto:alex.smith@example.com)\n"
        "Web | _https://www.example.com/students/study-support/skills/unipass/_\n"
        "Example University footer notice.\n"
        "CRICOS Provider Code 00301J"
    )

    norm_plain = normalize_signature_for_fingerprint(sig_plain)
    norm_md = normalize_signature_for_fingerprint(sig_md_cid)

    # Check replacements of emails, urls, long numbers
    assert "EMAIL" in norm_plain
    assert "URL" in norm_plain
    assert "NUMBER" in norm_plain

    # Verify similarity is very high between plain and markdown/cid formats
    sim = signature_similarity(sig_plain, sig_md_cid)
    assert sim >= 0.70


def test_short_signoff_exclusion_filter():
    # Low-information sign-off without identity markers
    short_sig = "Regards,\nAlice"
    assert not should_include_in_sender_profiles(short_sig)

    # Professional signature with organization/identity markers
    professional_sig = (
        "Regards,\n"
        "Alice Smith\n"
        "Strata Manager | Strata Corp\n"
        "Phone: 08 9456 1234"
    )
    assert should_include_in_sender_profiles(professional_sig)


def test_score_signature_block_prefers_cleaner_variant():
    sig_plain = (
        "Kind regards,\n"
        "Alex Smith (he/him)\n"
        "\n"
        "Peer Learning Facilitator, UniPASS | COMP1000 | Learning Success | University Library\n"
        "\n"
        "Example University\n"
        "Email | alex.smith@example.com\n"
        "Web | https://www.example.com/students/study-support/skills/unipass/\n"
        "Example University footer notice.\n"
        "CRICOS Provider Code 00301J"
    )

    sig_noisy = (
        "Kind regards,\n"
        "Alex Smith (he/him)\n"
        "![](cid:943109a2-e78e-41ee-87ab-9cb80e6365cf)\n"
        "Email | alex.smith@example.com<mailto:Name.Here%7d@example.com>\n"
        "Web | _https://www.example.com/students/study-support/skills/unipass/_\n"
        "CRICOS Provider Code 00301J"
    )

    # Plain text version should score higher than the variant filled with cid, mailto, and markdown link wrappers
    assert score_signature_block(sig_plain) > score_signature_block(sig_noisy)


def test_display_cleanup_removes_mailto_and_cid_artifacts():
    sig_noisy = (
        "Kind regards,\n"
        "Alex Smith (he/him)\n"
        "\n"
        "![](cid:943109a2-e78e-41ee-87ab-9cb80e6365cf)\n"
        "Email | alex.smith@example.com<mailto:Name.Here%7d@example.com>\n"
        "Web | _https://www.example.com/students/study-support/skills/unipass/_\n"
        "Example University"
    )

    cleaned = clean_signature_for_display(sig_noisy)

    # Asserts
    assert "alex.smith@example.com" in cleaned
    assert "mailto:" not in cleaned
    assert "Name.Here" not in cleaned
    assert "%7d" not in cleaned
    assert "cid:" not in cleaned
    assert "![](cid:" not in cleaned
    assert "https://www.example.com" in cleaned
    assert "Example University" in cleaned


def test_sender_profiles_merging_and_exclusion_execution(tmp_path: Path):
    input_dir = tmp_path / "input"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()

    # Casey plain text signature (.eml export)
    body_eml = (
        "Hi Team,\n"
        "Let's meet tomorrow.\n"
        "\n"
        "Kind regards,\n"
        "Alex Smith (he/him)\n"
        "\n"
        "Peer Learning Facilitator, UniPASS | COMP1000 | Learning Success | University Library\n"
        "\n"
        "Example University\n"
        "Email | alex.smith@example.com\n"
        "Web | https://www.example.com/students/study-support/skills/unipass/\n"
        "Example University footer notice.\n"
        "CRICOS Provider Code 00301J"
    )

    # Casey Markdown / cid signature (.msg export)
    body_msg = (
        "Hi Team,\n"
        "Let's meet tomorrow.\n"
        "\n"
        "Kind regards,\n"
        "Alex Smith (he/him)\n"
        "\n"
        "Peer Learning Facilitator, UniPASS | COMP1000 | Learning Success | University Library\n"
        "![](cid:943109a2-e78e-41ee-87ab-9cb80e6365cf)\n"
        "Example University\n"
        "Email | _alex.smith_[@example.com](mailto:alex.smith@example.com)\n"
        "Web | _https://www.example.com/students/study-support/skills/unipass/_\n"
        "Example University footer notice.\n"
        "CRICOS Provider Code 00301J"
    )

    # Different email but same display name
    body_diff_email = (
        "Hi Team,\n"
        "Casey here.\n"
        "\n"
        "Kind regards,\n"
        "Alex Smith (he/him)\n"
        "\n"
        "Peer Learning Facilitator, UniPASS | COMP1000 | Learning Success | University Library\n"
        "\n"
        "Example University\n"
        "Email | casey.dev@example.com\n"
        "Web | https://www.example.com/students/study-support/skills/unipass/\n"
        "Example University footer notice.\n"
        "CRICOS Provider Code 00301J"
    )

    # Excluded short sign-off (meets cleaner threshold but fails should_include_in_sender_profiles due to lack of profile-specific markers and short token count)
    body_short = (
        "Hello!\n"
        "\n"
        "Regards,\n"
        "Alice\n"
        "\n"
        "Executive Officer\n"
        "![](cid:logo.png)"
    )

    # Write emails to inputs
    email1 = EML_TEMPLATE_PROFILES.format(
        sender="Alex Smith <alex.smith@example.com>",
        subject="test email",
        body=body_eml
    )
    email2 = EML_TEMPLATE_PROFILES.format(
        sender="Alex Smith <alex.smith@example.com>",
        subject="test email",
        body=body_msg
    )
    email3 = EML_TEMPLATE_PROFILES.format(
        sender="Alex Smith <casey.dev@example.com>",
        subject="another project email",
        body=body_diff_email
    )
    email4 = EML_TEMPLATE_PROFILES.format(
        sender="Alice Example <alice@example.com>",
        subject="short message",
        body=body_short
    )

    (input_dir / "email1.eml").write_text(email1, encoding="utf-8")
    (input_dir / "email2.eml").write_text(email2, encoding="utf-8")
    (input_dir / "email3.eml").write_text(email3, encoding="utf-8")
    (input_dir / "email4.eml").write_text(email4, encoding="utf-8")

    process_directory(input_dir, output_dir, clear_output=True)

    sender_profiles_path = output_dir / "sender_profiles.md"
    assert sender_profiles_path.exists()

    content = sender_profiles_path.read_text(encoding="utf-8")

    # Assert Alex Smith <alex.smith@example.com> occurs once with count 2
    assert "Profile 1: Alex Smith <alex.smith@example.com>" in content
    assert "Occurrences: 2" in content
    assert "Variants detected: 2" in content

    # Assert that the displayed canonical signature block in output is clean and free of cid / mailto tags
    assert "alex.smith@example.com" in content
    assert "mailto:" not in content
    assert "Name.Here" not in content
    assert "%7d" not in content
    assert "cid:" not in content

    # Assert Alex Smith <casey.dev@example.com> does NOT merge and is a separate profile
    assert "Alex Smith <casey.dev@example.com>" in content
    # Occurrences: 1 for the second one
    assert "Identity key: email:casey.dev@example.com" in content

    # Assert Alice (short sign-off) is completely excluded from sender_profiles.md
    assert "Alice" not in content

    # Verify manifest.csv still counts Alice's removed signature characters
    manifest_path = output_dir / "manifest.csv"
    with manifest_path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        rows = list(reader)

    alice_row = next(row for row in rows if "alice" in row["from"].lower())
    assert int(alice_row["removed_signature_chars"]) > 0
