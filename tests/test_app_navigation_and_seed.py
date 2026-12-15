from werkzeug.security import generate_password_hash

from app import create_app
from app.config import TestingConfig
from app.models import Crop, PriceRecord, User, db


def test_fresh_app_seeds_crop_choices_without_fake_prices():
    app = create_app(TestingConfig)
    with app.test_client() as client:
        response = client.get("/")
    content = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Kamatis" in content
    assert "Talong" in content
    with app.app_context():
        assert Crop.query.count() == 5
        assert PriceRecord.query.count() == 0


def test_admin_navigation_shows_admin_tools():
    app = create_app(TestingConfig)
    with app.app_context():
        db.session.add(User(
            username="admin",
            password_hash=generate_password_hash("secret"),
            full_name="Admin",
            role="admin",
            is_active=True,
        ))
        db.session.commit()

    with app.test_client() as client:
        client.post("/auth/login", data={"username": "admin", "password": "secret"})
        response = client.get("/")
    content = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'href="/admin"' in content
    assert 'href="/admin/records"' in content
    assert 'href="/admin/report"' in content
    assert 'href="/admin/settings"' in content
    assert 'href="/admin/users"' in content


def test_viewer_navigation_hides_admin_tools():
    app = create_app(TestingConfig)
    with app.app_context():
        db.session.add(User(
            username="viewer",
            password_hash=generate_password_hash("secret"),
            full_name="Viewer",
            role="viewer",
            is_active=True,
        ))
        db.session.commit()

    with app.test_client() as client:
        client.post("/auth/login", data={"username": "viewer", "password": "secret"})
        response = client.get("/")
    content = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'href="/admin"' not in content
    assert 'href="/admin/records"' not in content
    assert 'href="/admin/report"' not in content
    assert 'href="/admin/settings"' not in content
    assert 'href="/admin/users"' not in content
