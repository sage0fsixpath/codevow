from codevow.redact import redact, redact_messages


def test_common_secrets_redacted():
    text = ("Authorization: Bearer abc.def.ghi123456 key sk_live_ABCDEFGH12345678 "
            "ghp_abcdefghijklmnopqrstuvwx1234 AKIAABCDEFGHIJKLMNOP password=hunter2 "
            "postgres://app:s3cret@db.local/x")
    out = redact(text)
    for secret in ("abc.def.ghi123456", "ABCDEFGH12345678", "abcdefghijklmnopqrstuvwx1234",
                   "AKIAABCDEFGHIJKLMNOP", "hunter2", "s3cret"):
        assert secret not in out


def test_plain_messages_untouched():
    msg = "Input should be a valid string [type=string_type, input_value=1001, input_type=int]"
    assert redact(msg) == msg


def test_bodies_are_evidence_and_never_redacted():
    results = {"cases": {"c": {"body": {"token": "password=x"},
                               "outcomes": {"1": {"error": {"message": "password=hunter2"}}}}},
               "findings": [{"reduced": {"password": "password=y"}}]}
    redact_messages(results)
    assert results["cases"]["c"]["body"] == {"token": "password=x"}
    assert results["findings"][0]["reduced"] == {"password": "password=y"}
    assert "hunter2" not in results["cases"]["c"]["outcomes"]["1"]["error"]["message"]
