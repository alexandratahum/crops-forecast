from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from .models import User, db


def ensure_admin_account(password: str | None) -> User | None:
    admin = User.query.filter_by(username="admin").first()
    if admin is not None or not password:
        return admin

    admin = User(
        username="admin",
        password_hash=generate_password_hash(password),
        full_name="MAO Administrator",
        role="admin",
        is_active=True,
    )
    db.session.add(admin)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        admin = User.query.filter_by(username="admin").first()
        if admin is None:
            raise
    return admin


def reset_admin_password(password: str) -> User:
    if not password:
        raise ValueError("An admin password is required.")

    admin = User.query.filter_by(username="admin").first()
    if admin is None:
        admin = User(
            username="admin",
            password_hash=generate_password_hash(password),
            full_name="MAO Administrator",
            role="admin",
            is_active=True,
        )
        db.session.add(admin)
    else:
        admin.password_hash = generate_password_hash(password)
        admin.role = "admin"
        admin.is_active = True

    db.session.commit()
    return admin
