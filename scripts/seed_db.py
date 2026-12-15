import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import create_app
from app.admin_accounts import ensure_admin_account, reset_admin_password
from app.models import db, User, Setting


def seed(*, reset_password: bool = False) -> None:
    app = create_app()
    with app.app_context():
        admin_password = app.config.get("ADMIN_PASSWORD")
        if reset_password:
            if not admin_password:
                raise RuntimeError(
                    "Set ADMIN_PASSWORD before explicitly resetting the admin password."
                )
            reset_admin_password(admin_password)
        else:
            admin = ensure_admin_account(admin_password)
            if admin is None:
                raise RuntimeError(
                    "Set ADMIN_PASSWORD before creating the initial admin account."
                )
            if admin.role != "admin" or not admin.is_active:
                raise RuntimeError(
                    "The existing admin account is not active with the admin role. "
                    "Use --reset-admin-password to restore it."
                )

        for key, value in (("advisory_threshold_pct", "5.0"), ("volatility_limit", "0.15")):
            if not Setting.query.filter_by(key=key).first():
                db.session.add(Setting(key=key, value=value))

        db.session.commit()
        print("Seed complete. No sample prices are loaded into the forecasting database.")
        print("Initial admin username: admin")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed crop advisory defaults and admin account.")
    parser.add_argument(
        "--reset-admin-password",
        action="store_true",
        help="Explicitly replace the existing admin password with ADMIN_PASSWORD.",
    )
    arguments = parser.parse_args()
    seed(reset_password=arguments.reset_admin_password)
