import json
import sqlite3
from datetime import date
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, Mock

from sqlalchemy import inspect
from werkzeug.security import generate_password_hash

from app import create_app
from app.config import TestingConfig
from app.crop_photos import (
    MAX_CROP_PHOTO_BYTES,
    CropPhoto,
    CropPhotoLookupError,
    fetch_crop_photo,
)
from app.models import Crop, PriceRecord, User, db


JPEG_BYTES = b"\xff\xd8\xfftest-image"
SETTINGS_FORM = {
    "advisory_threshold_pct": "5",
    "volatility_limit": "0.15",
    "minimum_weeks": "104",
    "jump_threshold_pct": "50",
    "fill_gap_weeks": "2",
}


def _persistent_config(database_path: Path):
    class PersistentTestingConfig(TestingConfig):
        pass

    PersistentTestingConfig.SQLALCHEMY_DATABASE_URI = f"sqlite:///{database_path.as_posix()}"
    PersistentTestingConfig.CROP_IMAGE_DIR = str(database_path.parent / "crop-photos")
    return PersistentTestingConfig


def _login_admin(app, client):
    with app.app_context():
        db.session.add(User(
            username="admin",
            password_hash=generate_password_hash("test-secret"),
            full_name="Admin",
            role="admin",
            is_active=True,
        ))
        db.session.commit()
    client.post("/auth/login", data={"username": "admin", "password": "test-secret"})


def _mock_response(body, url, content_type):
    response = MagicMock()
    response.__enter__.return_value = response
    response.__exit__.return_value = False
    response.geturl.return_value = url
    response.headers.get_content_type.return_value = content_type
    response.read.side_effect = lambda size=-1: body if size < 0 else body[:size]
    return response


def test_wikimedia_photo_lookup_saves_openly_licensed_image_and_credit(tmp_path, monkeypatch):
    pages = {
        "malformed": None,
        "wrong-shape": {
            "index": "invalid",
            "title": "File:Malformed image metadata.jpg",
            "imageinfo": [None],
        },
        "invalid-url": {
            "index": 0,
            "title": "File:Malformed image URL.jpg",
            "imageinfo": [{
                "thumburl": "https://[invalid",
                "extmetadata": {
                    "LicenseShortName": {"value": "CC BY 4.0"},
                    "Artist": {"value": "Jane Doe"},
                },
            }],
        },
        "1": {
            "index": 1,
            "title": "File:Banana noncommercial.jpg",
            "imageinfo": [{
                "thumburl": "https://thumb.wikimedia.org/banana-nc.jpg",
                "extmetadata": {
                    "LicenseShortName": {"value": "CC BY-NC 4.0"},
                    "Artist": {"value": "Private Photographer"},
                },
            }],
        },
        "2": {
            "index": 2,
            "title": "File:Banana bunch.jpg",
            "imageinfo": [{
                "thumburl": "https://thumb.wikimedia.org/banana-bunch.jpg",
                "extmetadata": {
                    "LicenseShortName": {"value": "CC BY-SA 4.0"},
                    "Artist": {"value": '<a href="/wiki/Photographer">Jane Doe</a>'},
                },
            }],
        },
    }
    responses = [
        _mock_response(
            json.dumps({"query": {"pages": pages}}).encode(),
            "https://commons.wikimedia.org/w/api.php",
            "application/json",
        ),
        _mock_response(
            JPEG_BYTES,
            "https://thumb.wikimedia.org/banana-bunch.jpg",
            "image/jpeg",
        ),
    ]
    monkeypatch.setattr("app.crop_photos.urlopen", Mock(side_effect=responses))

    photo = fetch_crop_photo("Banana", 7, tmp_path)

    assert photo.attribution == "Jane Doe"
    assert photo.license == "CC BY-SA 4.0"
    assert photo.source_url == "https://commons.wikimedia.org/wiki/File:Banana_bunch.jpg"
    assert (tmp_path / photo.filename).read_bytes() == JPEG_BYTES


