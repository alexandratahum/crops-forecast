import csv
import io
import json
import math
import subprocess
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

from flask import current_app, flash, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user
from sqlalchemy.exc import IntegrityError

from ..auth import admin_required
from ..config import BASE_DIR
from ..models import AuditLog, Crop, ModelRun, PRICE_SOURCES, PriceRecord, Setting, db
from ..translations import RECORDS_TRANSLATIONS, TRANSLATIONS
from . import records_bp

REQUIRED_COLUMNS = {"crop", "week_start_date", "price_per_kg", "source"}
VALID_SOURCES = set(PRICE_SOURCES)
SOURCE_ALIASES = {
    "MAO": "MAO",
    "DA Bantay Presyo": "DA_Bantay_Presyo",
    "DA_Bantay_Presyo": "DA_Bantay_Presyo",
    "DA Caraga": "DA_Caraga",
    "DA_Caraga": "DA_Caraga",
}
SOURCE_LABELS = {
    "MAO": "source_mao",
    "DA_Bantay_Presyo": "source_bantay",
    "DA_Caraga": "source_caraga",
}


def current_week_start():
    today = date.today()
    return today - timedelta(days=today.weekday())


def monday_for(day):
    return day - timedelta(days=day.weekday())


def parse_week(value):
    return monday_for(datetime.strptime(value.strip(), "%Y-%m-%d").date())


def parse_price(value):
    try:
        amount = Decimal(str(value).strip())
        if not amount.is_finite() or amount <= 0 or amount != amount.quantize(Decimal("0.01")):
            raise ValueError
        price = float(amount)
    except (InvalidOperation, AttributeError, ValueError):
        raise ValueError("Price must be a positive amount with at most two decimal places.")
    if not math.isfinite(price):
        raise ValueError("Price must be finite.")
    return price


def setting_value(key, default):
    setting = db.session.get(Setting, key)
    return setting.value if setting else str(default)


def language_context():
    lang = session.get("language", "bis")
    return lang, {**TRANSLATIONS[lang], **RECORDS_TRANSLATIONS[lang]}


def audit(action, entity, entity_id=None, crop_id=None, details=""):
    db.session.add(AuditLog(
        user_id=current_user.id,
        crop_id=crop_id,
        action=action,
        entity=entity,
        entity_id=entity_id,
        details=details,
    ))


def is_synthetic_demo_csv(text):
    first_line = text.splitlines()[0] if text.splitlines() else ""
    return "SYNTHETIC DATA" in first_line.upper()


def validate_rows(rows):
    preview = []
    errors = []
    for index, row in enumerate(rows, start=2):
        row_errors = []
        try:
            week = datetime.strptime(row["week_start_date"].strip(), "%Y-%m-%d").date()
            if week > current_week_start():
                row_errors.append("future price weeks are not historical market data")
        except (KeyError, ValueError, AttributeError):
            row_errors.append("bad date")
        try:
            parse_price(row["price_per_kg"])
        except (KeyError, TypeError, ValueError):
            row_errors.append("bad price")
        source = SOURCE_ALIASES.get((row.get("source") or "").strip())
        if not (row.get("crop") or "").strip():
            row_errors.append("missing crop")
        if not source:
            row_errors.append("source must be MAO, DA_Bantay_Presyo, or DA_Caraga")
        preview.append({**row, "errors": row_errors, "row": index})
        errors.extend(row_errors)
    return preview, sorted(set(errors))


def invalidate_crop_models(crop_ids):
    for crop_id in set(crop_ids):
        ModelRun.query.filter_by(crop_id=crop_id).delete(synchronize_session=False)


def detect_missing_weeks(records, start_date=None, end_date=None):
    recorded = {record.week_start_date for record in records}
    if not recorded and (start_date is None or end_date is None):
        return []
    start = monday_for(start_date or min(recorded))
    end = monday_for(end_date or max(recorded))
    missing = []
    week = start
    while week <= end:
        if week not in recorded:
            missing.append(week)
        week += timedelta(weeks=1)
    return missing


def flagged_record_ids(records, jump_threshold_pct):
    flags = {}
    ordered = sorted(records, key=lambda record: record.week_start_date)
    for index, record in enumerate(ordered):
        record_flags = []
        prior = ordered[index - 1] if index else None
        if prior and (record.week_start_date - prior.week_start_date).days > 7:
            record_flags.append("missing")
        if not math.isfinite(record.price_per_kg) or record.price_per_kg <= 0:
            record_flags.append("unusual")
        elif not record.is_filled and index and not ordered[index - 1].is_filled:
            previous = ordered[index - 1]
            if (record.week_start_date - previous.week_start_date).days == 7:
                change_pct = (
                    float("inf") if not math.isfinite(previous.price_per_kg) or previous.price_per_kg <= 0
                    else abs((record.price_per_kg - previous.price_per_kg) / previous.price_per_kg) * 100
                )
                if change_pct > jump_threshold_pct:
                    record_flags.append("unusual")
        if record_flags:
            flags[record.id] = record_flags
    return flags


