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
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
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
pip install -r requirements.txt
cp .env.example .env
# Set SECRET_KEY and ADMIN_PASSWORD in .env before seeding.
python scripts/seed_db.py
python scripts/train_all.py
python run.py
```

Open `http://127.0.0.1:5000`.

## Admin login

The initial admin username is `admin`. Set a strong `ADMIN_PASSWORD` in the environment before running `scripts/seed_db.py`; no default password is installed.

## Upload real MAO or DA data

Use **Admin > Price Records > CSV Upload**. The CSV must contain `crop,week_start_date,price_per_kg,source`. Dates must be Mondays, prices must be positive, and `source` must be `MAO`, `DA_Bantay_Presyo`, or `DA_Caraga`. Review the preview before saving valid rows. The template is available in the records page. Models require at least 57 weekly records per crop; forecasts remain unavailable until enough real history is loaded and training succeeds.

## Retraining

Run `python scripts/train_all.py`, or use **Admin > Models and Accuracy Report > Train / Retrain Models**. Retraining trains one XGBoost model for each active crop and 1–4-week horizon. Public forecasts are never substituted with synthetic demo predictions.

## Online deployment and Android app

The Flask dashboard is the mobile app's hosted backend. Deploy this project to a Python host that supports a persistent volume and HTTPS, then configure:

- `SECRET_KEY`: a long, random secret value.
- `ADMIN_PASSWORD`: a strong password used when you first run `python scripts/seed_db.py`.
- `DATABASE_URL`: a persistent SQLAlchemy database URL. For a persistent-volume SQLite setup, an example is `sqlite:////var/data/crop_advisory.db`.
- `MODEL_DIR`: a persistent directory for trained model files, for example `/var/data/ml_models`.

The included `Procfile` starts the app with Gunicorn through `wsgi.py`. Mount persistent storage for both the database and model directory; ephemeral filesystems can lose price history and trained XGBoost models on redeploy. Run the seed command once after configuring the environment, log in, upload verified MAO/DA weekly price records, and train the XGBoost models. Each forecast needs at least 57 weekly records for its crop. The application does not currently have a live market-price feed: updated prices must be entered or uploaded by an administrator.

After deployment, use the provider's HTTPS hostname as the app's fixed base URL. Build the Android app with that URL embedded (replace the placeholder with your deployed hostname):

```powershell
cd mobile_app
flutter pub get
flutter build apk --release --dart-define="CROP_ADVISORY_API_BASE_URL=https://<YOUR_DEPLOYED_HOSTNAME>"
```

The mobile app checks `/healthz`, loads the dashboard automatically, and retries after connectivity returns or every 15 seconds while unavailable. It does not show a server-address form. Do not use a local, localhost, or HTTP URL.

The app logo is available as an SVG at `mobile_app/assets/crop_advisory_logo.svg`; Android uses the matching vector drawable as its launcher icon.

## Tests

```bash
pytest -q
```

## Limitations

- This project does not provide offline mode.
- It cannot anticipate typhoons, supply disruptions, or government price caps.
- Accuracy depends on the length and quality of historical data.
- Short histories are skipped and reported by the training script.