def test_add_crop_fetches_photo_and_shows_credit_on_public_dashboard(app, client, tmp_path, monkeypatch):
    _login_admin(app, client)
    app.config["CROP_IMAGE_DIR"] = str(tmp_path)

    def fake_fetch(crop_name, crop_id, image_dir):
        assert crop_name == "Banana"
        image_dir.mkdir(parents=True, exist_ok=True)
        filename = f"crop-{crop_id}-test.jpg"
        (image_dir / filename).write_bytes(JPEG_BYTES)
        return CropPhoto(
            filename=filename,
            attribution="Jane Doe",
            license="CC BY-SA 4.0",
            source_url="https://commons.wikimedia.org/wiki/File:Banana_bunch.jpg",
        )

    monkeypatch.setattr("app.dashboard.routes.fetch_crop_photo", fake_fetch)
    response = client.post(
        "/admin/settings",
        data={**SETTINGS_FORM, "crop_name": "Banana", "crop_name_bisaya": "Saging"},
    )

    assert response.status_code == 200
    assert "Wikimedia Commons" in response.get_data(as_text=True)
    with app.app_context():
        crop = Crop.query.filter_by(name_en="Banana").one()
        assert crop.photo_attribution == "Jane Doe"
        crop_id = crop.id

    page = client.get("/")
    content = page.get_data(as_text=True)
    assert f"/crop-photos/{crop_id}" in content
    assert "Jane Doe" in content
    assert "CC BY-SA 4.0" in content
    assert "commons.wikimedia.org/wiki/File:Banana_bunch.jpg" in content
    assert client.get(f"/crop-photos/{crop_id}").data == JPEG_BYTES


def test_photo_lookup_failure_keeps_crop_and_displays_upload_fallback(app, client, monkeypatch):
    _login_admin(app, client)
    with client.session_transaction() as session:
        session["language"] = "en"

    monkeypatch.setattr(
        "app.dashboard.routes.fetch_crop_photo",
        Mock(side_effect=CropPhotoLookupError("No matching image.")),
    )

    response = client.post(
        "/admin/settings",
        data={**SETTINGS_FORM, "crop_name": "Plantain", "crop_name_bisaya": "Saging nga saba"},
    )

    assert response.status_code == 200
    content = response.get_data(as_text=True)
    assert "no suitable licensed photo was found" in content
    assert 'name="photo" type="file"' in content
    with app.app_context():
        crop = Crop.query.filter_by(name_en="Plantain").one()
        assert crop.photo_filename is None