def crop_quality(crops, records_by_crop, minimum_weeks, jump_threshold, max_fill_gap, t):
    summaries = []
    all_flags = {}
    for crop in crops:
        records = records_by_crop.get(crop.id, [])
        flags = flagged_record_ids(records, jump_threshold)
        all_flags.update(flags)
        originals = [record for record in records if not record.is_filled]
        missing = detect_missing_weeks(records)
        has_long_gap = False
        weeks = sorted({record.week_start_date for record in records})
        for earlier, later in zip(weeks, weeks[1:]):
            absent = (later - earlier).days // 7 - 1
            if absent > max_fill_gap:
                has_long_gap = True
        flagged_count = sum("unusual" in row_flags for row_flags in flags.values())
        duplicate_count = AuditLog.query.filter_by(
            crop_id=crop.id, action="duplicate_blocked", entity="price_record"
        ).count()
        if flagged_count or has_long_gap:
            status, badge_class = t["needs_cleaning"], "needs-cleaning"
        elif len(originals) < minimum_weeks:
            status, badge_class = t["too_short"], "too-short"
        else:
            status, badge_class = t["enough_data"], "enough-data"
        summaries.append({
            "crop": crop,
            "records": records,
            "original_count": len(originals),
            "first_week": min((record.week_start_date for record in records), default=None),
            "last_week": max((record.week_start_date for record in records), default=None),
            "missing": missing,
            "duplicate_count": duplicate_count,
            "flagged_count": flagged_count,
            "status": status,
            "badge_class": badge_class,
            "minimum_weeks": minimum_weeks,
            "progress": f"{len(originals)} of {minimum_weeks}",
        })
    return summaries, all_flags


def prepare_upload_preview(rows):
    preview = []
    seen = set()
    for index, raw in enumerate(rows, start=2):
        row = {str(key): str(value or "").strip() for key, value in raw.items() if key}
        errors = []
        crop = Crop.query.filter(
            (Crop.name_en == row.get("crop", "")) | (Crop.name_bisaya == row.get("crop", ""))
        ).first()
        if not crop:
            errors.append("unknown_crop")
        normalized_week = None
        try:
            normalized_week = parse_week(row["week_start_date"])
            if normalized_week > current_week_start():
                errors.append("future_week")
        except (KeyError, ValueError):
            errors.append("bad_date")
        try:
            parse_price(row.get("price_per_kg", ""))
        except (TypeError, ValueError):
            price = None
            errors.append("bad_price")
        source = SOURCE_ALIASES.get(row.get("source", ""))
        if not source or source not in VALID_SOURCES:
            errors.append("unknown_source")
        if crop and normalized_week:
            key = (crop.id, normalized_week)
            if key in seen or PriceRecord.query.filter_by(
                crop_id=crop.id, week_start_date=normalized_week
            ).first():
                errors.append("duplicate_week")
            seen.add(key)
        preview.append({
            "row": index,
            "crop": row.get("crop", ""),
            "crop_id": crop.id if crop else None,
            "week_start_date": normalized_week.isoformat() if normalized_week else row.get("week_start_date", ""),
            "price_per_kg": row.get("price_per_kg", ""),
            "source": source or row.get("source", ""),
            "errors": errors,
            "valid": not errors,
        })
    return preview


def notify_data_changed():
    if setting_value("auto_retrain", "false").lower() == "true":
        result = subprocess.run(
            [sys.executable, str(BASE_DIR / "scripts" / "train_all.py")],
            cwd=str(BASE_DIR), capture_output=True, text=True, check=False,
        )
        if result.returncode:
            current_app.logger.error("Automatic model retraining failed: %s", result.stderr)
            flash("Data saved, but model retraining failed. Check the server logs.", "error")
        else:
            flash("Data saved and models retrained.", "success")
    else:
        flash("retrain_reminder", "retrain")


