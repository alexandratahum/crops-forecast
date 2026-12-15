from datetime import date

from werkzeug.security import check_password_hash, generate_password_hash

from app import create_app
from app.admin_accounts import reset_admin_password
from app.config import TestingConfig
from app.models import Crop, PriceRecord, User, db


def _persistent_config(database_path, password):
    class PersistentTestingConfig(TestingConfig):
        pass

    PersistentTestingConfig.SQLALCHEMY_DATABASE_URI = (
        f"sqlite:///{database_path.as_posix()}"
    )
    PersistentTestingConfig.ADMIN_PASSWORD = password
    return PersistentTestingConfig


def test_admin_bootstrap_hashes_password_once_and_preserves_existing_data(tmp_path):
    database_path = tmp_path / "admin-bootstrap.db"
    first_app = create_app(_persistent_config(database_path, "first-secret"))

    with first_app.app_context():
        admin = User.query.filter_by(username="admin").one()
        original_hash = admin.password_hash
        crop = Crop.query.filter_by(name_en="Tomato").one()
        db.session.add(PriceRecord(
            crop_id=crop.id,
            week_start_date=date(2025, 1, 6),
            price_per_kg=42.5,
            source="MAO",
        ))
        db.session.add(User(
            username="farmer",
            password_hash=generate_password_hash("farmer-secret"),
            full_name="Farmer",
            role="viewer",
            is_active=True,
        ))
        db.session.commit()

        assert admin.role == "admin"
        assert check_password_hash(original_hash, "first-secret")
        assert original_hash != "first-secret"

    second_app = create_app(_persistent_config(database_path, "new-secret"))
    with second_app.app_context():
        admin = User.query.filter_by(username="admin").one()
        assert admin.password_hash == original_hash
        assert check_password_hash(admin.password_hash, "first-secret")
        assert not check_password_hash(admin.password_hash, "new-secret")
        assert User.query.filter_by(username="farmer").count() == 1
        assert Crop.query.count() == 5
        assert PriceRecord.query.count() == 1


def test_admin_is_not_created_without_configured_password(tmp_path):
    app = create_app(_persistent_config(tmp_path / "no-password.db", None))
    with app.app_context():
        assert User.query.filter_by(username="admin").first() is None


def test_explicit_password_reset_updates_hash_and_restores_admin_role(app):
    with app.app_context():
        db.session.add(User(
            username="admin",
            password_hash=generate_password_hash("old-secret"),
            full_name="Existing administrator",
            role="viewer",
            is_active=False,
        ))
        db.session.commit()

        admin = reset_admin_password("new-secret")

        assert admin.full_name == "Existing administrator"
        assert admin.role == "admin"
        assert admin.is_active
        assert check_password_hash(admin.password_hash, "new-secret")
        assert not check_password_hash(admin.password_hash, "old-secret")


def test_admin_login_shows_error_redirects_safely_and_can_logout(client, app):
    with app.app_context():
        db.session.add(User(
            username="admin",
            password_hash=generate_password_hash("correct-secret"),
            full_name="Admin",
            role="admin",
            is_active=True,
        ))
        db.session.commit()

    failed = client.post(
        "/auth/login",
        data={"username": "admin", "password": "incorrect"},
    )
    assert failed.status_code == 200
    assert "Invalid username or password." in failed.get_data(as_text=True)

    logged_in = client.post(
        "/auth/login?next=https://example.com/",
        data={"username": "admin", "password": "correct-secret"},
    )
    assert logged_in.status_code == 302
    assert logged_in.headers["Location"] == "/admin"

    dashboard = client.get("/admin")
    content = dashboard.get_data(as_text=True)
    assert dashboard.status_code == 200
    assert "Admin Dashboard" in content
    assert 'href="/admin/report.csv"' in content
    assert 'href="/admin/users"' in content

    logged_out = client.post("/auth/logout")
    assert logged_out.status_code == 302
    assert client.get("/admin").status_code == 302


def test_viewer_login_cannot_access_admin_dashboard(client, app):
    with app.app_context():
        db.session.add(User(
            username="farmer",
            password_hash=generate_password_hash("farmer-secret"),
            full_name="Farmer",
            role="viewer",
            is_active=True,
        ))
        db.session.commit()

    logged_in = client.post(
        "/auth/login",
        data={"username": "farmer", "password": "farmer-secret"},
    )
    assert logged_in.status_code == 302
    assert logged_in.headers["Location"] == "/"
    assert client.get("/admin").status_code == 302
