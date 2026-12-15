import html
import time
from datetime import date, timedelta
from unittest.mock import Mock
from app.models import db, User, Crop, ModelRun, PriceRecord
from werkzeug.security import generate_password_hash


def test_public_dashboard(client):
    response = client.get("/")
    assert response.status_code == 200
    content = html.unescape(response.get_data(as_text=True))
    assert "Pagtagna sa Presyo sa Tanom" in content
    assert "Pagtan-aw sa gipaabot nga presyo sa mga tanom." in content
    content = html.unescape(response.get_data(as_text=True))
    assert "class=\"brand\"" in content
    assert "Crop Advisory" in content
    assert "Bisaya" in content
    assert "English" in content
    assert "Dashboard" in content
    assert "Login" in content
    assert "forecast-period" in content


def test_health_check_reports_available_service(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json == {"status": "ok"}


def test_english_dashboard_translates_title_subtitle_and_fall_label(client, app, monkeypatch):
    with app.app_context():
        crop = Crop(name_en="Tomato", name_bisaya="Kamatis")
        db.session.add(crop)
        db.session.flush()
        crop_id = crop.id
        db.session.add(PriceRecord(
            crop_id=crop_id,
            week_start_date=date.today() - timedelta(days=date.today().weekday()),
            price_per_kg=57,
            source="MAO",
        ))
        db.session.add(ModelRun(
            crop_id=crop_id,
            horizon_weeks=1,
            model_path="trained-xgboost.joblib",
        ))
        db.session.commit()

    monkeypatch.setattr("app.dashboard.routes.Path.is_file", lambda _path: True)
    monkeypatch.setattr("app.dashboard.routes.predict_next", Mock(return_value=50.0))
    with client.session_transaction() as session:
        session["language"] = "en"

    response = client.get(f"/?crop={crop_id}")
    content = html.unescape(response.get_data(as_text=True))
    assert response.status_code == 200
    assert "Crop Price Forecast" in content
    assert "View expected crop prices." in content
    assert "PRICE FALLING" in content
    assert "UBOS ANG PRESYO" not in content


def test_login_page_has_fullscreen_farmer_background_and_floating_form(client):
    response = client.get("/auth/login")
    content = html.unescape(response.get_data(as_text=True))
    assert response.status_code == 200
    assert 'class="login-background"' in content
    assert "A Filipino farmer working in a rice field in Bohol" in content
    assert 'class="login-form-panel"' in content
    assert "Admin username:" not in content


def test_dashboard_does_not_substitute_latest_price_for_missing_model(client, app):
    with app.app_context():
        crop = Crop(name_en="Unmodeled crop", name_bisaya="Tanom nga walay modelo")
        db.session.add(crop)
        db.session.flush()
        db.session.add(PriceRecord(
            crop_id=crop.id,
            week_start_date=date(2026, 12, 7),
            price_per_kg=72.5,
            source="MAO",
        ))
        db.session.commit()
        crop_id = crop.id

    response = client.get(f"/?crop={crop_id}")
    assert response.status_code == 200
    content = html.unescape(response.get_data(as_text=True))
    assert "Wala pa'y forecast." in content
    assert "Gipaabot nga presyo" not in content


def test_dashboard_does_not_use_synthetic_demo_forecasts(client, app, monkeypatch):
    with app.app_context():
        crop = Crop(name_en="Tomato", name_bisaya="Kamatis")
        db.session.add(crop)
        db.session.flush()
        crop_id = crop.id
        db.session.commit()

    demo_predictor = Mock(return_value=60.0)
    monkeypatch.setattr("app.dashboard.routes.predict_next", demo_predictor)

    response = client.get(f"/?crop={crop_id}")
    content = html.unescape(response.get_data(as_text=True))
    assert response.status_code == 200
    assert not demo_predictor.called
    assert "Wala pa'y forecast." in content
    assert "SYNTHETIC DEMO" not in content


def test_admin_route_redirects_to_login(client):
    for path in ("/admin", "/admin/report"):
        response = client.get(path)
        assert response.status_code == 302
        assert "/auth/login" in response.headers["Location"]


def test_empty_model_report_shows_no_results_without_creating_runs(client, app):
    with app.app_context():
        db.session.add(User(
            username="admin",
            password_hash=generate_password_hash("secret"),
            full_name="Admin",
            role="admin",
            is_active=True,
        ))
        db.session.commit()

    client.post("/auth/login", data={"username": "admin", "password": "secret"})
    response = client.get("/admin/report")
    content = html.unescape(response.get_data(as_text=True))

    assert response.status_code == 200
    assert "No model results yet." in content
    assert "SAMPLE OUTPUT ONLY" not in content
    assert "Example only" not in content
    assert "2.150" not in content
    with app.app_context():
        assert ModelRun.query.count() == 0


def test_model_report_shows_real_runs_without_example_content(client, app):
    with app.app_context():
        crop = Crop(name_en="Tomato", name_bisaya="Kamatis")
        db.session.add(crop)
        db.session.flush()
        db.session.add(ModelRun(
            crop_id=crop.id,
            horizon_weeks=1,
            xgb_mae=1.25,
            xgb_rmse=1.8,
            xgb_mape=3.45,
            naive_mae=2.1,
            beats_baseline=True,
            wilcoxon_p_value=0.0312,
        ))
        db.session.add(User(
            username="admin",
            password_hash=generate_password_hash("secret"),
            full_name="Admin",
            role="admin",
            is_active=True,
        ))
        db.session.commit()

    client.post("/auth/login", data={"username": "admin", "password": "secret"})
    response = client.get("/admin/report")
    content = html.unescape(response.get_data(as_text=True))

    assert response.status_code == 200
    assert "SAMPLE OUTPUT ONLY" not in content
    assert "Example only" not in content
    assert "1.250" in content


def test_viewer_cannot_access_admin(client, app):
    with app.app_context():
        db.session.add(User(username="viewer", password_hash=generate_password_hash("secret"),
                            full_name="Viewer", role="viewer", is_active=True))
        db.session.commit()
    client.post("/auth/login", data={"username": "viewer", "password": "secret"})
    response = client.get("/admin/report")
    assert response.status_code == 302


def test_forecast_response_under_two_seconds(client):
    start = time.perf_counter()
    response = client.get("/")
    elapsed = time.perf_counter() - start
    assert response.status_code == 200
    assert elapsed < 2.0