@records_bp.route("")
@admin_required
def index():
    lang, t = language_context()
    crops = Crop.query.filter_by(is_active=True).order_by(Crop.id).all()
    all_records = PriceRecord.query.join(Crop).order_by(
        PriceRecord.crop_id, PriceRecord.week_start_date
    ).all()
    records_by_crop = {crop.id: [] for crop in crops}
    for record in all_records:
        records_by_crop.setdefault(record.crop_id, []).append(record)

    try:
        minimum_weeks = max(1, int(setting_value("minimum_weeks", "104")))
        jump_threshold = max(0.0, float(setting_value("jump_threshold_pct", "50")))
        max_fill_gap = max(0, int(setting_value("fill_gap_weeks", "2")))
    except ValueError:
        minimum_weeks, jump_threshold, max_fill_gap = 104, 50.0, 2
    summaries, flags = crop_quality(
        crops, records_by_crop, minimum_weeks, jump_threshold, max_fill_gap, t
    )

    crop_id = request.args.get("crop", type=int)
    search = request.args.get("search", "").strip().casefold()
    selected_filter = request.args.get("view", "all")
    records = all_records
    if crop_id:
        records = [record for record in records if record.crop_id == crop_id]
    if search:
        records = [
            record for record in records
            if search in record.crop.name_en.casefold() or search in record.crop.name_bisaya.casefold()
        ]
    if selected_filter == "flagged":
        records = [record for record in records if flags.get(record.id)]
    elif selected_filter == "missing":
        records = [record for record in records if "missing" in flags.get(record.id, [])]
    elif selected_filter == "filled":
        records = [record for record in records if record.is_filled]
    records.reverse()

    row_items = []
    for record in records:
        row_items.append({
            "record": record,
            "flags": flags.get(record.id, []),
            "source_label": (
                t["filled_gap"] if record.is_filled
                else t.get(SOURCE_LABELS.get(record.source, ""), record.source)
            ),
        })

    week_value = request.args.get("week", current_week_start().isoformat())
    try:
        add_week = parse_week(week_value).isoformat()
    except ValueError:
        add_week = current_week_start().isoformat()
    add_crop_id = request.args.get("add_crop", type=int) or crop_id
    edit_id = request.args.get("edit", type=int)
    duplicate_record = db.session.get(PriceRecord, edit_id) if edit_id else None
    return render_template(
        "records.html", crops=crops, records=row_items, summaries=summaries, t=t, lang=lang,
        selected_crop_id=add_crop_id, selected_filter_crop_id=crop_id,
        selected_filter=selected_filter, add_week=add_week,
        duplicate_record=duplicate_record, selected_record_id=edit_id,
    )


@records_bp.route("/add", methods=["POST"])
@admin_required
def add():
    lang, t = language_context()
    try:
        crop_id = int(request.form["crop_id"])
        week = parse_week(request.form["week_start_date"])
    except (KeyError, TypeError, ValueError):
        flash(t["invalid_week"], "error")
        return redirect(url_for("records.index"))
    crop = db.session.get(Crop, crop_id)
    if not crop or not crop.is_active:
        flash(t["invalid_crop"], "error")
        return redirect(url_for("records.index"))
    try:
        price = parse_price(request.form["price_per_kg"])
        source = request.form["source"]
    except (KeyError, TypeError, ValueError):
        flash(t["invalid_price"], "error")
        return redirect(url_for("records.index"))
    if source not in VALID_SOURCES:
        flash(t["invalid_source"], "error")
        return redirect(url_for("records.index"))
    existing = PriceRecord.query.filter_by(crop_id=crop_id, week_start_date=week).first()
    if existing:
        audit("duplicate_blocked", "price_record", existing.id, crop_id, week.isoformat())
        db.session.commit()
        flash("duplicate_record", "duplicate")
        return redirect(url_for("records.index", edit=existing.id, crop=crop_id))
    record = PriceRecord(
        crop_id=crop_id, week_start_date=week, price_per_kg=price,
        source=source, entered_by=current_user.id, is_filled=False,
    )
    db.session.add(record)
    try:
        db.session.flush()
        audit("add", "price_record", record.id, crop_id, f"{week.isoformat()} {price:.2f} {source}")
        invalidate_crop_models([crop_id])
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = PriceRecord.query.filter_by(crop_id=crop_id, week_start_date=week).first()
        if not existing:
            raise
        audit("duplicate_blocked", "price_record", existing.id, crop_id, week.isoformat())
        db.session.commit()
        flash("duplicate_record", "duplicate")
        return redirect(url_for("records.index", edit=existing.id, crop=crop_id))
    notify_data_changed()
    return redirect(url_for("records.index", crop=crop_id))


