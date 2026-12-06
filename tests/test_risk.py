from decimal import Decimal

from sentinel.models import Withdrawal
from sentinel.risk import assess, extract_signals, next_question


def withdrawal(**changes):
    return Withdrawal(
        **(
            {
                "amount": "5000",
                "address": "0x" + "1" * 40,
                "account_age_days": 400,
                "first_withdrawal": False,
                "new_address": False,
                "recent_deposit": False,
                "historical_average": "5000",
            }
            | changes
        )
    )


def test_same_amount_different_context():
    known = {"status": "ok", "flags": []}
    assert assess(withdrawal(), known, [])["level"] == "low"
    risky = withdrawal(
        account_age_days=2,
        first_withdrawal=True,
        new_address=True,
        recent_deposit=True,
        historical_average="100",
    )
    assert assess(risky, known, [])["level"] == "high"
    assert risky.amount == Decimal("5000")


def test_unknown_address_is_not_low_risk():
    result = assess(withdrawal(), {"status": "unavailable", "flags": []}, [])
    assert result["decision"] == "manual_review"
    assert result["data_gaps"]


def test_care_escalates_and_remembers_previous_signals():
    signals = extract_signals("網路投資老師叫我匯款，保證獲利，每日3%，要保密")
    assert {"stranger", "guaranteed_returns", "secrecy"} <= set(signals)
    assert (
        assess(withdrawal(), {"status": "ok", "flags": []}, signals)["decision"] == "manual_review"
    )
    assert "保證" not in next_question(signals)


def test_negative_context_does_not_trigger_simple_phrases():
    assert "guaranteed_returns" not in extract_signals("沒有保證獲利，這是我自己的錢包")


def test_vendor_flags_are_evidence_not_crime_verdict():
    result = assess(withdrawal(), {"status": "ok", "flags": ["phishing_activities"]}, [])
    assert result["level"] == "high"
    assert result["decision"] == "manual_review"