def test_edit_crop_changes_names_and_uploads_photo(app, client, tmp_path):
    _login_admin(app, client)
    app.config["CROP_IMAGE_DIR"] = str(tmp_path)
    with app.app_context():
        crop = Crop(name_en="Banana", name_bisaya="Saging")
        db.session.add(crop)
        db.session.commit()
        crop_id = crop.id

    response = client.post(
        f"/admin/crops/{crop_id}/edit",
        data={
            "crop_name": "Plantain",
            "crop_name_bisaya": "Saging nga saba",
            "photo": (BytesIO(JPEG_BYTES), "plantain.jpg"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == 302
    with app.app_context():
        crop = db.session.get(Crop, crop_id)
        assert crop.name_en == "Plantain"
        assert crop.name_bisaya == "Saging nga saba"
        assert crop.photo_attribution == "Uploaded by an administrator"
        filename = crop.photo_filename
    assert (tmp_path / filename).read_bytes() == JPEG_BYTES
    assert client.get(f"/crop-photos/{crop_id}").data == JPEG_BYTES


def test_edit_rejects_photo_larger_than_four_megabytes(app, client, tmp_path):
    _login_admin(app, client)
    app.config["CROP_IMAGE_DIR"] = str(tmp_path)
    with app.app_context():
        crop = Crop(name_en="Banana", name_bisaya="Saging")
        db.session.add(crop)
        db.session.commit()
        crop_id = crop.id
    with client.session_transaction() as session:
        session["language"] = "en"

    response = client.post(
        f"/admin/crops/{crop_id}/edit",
        data={
            "crop_name": "Banana",
            "crop_name_bisaya": "Saging",
            "photo": (BytesIO(b"\xff\xd8\xff" + b"x" * MAX_CROP_PHOTO_BYTES), "large.jpg"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert "Image must be 4 MB or smaller" in response.get_data(as_text=True)
    with app.app_context():
        assert db.session.get(Crop, crop_id).photo_filename is None


def test_viewer_cannot_edit_or_delete_crops(app, client):
    with app.app_context():
        crop = Crop(name_en="Banana", name_bisaya="Saging")
        viewer = User(
            username="farmer",
            password_hash=generate_password_hash("test-secret"),
            full_name="Farmer",
            role="viewer",
            is_active=True,
        )
        db.session.add_all([crop, viewer])
        db.session.commit()
        crop_id = crop.id
    client.post("/auth/login", data={"username": "farmer", "password": "test-secret"})

    edit_response = client.post(
        f"/admin/crops/{crop_id}/edit",
        data={"crop_name": "Plantain", "crop_name_bisaya": "Saging nga saba"},
    )
    delete_response = client.post(f"/admin/crops/{crop_id}/delete")

    assert edit_response.status_code == 302
    assert delete_response.status_code == 302
    with app.app_context():
        crop = db.session.get(Crop, crop_id)
        assert crop is not None
        assert crop.name_en == "Banana"


def test_unused_crop_is_deleted_and_crop_with_price_history_is_archived(app, client):
    _login_admin(app, client)
    with app.app_context():
        unused = Crop(name_en="Banana", name_bisaya="Saging")
        used = Crop(name_en="Mango", name_bisaya="Mangga")
        db.session.add_all([unused, used])
        db.session.flush()
        unused_id = unused.id
        used_id = used.id
        db.session.add(PriceRecord(
            crop_id=used_id,
            week_start_date=date(2025, 1, 6),
            price_per_kg=30,
            source="MAO",
        ))
        db.session.commit()

    assert client.post(f"/admin/crops/{unused_id}/delete").status_code == 302
    assert client.post(f"/admin/crops/{used_id}/delete").status_code == 302
    with app.app_context():
        assert db.session.get(Crop, unused_id) is None
        archived = db.session.get(Crop, used_id)
        assert archived is not None
        assert archived.is_active is False
        assert PriceRecord.query.filter_by(crop_id=used_id).count() == 1

    dashboard = client.get("/")
    assert f'<option value="{used_id}"' not in dashboard.get_data(as_text=True)
    assert client.get(f"/?crop={used_id}").status_code == 200
    assert client.post(f"/admin/crops/{used_id}/restore").status_code == 302
    with app.app_context():
        assert db.session.get(Crop, used_id).is_active is True


def test_crop_photo_columns_migrate_on_existing_database(tmp_path):
    database_path = tmp_path / "old-crops.db"
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "CREATE TABLE crop (id INTEGER PRIMARY KEY, name_en VARCHAR(80) NOT NULL, "
            "name_bisaya VARCHAR(80) NOT NULL, unit VARCHAR(20) NOT NULL, "
            "is_active BOOLEAN NOT NULL)"
        )

    app = create_app(_persistent_config(database_path))
    with app.app_context():
        columns = {column["name"] for column in inspect(db.engine).get_columns("crop")}
        assert {
            "photo_filename",
            "photo_attribution",
            "photo_license",
            "photo_source_url",
        }.issubset(columns)


def test_default_crops_are_not_recreated_after_admin_removes_one(tmp_path):
    database_path = tmp_path / "removed-default-crop.db"
    config = _persistent_config(database_path)
    first_app = create_app(config)
    with first_app.app_context():
        tomato = Crop.query.filter_by(name_en="Tomato").one()
        db.session.delete(tomato)
        db.session.commit()

    second_app = create_app(config)
    with second_app.app_context():
        assert Crop.query.filter_by(name_en="Tomato").first() is None