@records_bp.route("/<int:record_id>/edit", methods=["POST"])
@admin_required
def edit(record_id):
    lang, t = language_context()
    record = db.session.get(PriceRecord, record_id)
    if not record:
        return redirect(url_for("records.index"))
    try:
        week = parse_week(request.form["week_start_date"])
    except (KeyError, TypeError, ValueError):
        flash(t["invalid_week"], "error")
        return redirect(url_for("records.index", edit=record_id))
    try:
        price = parse_price(request.form["price_per_kg"])
        source = request.form["source"]
    except (KeyError, TypeError, ValueError):
        flash(t["invalid_price"], "error")
        return redirect(url_for("records.index", edit=record_id))
    if source not in VALID_SOURCES:
        flash(t["invalid_source"], "error")
        return redirect(url_for("records.index", edit=record_id))
    existing = PriceRecord.query.filter(
        PriceRecord.crop_id == record.crop_id,
        PriceRecord.week_start_date == week,
        PriceRecord.id != record.id,
    ).first()
    if existing:
        audit("duplicate_blocked", "price_record", existing.id, record.crop_id, week.isoformat())
        db.session.commit()
        flash("duplicate_record", "duplicate")
        return redirect(url_for("records.index", edit=existing.id, crop=record.crop_id))
    record.week_start_date = week
    record.price_per_kg = price
    record.source = source
    record.is_filled = False
    audit("edit", "price_record", record.id, record.crop_id, f"{week.isoformat()} {price:.2f} {source}")
    invalidate_crop_models([record.crop_id])
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = PriceRecord.query.filter(
            PriceRecord.crop_id == record.crop_id, PriceRecord.week_start_date == week,
            PriceRecord.id != record_id,
        ).first()
        if not existing:
            raise
        audit("duplicate_blocked", "price_record", existing.id, record.crop_id, week.isoformat())
        db.session.commit()
        flash("duplicate_record", "duplicate")
        return redirect(url_for("records.index", edit=existing.id, crop=record.crop_id))
    notify_data_changed()
    return redirect(url_for("records.index", crop=record.crop_id))


@records_bp.route("/<int:record_id>/delete", methods=["POST"])
@admin_required
def delete(record_id):
    record = db.session.get(PriceRecord, record_id)
    if record:
        crop_id = record.crop_id
        audit("delete", "price_record", record.id, crop_id, record.week_start_date.isoformat())
        invalidate_crop_models([crop_id])
        db.session.delete(record)
        db.session.commit()
        notify_data_changed()
    return redirect(url_for("records.index"))


@records_bp.route("/fill/<int:crop_id>", methods=["POST"])
@admin_required
def fill_gaps(crop_id):
    lang, t = language_context()
    crop = db.session.get(Crop, crop_id)
    if not crop:
        return redirect(url_for("records.index"))
    maximum_gap = int(setting_value("fill_gap_weeks", "2"))
    records = PriceRecord.query.filter_by(crop_id=crop_id).order_by(PriceRecord.week_start_date).all()
    filled = 0
    for earlier, later in zip(records, records[1:]):
        gap = (later.week_start_date - earlier.week_start_date).days // 7 - 1
        if (
            gap <= 0 or gap > maximum_gap
            or not math.isfinite(earlier.price_per_kg) or earlier.price_per_kg <= 0
            or not math.isfinite(later.price_per_kg) or later.price_per_kg <= 0
        ):
            continue
        for offset in range(1, gap + 1):
            week = earlier.week_start_date + timedelta(weeks=offset)
            if PriceRecord.query.filter_by(crop_id=crop_id, week_start_date=week).first():
                continue
            ratio = offset / (gap + 1)
            price = earlier.price_per_kg + (later.price_per_kg - earlier.price_per_kg) * ratio
            record = PriceRecord(
                crop_id=crop_id, week_start_date=week, price_per_kg=round(price, 2),
                source="FILLED_GAP", entered_by=current_user.id, is_filled=True,
            )
            db.session.add(record)
            db.session.flush()
            audit("fill_gap", "price_record", record.id, crop_id, week.isoformat())
            filled += 1
    audit("fill_gaps", "crop", crop_id, crop_id, f"filled={filled}")
    if filled:
        invalidate_crop_models([crop_id])
        db.session.commit()
        flash(f"{t['filled_count']}: {filled}", "success")
        notify_data_changed()
    else:
        db.session.commit()
        flash(t["no_gaps_filled"], "info")
    return redirect(url_for("records.index", crop=crop_id))


