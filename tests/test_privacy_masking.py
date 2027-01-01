from app.privacy_masking import mask_email, mask_phone, mask_text, mask_token


def test_mask_email():
    assert mask_email("alice@example.com") == "a***e@example.com"


def test_mask_phone():
    assert mask_phone("+65 9123 4567") == "***-***-4567"


def test_mask_token():
    assert mask_token("tvly-abcdefgh") == "tvly***"


def test_mask_text():
    masked = mask_text("mail alice@example.com call +65 9123 4567 token Bearer abcdefgh12345")
    assert "alice@example.com" not in masked
    assert "9123 4567" not in masked
    assert "abcdefgh12345" not in masked
    assert "a***e@example.com" in masked

def test_bearer_masking_covers_case_and_standard_token_characters():
    for token in ("abc+def/ghi==", "123456789012345", "abc~def_ghi", "short"):
        for scheme in ("Bearer", "bearer", "BEARER"):
            assert mask_text(f"{scheme} {token} next") == f"{scheme} [REDACTED] next"

def test_quoted_and_truncated_secret_values_do_not_leak_suffixes():
    from app.privacy_masking import redact_secret_text
    for text in (
        'password="fixture-before quote\\\" fixture-after"',
        "secret='fixture-before quote\\' fixture-after'",
        'api_key="fixture-before fixture-after',
        "password=short",
    ):
        redacted = redact_secret_text(text)
        assert "fixture-before" not in redacted
        assert "fixture-after" not in redacted
        assert "short" not in redacted


def test_source_scanner_and_runtime_redaction_recognize_same_provider_keys():
    from scripts.validate_canonical import secret_pattern_labels
    from app.privacy_masking import redact_secret_text
    cases = (
        ('openai_key', 'sk'+'-'+'A0b_'*10),
        ('github_fine_grained', 'github_'+'pat_'+'aB1_'*15),
        ('hf_access_token', 'hf'+'_'+'aB1'*10),
        ('google_api_key', 'AI'+'za'+'X'*35),
        ('slack_token', 'xox'+'b-'+'Z'*20),
        ('anthropic_key', 'sk'+'-ant-'+'aB1'*10),
        ('stripe_live_key', 'sk'+'_live_'+'A'*20),
    )
    for label, token in cases:
        assert label in secret_pattern_labels(token.encode())
        assert token not in redact_secret_text('response: '+token)
