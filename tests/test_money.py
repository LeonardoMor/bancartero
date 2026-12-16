import re

import pytest

from bancartero.money import NUMBER, canonical, compact


@pytest.mark.parametrize(
    "value",
    [
        "1234567.89",
        "1,234,567.89",
        "1.234.567,89",
        "1234567,89",
        "1 234 567.89",
        "1 234 567,89",
        "1\xa0234\xa0567,89",
        "1\u202f234\u202f567.89",
    ],
)
def test_formats(value: str) -> None:
    assert re.fullmatch(NUMBER, value)
    assert canonical(value) == "1234567.89"
    assert compact("  CRC\n" + value + "   XYZ ") == f"CRC {value} XYZ"


def test_whole_and_fraction() -> None:
    assert canonical("1 000") == canonical("1000") == "1000.00"
    assert canonical("0,1") == "0.10"
    assert canonical("1,000", grouping=",") == canonical("1.000", grouping=".") == "1000.00"
    assert canonical("1.000.000") == "1000000.00"
    assert canonical("9" * 15) == "9" * 15 + ".00"
    with pytest.raises(ValueError):
        canonical("1.000", grouping=",")
    with pytest.raises(ValueError):
        canonical("1234", limit=3)


@pytest.mark.parametrize(
    "value",
    [
        "",
        "0",
        "0.0",
        "0,00",
        "01",
        "0,001",
        "1.000",
        "1,000",
        "1  000",
        "1\t000",
        "1\n000",
        "1 234,567.00",
        "1,234,56",
        "12.3456",
        "1 23",
        "1,00.00",
        "+1",
        "-1",
        "₡1",
        "１",
        "1.",
        ".50",
        "1e3",
        "9" * 16,
    ],
)
def test_invalid(value: str) -> None:
    with pytest.raises(ValueError):
        canonical(value)
