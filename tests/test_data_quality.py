import html
import re
from datetime import date, timedelta
from io import BytesIO

from werkzeug.security import generate_password_hash

from app.models import AuditLog, Crop, PriceRecord, Setting, User, db
from app.records.routes import crop_quality, detect_missing_weeks, flagged_record_ids


def create_admin(app, client):
    with app.app_context():
        db.session.add(User(
            username="admin",
            password_hash=generate_password_hash("secret"),
            full_name="Admin",
            role="admin",
            is_active=True,
        ))
        crop = Crop(name_en="Tomato", name_bisaya="Kamatis", is_active=True)
        db.session.add(crop)
        db.session.commit()
        crop_id = crop.id
    response = client.post("/auth/login", data={"username": "admin", "password": "secret"})
    assert response.status_code == 302
    with client.session_transaction() as session:
        session["language"] = "en"
    return crop_id


def add_record(crop_id, week, price, source="MAO", is_filled=False):
    record = PriceRecord(
        crop_id=crop_id, week_start_date=week, price_per_kg=price,
        source=source, is_filled=is_filled,
    )
    db.session.add(record)
    db.session.flush()
    return record


def test_duplicate_is_blocked_and_existing_record_is_offered_for_edit(app, client):
    crop_id = create_admin(app, client)
    payload = {
        "crop_id": crop_id,
        "week_start_date": "2025-01-08",
        "price_per_kg": "72.50",
        "source": "MAO",
    }

    first = client.post("/admin/records/add", data=payload)
    assert first.status_code == 302
    duplicate = client.post("/admin/records/add", data=payload)
    assert duplicate.status_code == 302
    assert "edit=" in duplicate.headers["Location"]
    page = client.get(duplicate.headers["Location"])
    assert "A record already exists" in page.get_data(as_text=True)
    with app.app_context():
        assert PriceRecord.query.count() == 1
        assert AuditLog.query.filter_by(action="duplicate_blocked").count() == 1
        assert AuditLog.query.filter_by(action="add").count() == 1
        assert PriceRecord.query.one().week_start_date == date(2025, 1, 6)


def test_price_validation_and_large_weekly_jump_flag(app, client):
    crop_id = create_admin(app, client)
    base = {
        "crop_id": crop_id,
        "week_start_date": "2025-01-06",
        "price_per_kg": "100.00",
        "source": "MAO",
    }
    assert client.post("/admin/records/add", data={**base, "price_per_kg": "0"}).status_code == 302
    assert client.post("/admin/records/add", data={**base, "price_per_kg": "-1"}).status_code == 302
    assert client.post("/admin/records/add", data={**base, "price_per_kg": "10.123"}).status_code == 302
    client.post("/admin/records/add", data=base)
    client.post("/admin/records/add", data={
        **base, "week_start_date": "2025-01-13", "price_per_kg": "151.00",
    })
    with app.app_context():
        records = PriceRecord.query.order_by(PriceRecord.week_start_date).all()
        assert len(records) == 2
        assert records[1].id in flagged_record_ids(records, 50)


def test_missing_weeks_detect_leading_gap_and_gap_lengths():
    class Record:
        def __init__(self, week):
            self.week_start_date = week

    start = date(2025, 1, 6)
    records = [
        Record(start + timedelta(weeks=1)),
        Record(start + timedelta(weeks=4)),
        Record(start + timedelta(weeks=8)),
    ]
    assert detect_missing_weeks(records, start, start + timedelta(weeks=4)) == [
        start, start + timedelta(weeks=2), start + timedelta(weeks=3),
    ]
    assert (records[1].week_start_date - records[0].week_start_date).days // 7 - 1 == 2
    assert (records[2].week_start_date - records[1].week_start_date).days // 7 - 1 == 3


def test_fill_action_fills_exact_limit_and_leaves_longer_gap_empty(app, client):
    crop_id = create_admin(app, client)
    with app.app_context():
        db.session.add(Setting(key="fill_gap_weeks", value="2"))
        add_record(crop_id, date(2025, 1, 6), 100)
        add_record(crop_id, date(2025, 1, 27), 130)
        add_record(crop_id, date(2025, 2, 24), 160)
        db.session.commit()

    response = client.post(f"/admin/records/fill/{crop_id}")
    assert response.status_code == 302
    with app.app_context():
        filled = PriceRecord.query.filter_by(crop_id=crop_id, is_filled=True).order_by(
            PriceRecord.week_start_date
        ).all()
        assert [row.week_start_date for row in filled] == [date(2025, 1, 13), date(2025, 1, 20)]
        assert [row.price_per_kg for row in filled] == [110, 120]
        assert AuditLog.query.filter_by(action="fill_gap").count() == 2
        assert AuditLog.query.filter_by(action="fill_gaps").count() == 1
        assert PriceRecord.query.filter_by(
            crop_id=crop_id, week_start_date=date(2025, 2, 3)
        ).first() is None


def test_quality_status_changes_at_minimum_week_count(app):
    with app.app_context():
        crop = Crop(name_en="Tomato", name_bisaya="Kamatis")
        db.session.add(crop)
        db.session.flush()
        records = [add_record(crop.id, date(2025, 1, 6), 5)]
        short, _ = crop_quality([crop], {crop.id: records}, 2, 50, 2, {
            "needs_cleaning": "Needs cleaning", "too_short": "Too short", "enough_data": "Enough data",
        })
        enough, _ = crop_quality([crop], {crop.id: records}, 1, 50, 2, {
            "needs_cleaning": "Needs cleaning", "too_short": "Too short", "enough_data": "Enough data",
        })
        assert short[0]["status"] == "Too short"
        assert enough[0]["status"] == "Enough data"


