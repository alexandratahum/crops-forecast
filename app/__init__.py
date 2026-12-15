from flask import Flask, session
from flask_login import LoginManager
from flask_wtf import CSRFProtect
from sqlalchemy import inspect, text
from .config import Config
from .admin_accounts import ensure_admin_account
from .models import db, User, Crop, Setting
from .translations import TRANSLATIONS

login_manager = LoginManager()
csrf = CSRFProtect()
DEFAULT_CROPS = (
    ("Tomato", "Kamatis"),
    ("Eggplant", "Talong"),
    ("String beans", "Sitaw"),
    ("Ampalaya", "Ampalaya"),
    ("Corn", "Mais"),
)


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message_category = "warning"
    csrf.init_app(app)

    @app.context_processor
    def inject_common_translations():
        return {"common_t": TRANSLATIONS[session.get("language", "bis")]}

    @login_manager.user_loader
    def load_user(user_id):
        return db.session.get(User, int(user_id))

    from .dashboard.routes import dashboard_bp
    app.register_blueprint(dashboard_bp)
    from .auth import auth_bp
    app.register_blueprint(auth_bp)
    from .records import records_bp
    app.register_blueprint(records_bp)

    @app.get("/healthz")
    def health_check():
        db.session.execute(text("SELECT 1"))
        return {"status": "ok"}, 200

    with app.app_context():
        db.create_all()
        price_record_columns = {column["name"] for column in inspect(db.engine).get_columns("price_record")}
        if "is_filled" not in price_record_columns:
            with db.engine.begin() as connection:
                connection.execute(text(
                    "ALTER TABLE price_record ADD COLUMN is_filled BOOLEAN NOT NULL DEFAULT 0"
                ))
        crop_columns = {column["name"] for column in inspect(db.engine).get_columns("crop")}
        photo_columns = {
            "photo_filename": "VARCHAR(255)",
            "photo_attribution": "VARCHAR(255)",
            "photo_license": "VARCHAR(100)",
            "photo_source_url": "VARCHAR(500)",
        }
        missing_photo_columns = [
            (column, column_type)
            for column, column_type in photo_columns.items()
            if column not in crop_columns
        ]
        if missing_photo_columns:
            with db.engine.begin() as connection:
                for column, column_type in missing_photo_columns:
                    connection.execute(text(
                        f"ALTER TABLE crop ADD COLUMN {column} {column_type}"
                    ))
        admin = ensure_admin_account(app.config.get("ADMIN_PASSWORD"))
        if admin is None:
            app.logger.warning(
                "Admin account is not initialized. Set ADMIN_PASSWORD in the environment."
            )
        elif admin.role != "admin" or not admin.is_active:
            app.logger.warning(
                "The existing admin account is not active with the admin role. "
                "Use the explicit admin password reset command to restore it."
            )
        for key, value in (
            ("minimum_weeks", "104"),
            # 50% is an assumed default for flagging unusual weekly price jumps.
            ("jump_threshold_pct", "50"),
            ("fill_gap_weeks", "2"),
            ("auto_retrain", "false"),
        ):
            if db.session.get(Setting, key) is None:
                db.session.add(Setting(key=key, value=value))
        if db.session.get(Setting, "default_crops_seeded") is None:
            for name_en, name_bisaya in DEFAULT_CROPS:
                if Crop.query.filter_by(name_en=name_en).first() is None:
                    db.session.add(Crop(
                        name_en=name_en,
                        name_bisaya=name_bisaya,
                        unit="PHP/kg",
                        is_active=True,
                    ))
            db.session.add(Setting(key="default_crops_seeded", value="true"))
        db.session.commit()

    return app
