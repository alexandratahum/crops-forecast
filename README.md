# Crop Price Prediction and Farmer Advisory System

This Flask and XGBoost application forecasts weekly crop prices for Lianga, Surigao del Sur and provides Bisaya farmer advisories. It supports public forecasts and an admin area for MAO staff.

## Synthetic data notice

**SYNTHETIC DATA — FOR DEMONSTRATION ONLY.** The included CSV contains five generated crop series and is not real Lianga market data. It is not imported into the market-price database or used to produce public forecasts.

The corn crop photo is by Nutrition, Food Safety & Health (University of Nebraska-Lincoln), via Wikimedia Commons, CC0: https://commons.wikimedia.org/wiki/File:Corn_on_the_cob_(sweet_corn).jpg.

The eggplant photo is by Judgefloro, photographed in Cabanatuan City, Nueva Ecija, via Wikimedia Commons, CC BY-SA 4.0: https://commons.wikimedia.org/wiki/File:296jfSolanum_melongena_Aduas_Centro_Cabanatuan_Cityfvf_10.JPG. The image was resized.

The ampalaya photo is by Judgefloro, photographed in the Philippines, via Wikimedia Commons, CC BY-SA 3.0: https://commons.wikimedia.org/wiki/File:FvfAmpalaya,GalasSR1410_07.JPG. The image was resized.

The Filipino rice-farmer photo is by Øyvind Holmstad via Wikimedia Commons, CC BY-SA 4.0: https://commons.wikimedia.org/wiki/File:A_farmer_woman_in_the_middle_of_her_rice_fields_in_Bohol_-_Philippines.jpg. The image was resized for local use.

The app does not connect to a live market-price feed. Public forecasts are shown only when a model has been trained on price records entered or uploaded with an MAO or DA source. Source names are supplied by administrators and are not independently verified by the app. Verify uploaded records with their issuing office before relying on forecasts.

## Windows setup

```powershell
cd crop-price-advisory
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
# Set SECRET_KEY and ADMIN_PASSWORD in .env before seeding.
.\.venv\Scripts\python.exe scripts\seed_db.py
.\.venv\Scripts\python.exe scripts\train_all.py
.\.venv\Scripts\python.exe run.py
```

## Mac/Linux setup

```bash
cd crop-price-advisory
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
# Set SECRET_KEY and ADMIN_PASSWORD in .env before seeding.
python scripts/seed_db.py
python scripts/train_all.py
python run.py
```

Open `http://127.0.0.1:5000`.

## Admin login

The admin username is `admin`. Set a strong `ADMIN_PASSWORD` in the environment; the app creates the account with a secure password hash when it is missing. Startup never changes an existing admin password. The login page displays credential errors, and a successful admin login opens the protected Admin Dashboard.

To deliberately reset the admin password, set `ADMIN_PASSWORD` to the new value in the environment connected to the intended database, then run:

```powershell
python scripts\seed_db.py --reset-admin-password
```

On Render, the Blueprint uses persistent SQLite at `/var/data/crop_advisory.db`. Set `ADMIN_PASSWORD` as a Render secret before deploying; the app initializes a missing admin account against that configured database without requiring a public account-creation endpoint. Only run the reset command in a trusted environment whose `DATABASE_URL` points to the production database. Changing the environment variable alone does not reset an existing password.

## Crop catalog and photos

Admins can add, edit, archive, restore, and delete crops from **Admin > Settings**. When a crop is added, the app searches Wikimedia Commons and saves a suitable real crop photo locally. It accepts attribution and share-alike Creative Commons licenses and public-domain images, and displays the artist, license, and source link. If no suitable photo is found, the crop is still saved and an administrator can upload a JPG, PNG, or WebP photo up to 4 MB from the crop editor.

Photo files are stored in `CROP_IMAGE_DIR` rather than fetched from Wikimedia on every page view. The Render Blueprint sets this to `/var/data/crop_images` on the persistent disk; keep it on persistent storage when changing the deployment configuration. Crops without linked prices, model runs, forecasts, or audit history are permanently deleted. Crops with history are archived so existing data remains intact, and can be restored later.

## Upload real MAO or DA data

Use **Admin > Price Records > CSV Upload**. The CSV must contain `crop,week_start_date,price_per_kg,source`. Dates must be Mondays, prices must be positive, and `source` must be `MAO`, `DA_Bantay_Presyo`, or `DA_Caraga`. Review the preview before saving valid rows. The template is available in the records page. Models require at least 57 weekly records per crop; forecasts remain unavailable until enough real history is loaded and training succeeds.

## Retraining

Run `python scripts/train_all.py`, or use **Admin > Models and Accuracy Report > Train / Retrain Models**. Retraining trains one XGBoost model for each active crop and 1–4-week horizon. If there are no training runs, the report displays a clearly labeled illustrative row; it is not saved, exported, or used for forecasts. Public forecasts are never substituted with synthetic demo predictions.

## Online deployment and Android app

The Flask dashboard is the mobile app's hosted backend. The dashboard and admin pages adapt to phone and desktop screen sizes. There is no root `app.py`; the application factory is `app/__init__.py` and the production WSGI entry point is `wsgi.py`. The `render.yaml` Blueprint configures a Render Python web service with Gunicorn, a `/healthz` health check, and persistent storage for SQLite and trained models. Render terminates HTTPS for the service; the generated hostname is only known after deployment.

To deploy:

1. In Render, create a **Blueprint** and connect `alexandratahum/crops-forecast` on its `main` branch. Review `render.yaml` and set a strong `ADMIN_PASSWORD` as a secret. The Blueprint generates `SECRET_KEY`, configures a persistent SQLite database at `/var/data/crop_advisory.db`, and runs the database seed hook once after the first successful deploy. Render's default web compute plan and persistent disk may incur charges.
2. Deploy and wait for the service and initial seed hook to complete. If the `admin` account is missing, application startup creates it from `ADMIN_PASSWORD`; it does not overwrite an existing password. The app seeds the five default crop choices once, but intentionally seeds no price records.
3. Open the HTTPS service URL and verify `/healthz` returns `{"status":"ok"}`.
4. Sign in, upload verified MAO/DA weekly price records, then train the XGBoost models. Forecasts need at least 57 weekly records per crop. The app has no live market-price feed: an administrator must enter or upload updated records.

If configuring a Render Web Service manually, use Root Directory `.`, Build Command `pip install -r requirements.txt`, and Start Command `gunicorn --bind 0.0.0.0:$PORT wsgi:app`. These values are also in `render.yaml`.

The Android app defaults to `https://crops-price-forecast.onrender.com`. Its URL is centralized in `mobile_app/lib/config/api_config.dart` and can be overridden at build time with `API_BASE_URL`. To build the APK for the configured backend:

```powershell
cd mobile_app
flutter clean
flutter pub get
flutter build apk --release
```

For another deployment, override the URL with `--dart-define=API_BASE_URL=https://your-deployed-host`. The app validates HTTPS/public-host configuration, allows up to 90 seconds for `/healthz` so a sleeping hosted service can wake, and offers Retry plus automatic reconnects. Never use localhost, an IP address, or a local Wi-Fi host.

The app logo is available as an SVG at `mobile_app/assets/crop_advisory_logo.svg`; Android uses the matching vector drawable as its launcher icon.

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q
```

## Limitations

- This project does not provide offline mode.
- It cannot anticipate typhoons, supply disruptions, or government price caps.
- Accuracy depends on the length and quality of historical data.
- Short histories are skipped and reported by the training script.
