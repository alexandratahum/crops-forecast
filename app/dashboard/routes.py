import csv
import io
from datetime import date, timedelta
from pathlib import Path
import pandas as pd
from flask import abort, current_app, render_template, request, redirect, url_for, session, Response, flash, send_from_directory
from flask_login import current_user
from sqlalchemy.exc import SQLAlchemyError
from . import dashboard_bp
from ..models import db, Crop, PriceRecord, Setting, ModelRun, Forecast, AuditLog, User, PRICE_SOURCES
from ..auth import admin_required
from ..crop_photos import (
    MAX_CROP_PHOTO_BYTES,
    CropPhotoLookupError,
    CropPhotoValidationError,
    fetch_crop_photo,
    remove_crop_photo,
    store_uploaded_crop_photo,
)
from ..prediction.predict import predict_next
from ..config import BASE_DIR
from ..advisory.rules import get_advisory, is_volatile
from ..advisory.messages import get_message
from ..translations import RECORDS_TRANSLATIONS, TRANSLATIONS


@dashboard_bp.route("/")
def index():
    lang = session.get("language", "bis")
    crops = Crop.query.filter_by(is_active=True).all()
    crop_id = request.args.get("crop", type=int) or (crops[0].id if crops else None)
    horizon = request.args.get("horizon", 1, type=int)
    crop = Crop.query.filter_by(id=crop_id, is_active=True).first() if crop_id else None
    forecast = None
    history = []
    sources = []
    if crop:
        records = PriceRecord.query.filter(
            PriceRecord.crop_id == crop.id,
            PriceRecord.source.in_(PRICE_SOURCES),
            PriceRecord.week_start_date <= date.today() - timedelta(days=date.today().weekday()),
        ).order_by(PriceRecord.week_start_date).all()
        history = [{"date": r.week_start_date.isoformat(), "price": r.price_per_kg} for r in records]
        sources = sorted({r.source for r in records})
        model_run = ModelRun.query.filter_by(
            crop_id=crop.id, horizon_weeks=horizon
        ).order_by(ModelRun.trained_at.desc()).first()
        model_path = Path(model_run.model_path) if model_run and model_run.model_path else None
        use_real_model = bool(records and model_path and model_path.is_file())
        if use_real_model:
            frame = pd.DataFrame([{"week_start_date": r.week_start_date, "price_per_kg": r.price_per_kg} for r in records])
            latest = records[-1].price_per_kg
            predicted = predict_next(str(model_path), frame, latest)
            sources = sorted({r.source for r in records})
            target_date = records[-1].week_start_date + timedelta(weeks=horizon)

        if use_real_model:
            threshold_setting = Setting.query.filter_by(key="advisory_threshold_pct").first()
            volatility_setting = Setting.query.filter_by(key="volatility_limit").first()
            threshold = float(threshold_setting.value) if threshold_setting else 5.0
            volatility_limit = float(volatility_setting.value) if volatility_setting else 0.15
            code, change = get_advisory(latest, predicted, threshold)
            recent_prices = [record.price_per_kg for record in records[-4:]]
            volatile = is_volatile(recent_prices, volatility_limit)
            forecast = {
                "code": code, "change": change, "predicted": predicted, "latest": latest,
                "target_date": target_date, "generated_at": pd.Timestamp.now(), "volatile": volatile,
                "message": get_message(code, lang),
                "volatile_message": get_message("VOLATILE", lang) if volatile else "",
                "sources": sources,
            }
    return render_template("dashboard.html", crops=crops, crop=crop, horizon=horizon,
                           forecast=forecast, history=history, sources=sources, lang=lang,
                           t=TRANSLATIONS[lang])


@dashboard_bp.route("/language/<lang>")
def language(lang):
    if lang in ("bis", "en"):
        session["language"] = lang
    return redirect(request.referrer or url_for("dashboard.index"))


