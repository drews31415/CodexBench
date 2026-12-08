import pytest

from temperature import convert_temperature


def test_unit_names_are_case_insensitive():
    assert convert_temperature(100, "cElSiUs", "fahrenheit") == pytest.approx(212)
    assert convert_temperature(32, "f", "kELVin") == pytest.approx(273.15)


def test_canonical_units_keep_existing_conversions():
    assert convert_temperature(0, "C", "F") == pytest.approx(32)
    assert convert_temperature(273.15, "K", "C") == pytest.approx(0)
