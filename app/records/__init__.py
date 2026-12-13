from flask import Blueprint

records_bp = Blueprint("records", __name__, url_prefix="/admin/records")

from . import routes
