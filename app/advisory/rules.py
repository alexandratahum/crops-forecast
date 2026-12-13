def get_advisory(p_now, p_h, threshold_pct=5.0):
    if p_now <= 0:
        raise ValueError("P_now must be greater than zero")
    change_pct = ((p_h - p_now) / p_now) * 100
    if change_pct > threshold_pct:
        code = "RISE"
    elif change_pct < -threshold_pct:
        code = "FALL"
    else:
        code = "STABLE"
    return code, change_pct


def is_volatile(last_four_prices, limit=0.15):
    if not last_four_prices:
        return False
    mean = sum(last_four_prices) / len(last_four_prices)
    if mean == 0:
        return False
    variance = sum((value - mean) ** 2 for value in last_four_prices) / len(last_four_prices)
    return (variance ** 0.5) / mean > limit