def test_csv_preview_saves_only_valid_rows_and_records_audit(app, client):
    crop_id = create_admin(app, client)
    content = (
        "crop,week_start_date,price_per_kg,source\n"
        "Tomato,2025-01-08,72.50,MAO\n"
        "Unknown,2025-01-13,30,MAO\n"
        "Tomato,2025-01-20,not-a-price,MAO\n"
        "Tomato,2025-01-27,40,unknown\n"
        "Tomato,2025-01-30,45,MAO\n"
        "Tomato,bad-date,45,MAO\n"
        "Tomato,2025-01-08,46,MAO\n"
    )
    response = client.post("/admin/records/upload", data={
        "file": (BytesIO(content.encode()), "prices.csv"),
    }, content_type="multipart/form-data")
    page = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Unknown crop" in page
    assert "Invalid or non-positive price" in page
    assert "Unknown source" in page
    assert "Invalid date" in page
    assert "A record already exists for this week" in page
    match = re.search(r'name="preview_data" value="([^"]*)"', page)
    assert match
    preview_data = html.unescape(match.group(1))
    saved = client.post("/admin/records/upload", data={
        "confirm": "save", "preview_data": preview_data,
    })
    assert saved.status_code == 302
    with app.app_context():
        assert PriceRecord.query.filter_by(crop_id=crop_id).count() == 1
        assert PriceRecord.query.one().week_start_date == date(2025, 1, 6)
        assert AuditLog.query.filter_by(action="upload").count() == 1
        assert AuditLog.query.filter_by(action="upload_preview").count() == 1
        assert AuditLog.query.filter_by(action="upload_add").count() == 1


def test_csv_upload_missing_column_rejects_file(app, client):
    create_admin(app, client)
    response = client.post("/admin/records/upload", data={
        "file": (BytesIO(b"crop,week_start_date,price_per_kg\nTomato,2025-01-06,5\n"), "bad.csv"),
    }, content_type="multipart/form-data")
    assert response.status_code == 200
    assert "Missing columns" in response.get_data(as_text=True)
    with app.app_context():
        assert PriceRecord.query.count() == 0
        assert AuditLog.query.filter_by(action="upload_preview").count() == 1


def test_add_edit_delete_each_create_audit_row(app, client):
    crop_id = create_admin(app, client)
    client.post("/admin/records/add", data={
        "crop_id": crop_id, "week_start_date": "2025-01-06",
        "price_per_kg": "5.00", "source": "MAO",
    })
    with app.app_context():
        record_id = PriceRecord.query.one().id
    client.post(f"/admin/records/{record_id}/edit", data={
        "week_start_date": "2025-01-08", "price_per_kg": "6.00", "source": "DA_Caraga",
    })
    client.post(f"/admin/records/{record_id}/delete")
    with app.app_context():
        assert [row.action for row in AuditLog.query.order_by(AuditLog.id)] == ["add", "edit", "delete"]


def test_viewer_and_anonymous_cannot_access_records_or_upload(app, client):
    anonymous_response = client.get("/admin/records")
    assert anonymous_response.status_code == 302
    assert "/auth/login" in anonymous_response.headers["Location"]
    with app.app_context():
        db.session.add(User(
            username="viewer", password_hash=generate_password_hash("secret"),
            full_name="Viewer", role="viewer", is_active=True,
        ))
        db.session.commit()
    client.post("/auth/login", data={"username": "viewer", "password": "secret"})
    assert client.get("/admin/records").status_code == 302
    assert client.get("/admin/records/upload").status_code == 302


def test_quality_settings_are_editable_and_auto_retrain_defaults_off(app, client):
    create_admin(app, client)
    page = client.get("/admin/settings").get_data(as_text=True)
    assert 'name="minimum_weeks" type="number" min="1" max="5200" step="1" value="104"' in page
    response = client.post("/admin/settings", data={
        "advisory_threshold_pct": "5",
        "volatility_limit": "0.15",
        "minimum_weeks": "52",
        "jump_threshold_pct": "35",
        "fill_gap_weeks": "3",
    })
    assert response.status_code == 200
    with app.app_context():
        assert db.session.get(Setting, "minimum_weeks").value == "52"
        assert db.session.get(Setting, "jump_threshold_pct").value == "35.0"
        assert db.session.get(Setting, "fill_gap_weeks").value == "3"
        assert db.session.get(Setting, "auto_retrain").value == "false"


def test_quality_explanation_follows_selected_language(app, client):
    create_admin(app, client)
    with client.session_transaction() as session:
        session["language"] = "en"
    english = client.get("/admin/records").get_data(as_text=True)
    assert "The badge shows whether there is enough data or the records need review." in english

    with client.session_transaction() as session:
        session["language"] = "bis"
    bisaya = client.get("/admin/records").get_data(as_text=True)
    assert "Nagpakita ang badge kon igo na ang datos o kinahanglan susihon ang mga rekord." in bisaya
    assert "The badge shows whether there is enough data or the records need review." not in bisaya
