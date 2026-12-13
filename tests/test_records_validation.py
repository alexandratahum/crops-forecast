from datetime import timedelta
from app.records.routes import current_week_start, is_synthetic_demo_csv, validate_rows


def test_duplicates_preview_and_negative_price():
    rows = [
        {"crop": "Tomato", "week_start_date": "2024-01-01", "price_per_kg": "-2", "source": "MAO"},
        {"crop": "Tomato", "week_start_date": "bad-date", "price_per_kg": "50", "source": "MAO"},
    ]
    preview, errors = validate_rows(rows)
    assert len(preview) == 2
    assert errors


def test_missing_required_column():
    required = {"crop", "week_start_date", "price_per_kg", "source"}
    missing = required - {"crop", "week_start_date", "price_per_kg"}
    assert "source" in missing


def test_unknown_price_source_is_rejected():
    rows = [{
        "crop": "Tomato",
        "week_start_date": "2024-01-01",
        "price_per_kg": "50",
        "source": "invented",
    }]
    preview, errors = validate_rows(rows)
    assert preview[0]["errors"]
    assert any("source must be" in error for error in errors)


def test_future_week_is_not_accepted_as_historical_price():
    next_week = current_week_start() + timedelta(weeks=1)
    rows = [{
        "crop": "Tomato",
        "week_start_date": next_week.isoformat(),
        "price_per_kg": "50",
        "source": "MAO",
    }]
    preview, errors = validate_rows(rows)
    assert preview[0]["errors"]
    assert any("future price weeks" in error for error in errors)


def test_synthetic_demo_csv_is_identified_for_upload_rejection():
    assert is_synthetic_demo_csv("# SYNTHETIC DATA — FOR DEMONSTRATION ONLY\ncrop,week_start_date")
    assert not is_synthetic_demo_csv("crop,week_start_date,price_per_kg,source")