@dashboard_bp.route("/crop-photos/<int:crop_id>")
def crop_photo(crop_id):
    crop = db.session.get(Crop, crop_id)
    if crop is None or not crop.photo_filename:
        abort(404)
    return send_from_directory(current_app.config["CROP_IMAGE_DIR"], crop.photo_filename)


@dashboard_bp.route("/admin")
@admin_required
def admin_dashboard():
    return render_template(
        "admin_dashboard.html",
        active_crop_count=Crop.query.filter_by(is_active=True).count(),
        price_record_count=PriceRecord.query.count(),
        model_run_count=ModelRun.query.count(),
        user_count=User.query.count(),
    )


@dashboard_bp.route("/admin/train", methods=["POST"])
@admin_required
def train_models():
    import subprocess
    import sys
    result = subprocess.run([sys.executable, str(BASE_DIR / "scripts" / "train_all.py")],
                            cwd=str(BASE_DIR), capture_output=True, text=True)
    if result.returncode == 0:
        return redirect(url_for("dashboard.report"))
    return Response("Training failed:\n" + result.stderr, status=500)


@dashboard_bp.route("/admin/report")
@admin_required
def report():
    runs = ModelRun.query.order_by(ModelRun.crop_id, ModelRun.horizon_weeks).all()
    return render_template("report.html", runs=runs)