@records_bp.route("/upload", methods=["GET", "POST"])
@admin_required
def upload():
    lang, t = language_context()
    errors = []
    preview = []
    if request.method == "POST" and request.form.get("confirm") == "save":
        try:
            submitted_rows = json.loads(request.form.get("preview_data", "[]"))
            if not isinstance(submitted_rows, list) or any(
                not isinstance(row, dict) for row in submitted_rows
            ):
                raise ValueError("preview must be a list")
            preview = prepare_upload_preview(submitted_rows)
        except (TypeError, ValueError, json.JSONDecodeError):
            errors = [t["invalid_preview"]]
            preview = []
        if errors:
            crops = Crop.query.filter_by(is_active=True).order_by(Crop.id).all()
            return render_template(
                "upload.html", preview=preview, errors=errors, preview_data="[]",
                crops=crops, t=t, lang=lang,
            )
        saved = 0
        crop_ids = set()
        for row in preview:
            if not row["valid"]:
                if "duplicate_week" in row["errors"]:
                    audit(
                        "duplicate_blocked", "price_record", None, row["crop_id"],
                        f"CSV row={row['row']} week={row['week_start_date']}",
                    )
                continue
            try:
                with db.session.begin_nested():
                    record = PriceRecord(
                        crop_id=row["crop_id"], week_start_date=date.fromisoformat(row["week_start_date"]),
                        price_per_kg=parse_price(row["price_per_kg"]), source=row["source"],
                        entered_by=current_user.id, is_filled=False,
                    )
                    db.session.add(record)
                    db.session.flush()
                    audit("upload_add", "price_record", record.id, record.crop_id,
                          f"row={row['row']} week={row['week_start_date']}")
                    db.session.flush()
                crop_ids.add(record.crop_id)
                saved += 1
            except IntegrityError:
                existing = PriceRecord.query.filter_by(
                    crop_id=row["crop_id"],
                    week_start_date=date.fromisoformat(row["week_start_date"]),
                ).first()
                if not existing:
                    raise
                audit("duplicate_blocked", "price_record", existing.id, existing.crop_id,
                      row["week_start_date"])
        invalidate_crop_models(crop_ids)
        skipped = len(preview) - saved
        audit("upload", "csv_upload", None, None, f"saved={saved} skipped={skipped}")
        db.session.commit()
        flash(f"{t['saved_skipped']}: {saved}; {t['skipped']}: {skipped}.", "success")
        if saved:
            notify_data_changed()
        return redirect(url_for("records.index"))
    if request.method == "POST":
        uploaded = request.files.get("file")
        if not uploaded or not uploaded.filename:
            errors = [t["choose_csv"]]
        else:
            audit("upload_preview", "csv_upload", details="CSV preview submitted")
            db.session.commit()
            try:
                text = uploaded.stream.read().decode("utf-8-sig")
            except UnicodeDecodeError:
                text = ""
                errors = [t["utf8_required"]]
            if not errors and is_synthetic_demo_csv(text):
                errors = [t["synthetic_upload"]]
            if not errors:
                text = "\n".join(line for line in text.splitlines() if not line.startswith("#"))
                reader = csv.DictReader(io.StringIO(text))
                missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
                if missing:
                    errors = [f"{t['missing_columns']}: {', '.join(sorted(missing))}"]
                else:
                    preview = prepare_upload_preview(reader)
    crops = Crop.query.filter_by(is_active=True).order_by(Crop.id).all()
    preview_data = json.dumps([
        {key: value for key, value in row.items() if key not in {"errors", "valid", "row"}}
        for row in preview
    ])
    return render_template(
        "upload.html", preview=preview, errors=errors, preview_data=preview_data,
        crops=crops, t=t, lang=lang,
    )


@records_bp.route("/template")
@admin_required
def template():
    crops = Crop.query.filter_by(is_active=True).order_by(Crop.id).all()
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["crop", "week_start_date", "price_per_kg", "source"])
    monday = current_week_start()
    for index, crop in enumerate(crops[:2]):
        week = monday - timedelta(weeks=index + 1)
        writer.writerow([crop.name_en, week.isoformat(), "1.00", "MAO"])
    if len(crops) == 1:
        writer.writerow([crops[0].name_en, (monday - timedelta(weeks=2)).isoformat(), "1.00", "MAO"])
    elif not crops:
        writer.writerow(["replace-with-crop-name", (monday - timedelta(weeks=1)).isoformat(), "1.00", "MAO"])
        writer.writerow(["replace-with-crop-name", (monday - timedelta(weeks=2)).isoformat(), "1.00", "MAO"])
    output.seek(0)
    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8")), as_attachment=True,
        download_name="price_record_template.csv", mimetype="text/csv",
    )
