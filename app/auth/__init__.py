from functools import wraps
from flask import Blueprint, redirect, url_for
from flask_login import current_user

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for("auth.login"))
        if getattr(current_user, "role", None) != "admin":
            return redirect(url_for("dashboard.index"))
        return view(*args, **kwargs)
    return wrapped


from . import routes
