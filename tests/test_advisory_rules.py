from app.advisory.rules import get_advisory
from app.advisory.messages import get_message


def test_rise():
    code, change = get_advisory(72.50, 79.80, 5.0)
    assert code == "RISE"
    assert round(change, 2) == 10.07


def test_fall():
    code, _ = get_advisory(72.50, 66.00, 5.0)
    assert code == "FALL"


def test_stable():
    code, _ = get_advisory(72.50, 73.50, 5.0)
    assert code == "STABLE"
    assert get_message(code, "bis") == "Gipaabot nga motaas ang presyo sa sunod nga semana. Mahimong mohulat una sa pagbaligya."


def test_positive_boundary():
    code, _ = get_advisory(100.0, 105.0, 5.0)
    assert code == "STABLE"


def test_negative_boundary():
    code, _ = get_advisory(100.0, 95.0, 5.0)
    assert code == "STABLE"
