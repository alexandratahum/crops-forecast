from app.prediction.demo import load_demo_series


def test_demo_series_is_loaded_as_a_continuous_weekly_series():
    frame = load_demo_series("Tomato")
    assert len(frame) == 156
    assert frame["week_start_date"].iloc[0].strftime("%Y-%m-%d") == "2024-01-01"
    assert frame["week_start_date"].iloc[-1].strftime("%Y-%m-%d") == "2026-12-21"
    assert frame["price_per_kg"].gt(0).all()
    assert frame["week_start_date"].diff().dropna().dt.days.eq(7).all()


def test_corn_demo_series_is_available():
    frame = load_demo_series("Corn")
    assert len(frame) == 156
    assert frame["price_per_kg"].gt(0).all()