@dashboard_bp.route("/admin/report.csv")
@admin_required
def report_csv():
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["crop_id", "horizon", "xgb_mae", "xgb_rmse", "xgb_mape", "naive_mae", "naive_rmse", "naive_mape", "beats_baseline", "wilcoxon_p"])
    for run in ModelRun.query.all():
        writer.writerow([run.crop_id, run.horizon_weeks, run.xgb_mae, run.xgb_rmse, run.xgb_mape,
                         run.naive_mae, run.naive_rmse, run.naive_mape, run.beats_baseline, run.wilcoxon_p_value])
    return Response(output.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=model_accuracy.csv"})


@dashboard_bp.route("/admin/settings", methods=["GET", "POST"])
@admin_required
def settings():
    lang = session.get("language", "bis")
    t = {**TRANSLATIONS[lang], **RECORDS_TRANSLATIONS[lang]}
    if request.method == "POST":
        created_crop = None
        crop_error = None
        try:
            values = {
                "advisory_threshold_pct": (float(request.form["advisory_threshold_pct"]), 0, 100),
                "volatility_limit": (float(request.form["volatility_limit"]), 0, 1),
                "minimum_weeks": (int(request.form["minimum_weeks"]), 1, 5200),
                "jump_threshold_pct": (float(request.form["jump_threshold_pct"]), 0, 10000),
                "fill_gap_weeks": (int(request.form["fill_gap_weeks"]), 0, 52),
            }
            if any(not low <= value <= high for value, low, high in values.values()):
                raise ValueError
            for key, (value, _, _) in values.items():
                setting = db.session.get(Setting, key)
                if setting:
                    setting.value = str(value)
                else:
                    db.session.add(Setting(key=key, value=str(value)))
            auto_retrain = db.session.get(Setting, "auto_retrain")
            auto_value = "true" if request.form.get("auto_retrain") == "true" else "false"
            if auto_retrain:
                auto_retrain.value = auto_value
            else:
                db.session.add(Setting(key="auto_retrain", value=auto_value))
            crop_name = request.form.get("crop_name", "").strip()
            bis_name = request.form.get("crop_name_bisaya", "").strip()
            if crop_name or bis_name:
                if not crop_name or not bis_name or len(crop_name) > 80 or len(bis_name) > 80:
                    raise ValueError
                duplicate = Crop.query.filter(
                    db.func.lower(Crop.name_en) == crop_name.casefold()
                ).first()
                if duplicate:
                    crop_error = t["crop_duplicate"]
                    raise ValueError
                created_crop = Crop(
                    name_en=crop_name,
                    name_bisaya=bis_name,
                    unit="PHP/kg",
                    is_active=True,
                )
                db.session.add(created_crop)
            db.session.commit()
        except (KeyError, TypeError, ValueError):
            db.session.rollback()
            flash(crop_error or t["invalid_settings"], "error")
        else:
            flash(t["settings_saved"], "success")
            if created_crop:
                image_dir = Path(current_app.config["CROP_IMAGE_DIR"])
                try:
                    photo = fetch_crop_photo(created_crop.name_en, created_crop.id, image_dir)
                except CropPhotoLookupError as error:
                    current_app.logger.warning(
                        "Could not find an openly licensed photo for crop id %s: %s",
                        created_crop.id,
                        error,
                    )
                    flash(t["crop_photo_missing"], "warning")
                except OSError:
                    current_app.logger.exception(
                        "Could not save an automatically sourced photo for crop id %s",
                        created_crop.id,
                    )
                    flash(t["crop_photo_failed"], "warning")
                else:
                    created_crop.photo_filename = photo.filename
                    created_crop.photo_attribution = photo.attribution
                    created_crop.photo_license = photo.license
                    created_crop.photo_source_url = photo.source_url
                    try:
                        db.session.commit()
                    except SQLAlchemyError:
                        db.session.rollback()
                        remove_crop_photo(photo.filename, image_dir)
                        raise
                    flash(t["crop_photo_added"], "success")
    threshold = Setting.query.filter_by(key="advisory_threshold_pct").first()
    volatility = Setting.query.filter_by(key="volatility_limit").first()
    minimum_weeks = Setting.query.filter_by(key="minimum_weeks").first()
    jump_threshold = Setting.query.filter_by(key="jump_threshold_pct").first()
    fill_gap_weeks = Setting.query.filter_by(key="fill_gap_weeks").first()
    auto_retrain = Setting.query.filter_by(key="auto_retrain").first()
    crops = Crop.query.order_by(Crop.is_active.desc(), Crop.name_en).all()
    return render_template("settings.html", threshold=threshold.value if threshold else "5.0",
                           volatility=volatility.value if volatility else "0.15",
                           minimum_weeks=minimum_weeks.value if minimum_weeks else "104",
                           jump_threshold=jump_threshold.value if jump_threshold else "50",
                           fill_gap_weeks=fill_gap_weeks.value if fill_gap_weeks else "2",
                           auto_retrain=auto_retrain.value == "true" if auto_retrain else False,
                           crops=crops, t=t)


@dashboard_bp.route("/admin/crops/<int:crop_id>/edit", methods=["POST"])
@admin_required
def edit_crop(crop_id):
    lang = session.get("language", "bis")
    t = {**TRANSLATIONS[lang], **RECORDS_TRANSLATIONS[lang]}
    if request.content_length and request.content_length > MAX_CROP_PHOTO_BYTES + 64 * 1024:
        flash(t["crop_photo_too_large"], "error")
        return redirect(url_for("dashboard.settings"))
    crop = db.session.get(Crop, crop_id)
    if crop is None:
        flash(t["crop_missing"], "error")
        return redirect(url_for("dashboard.settings"))

    name_en = request.form.get("crop_name", "").strip()
    name_bisaya = request.form.get("crop_name_bisaya", "").strip()
    if not name_en or not name_bisaya or len(name_en) > 80 or len(name_bisaya) > 80:
        flash(t["invalid_crop"], "error")
        return redirect(url_for("dashboard.settings"))
    duplicate = Crop.query.filter(
        db.func.lower(Crop.name_en) == name_en.casefold(),
        Crop.id != crop_id,
    ).first()
    if duplicate:
        flash(t["crop_duplicate"], "error")
        return redirect(url_for("dashboard.settings"))

    uploaded_file = request.files.get("photo")
    new_photo = None
    image_dir = Path(current_app.config["CROP_IMAGE_DIR"])
    if uploaded_file and uploaded_file.filename:
        try:
            new_photo = store_uploaded_crop_photo(uploaded_file, crop_id, image_dir)
        except CropPhotoValidationError as error:
            flash(str(error), "error")
            return redirect(url_for("dashboard.settings"))

    old_filename = crop.photo_filename
    crop.name_en = name_en
    crop.name_bisaya = name_bisaya
    if new_photo:
        crop.photo_filename = new_photo.filename
        crop.photo_attribution = new_photo.attribution
        crop.photo_license = new_photo.license
        crop.photo_source_url = new_photo.source_url
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        if new_photo:
            remove_crop_photo(new_photo.filename, image_dir)
        raise

    if new_photo and old_filename:
        try:
            remove_crop_photo(old_filename, image_dir)
        except OSError:
            current_app.logger.exception("Could not remove the previous photo for crop id %s", crop_id)
            flash(t["crop_photo_cleanup_failed"], "warning")
    flash(t["crop_updated"], "success")
    return redirect(url_for("dashboard.settings"))


@dashboard_bp.route("/admin/crops/<int:crop_id>/delete", methods=["POST"])
@admin_required
def delete_crop(crop_id):
    lang = session.get("language", "bis")
    t = {**TRANSLATIONS[lang], **RECORDS_TRANSLATIONS[lang]}
    crop = db.session.get(Crop, crop_id)
    if crop is None:
        flash(t["crop_missing"], "error")
        return redirect(url_for("dashboard.settings"))

    has_history = any((
        PriceRecord.query.filter_by(crop_id=crop_id).first(),
        ModelRun.query.filter_by(crop_id=crop_id).first(),
        Forecast.query.filter_by(crop_id=crop_id).first(),
        AuditLog.query.filter_by(crop_id=crop_id).first(),
    ))
    if has_history:
        crop.is_active = False
        db.session.commit()
        flash(t["crop_archived"], "success")
        return redirect(url_for("dashboard.settings"))

    filename = crop.photo_filename
    db.session.delete(crop)
    db.session.commit()
    if filename:
        try:
            remove_crop_photo(filename, Path(current_app.config["CROP_IMAGE_DIR"]))
        except OSError:
            current_app.logger.exception("Could not remove the photo for deleted crop id %s", crop_id)
            flash(t["crop_photo_cleanup_failed"], "warning")
    flash(t["crop_deleted"], "success")
    return redirect(url_for("dashboard.settings"))


@dashboard_bp.route("/admin/crops/<int:crop_id>/restore", methods=["POST"])
@admin_required
def restore_crop(crop_id):
    lang = session.get("language", "bis")
    t = {**TRANSLATIONS[lang], **RECORDS_TRANSLATIONS[lang]}
    crop = db.session.get(Crop, crop_id)
    if crop is None:
        flash(t["crop_missing"], "error")
    else:
        crop.is_active = True
        db.session.commit()
        flash(t["crop_restored"], "success")
    return redirect(url_for("dashboard.settings"))


@dashboard_bp.route("/admin/users", methods=["GET", "POST"])
@admin_required
def users():
    if request.method == "POST":
        from werkzeug.security import generate_password_hash
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        full_name = request.form.get("full_name", "").strip()
        role = request.form.get("role", "viewer")
        if username and password and role in ("admin", "viewer") and not User.query.filter_by(username=username).first():
            db.session.add(User(username=username, password_hash=generate_password_hash(password),
                                full_name=full_name or username, role=role, is_active=True))
            db.session.commit()
    users = User.query.order_by(User.username).all()
    return render_template("users.html", users=users)


@dashboard_bp.route("/admin/users/<int:user_id>/toggle", methods=["POST"])
@admin_required
def toggle_user(user_id):
    user = db.session.get(User, user_id)
    if user and user.id != current_user.id:
        user.is_active = not user.is_active
        db.session.commit()
    return redirect(url_for("dashboard.users"))
