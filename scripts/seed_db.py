import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app
from app.models import db, User, Setting
from werkzeug.security import generate_password_hash


def seed():
    app = create_app()
    with app.app_context():
        admin = User.query.filter_by(username="admin").first()
        if not admin:
            admin_password = os.getenv("ADMIN_PASSWORD")
            if not admin_password:
                raise RuntimeError(
                    "Set ADMIN_PASSWORD before creating the initial admin account."
                )
            admin = User(
                username="admin",
                password_hash=generate_password_hash(admin_password),
                full_name="MAO Administrator",
                role="admin",
                is_active=True,
            )
            db.session.add(admin)

        for key, value in (("advisory_threshold_pct", "5.0"), ("volatility_limit", "0.15")):
            if not Setting.query.filter_by(key=key).first():
                db.session.add(Setting(key=key, value=value))

        db.session.commit()
        print("Seed complete. No sample prices are loaded into the forecasting database.")
        print("Initial admin username: admin")


if __name__ == "__main__":
    seed()
