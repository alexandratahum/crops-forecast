import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
INSTANCE_DIR = BASE_DIR / "instance"
INSTANCE_DIR.mkdir(parents=True, exist_ok=True)


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "development-only-change-me")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", f"sqlite:///{INSTANCE_DIR / 'crop_advisory.db'}")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")
    CROP_IMAGE_DIR = os.getenv("CROP_IMAGE_DIR", str(INSTANCE_DIR / "crop_images"))
    WTF_CSRF_ENABLED = True
    ADVISORY_THRESHOLD = float(os.getenv("ADVISORY_THRESHOLD", "5.0"))
    VOLATILITY_LIMIT = float(os.getenv("VOLATILITY_LIMIT", "0.15"))


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    ADMIN_PASSWORD = None
    WTF_CSRF_ENABLED = False
