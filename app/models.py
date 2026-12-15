from datetime import datetime, timezone
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin

db = SQLAlchemy()
PRICE_SOURCES = ("MAO", "DA_Bantay_Presyo", "DA_Caraga")


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="viewer")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))


class Crop(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name_en = db.Column(db.String(80), nullable=False)
    name_bisaya = db.Column(db.String(80), nullable=False)
    unit = db.Column(db.String(20), nullable=False, default="PHP/kg")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    photo_filename = db.Column(db.String(255), nullable=True)
    photo_attribution = db.Column(db.String(255), nullable=True)
    photo_license = db.Column(db.String(100), nullable=True)
    photo_source_url = db.Column(db.String(500), nullable=True)


class PriceRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    crop_id = db.Column(db.Integer, db.ForeignKey("crop.id"), nullable=False)
    week_start_date = db.Column(db.Date, nullable=False)
    price_per_kg = db.Column(db.Float, nullable=False)
    source = db.Column(db.String(40), nullable=False)
    entered_by = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    is_filled = db.Column(db.Boolean, nullable=False, default=False)
    crop = db.relationship("Crop")
    __table_args__ = (db.UniqueConstraint("crop_id", "week_start_date", name="uq_crop_week"),)


class ModelRun(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    crop_id = db.Column(db.Integer, db.ForeignKey("crop.id"), nullable=False)
    horizon_weeks = db.Column(db.Integer, nullable=False)
    trained_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    n_train_weeks = db.Column(db.Integer)
    n_test_weeks = db.Column(db.Integer)
    xgb_mae = db.Column(db.Float)
    xgb_rmse = db.Column(db.Float)
    xgb_mape = db.Column(db.Float)
    naive_mae = db.Column(db.Float)
    naive_rmse = db.Column(db.Float)
    naive_mape = db.Column(db.Float)
    beats_baseline = db.Column(db.Boolean, default=False)
    model_path = db.Column(db.String(255))
    wilcoxon_p_value = db.Column(db.Float)
    crop = db.relationship("Crop")


class Forecast(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    crop_id = db.Column(db.Integer, db.ForeignKey("crop.id"), nullable=False)
    horizon_weeks = db.Column(db.Integer, nullable=False)
    generated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    target_week_start = db.Column(db.Date, nullable=False)
    predicted_price = db.Column(db.Float, nullable=False)
    latest_price = db.Column(db.Float, nullable=False)
    change_pct = db.Column(db.Float, nullable=False)
    advice_code = db.Column(db.String(20), nullable=False)
    volatile_flag = db.Column(db.Boolean, default=False)
    crop = db.relationship("Crop")


class Setting(db.Model):
    key = db.Column(db.String(80), primary_key=True)
    value = db.Column(db.String(255), nullable=False)


class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    crop_id = db.Column(db.Integer, db.ForeignKey("crop.id"), nullable=True)
    action = db.Column(db.String(40), nullable=False)
    entity = db.Column(db.String(40), nullable=False)
    entity_id = db.Column(db.Integer, nullable=True)
    details = db.Column(db.Text, nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    user = db.relationship("User")
    crop = db.relationship("Crop")
