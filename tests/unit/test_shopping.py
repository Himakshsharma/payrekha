"""The shopping list in the user's words, against the names on a shop's bill."""

import pytest

from core.shopping import parse, split, unwanted

RICE, GHEE, MILK = "Sona Masoori rice, 5 kg", "Cow ghee, 500 ml", "Milk, 1 L"


@pytest.mark.parametrize(("entry", "quantity"), [
    ("rice", 1), ("2 ghee", 2), ("3 x milk", 3), ("ghee x2", 2), ("5 kg rice", 1), ("0 rice", 1)])
def test_a_number_is_a_count_unless_it_is_a_size(entry, quantity):
    assert parse(entry).quantity == quantity


def test_split_what_a_person_types():
    assert split("rice, 2 ghee and milk\nchawal aur dal, , rice") == [
        "rice", "2 ghee", "milk", "chawal", "dal"]
    assert split("  , ;") == []


@pytest.mark.parametrize(("entries", "name"), [
    (("rice",), RICE), (("RICE",), RICE), (("5 kg rice",), RICE), (("1 l milk",), MILK),
    (("doodh",), MILK), (("tomato",), "Tomatoes, 1 kg"), (("mangoes",), "Alphonso mangoes, 12"),
    (("chawal", "ghee"), GHEE)])
def test_on_the_list(entries, name):
    assert unwanted(entries, (), ((name, 1),)) == []


@pytest.mark.parametrize(("entries", "name"), [
    (("rice",), GHEE), (("basmati rice",), RICE), (("10 kg rice",), RICE),
    (("rice",), "Price tag printer")])
def test_not_on_the_list(entries, name):
    assert unwanted(entries, (), ((name, 1),)) == [name]


def test_earlier_purchases_count():
    assert unwanted(("2 ghee",), ((GHEE, 1),), ((GHEE, 1),)) == []
    assert unwanted(("2 ghee",), ((GHEE, 2), (RICE, 1)), ((GHEE, 1),)) == [f"3 × {GHEE}"]
    assert unwanted(("ghee",), (), ((GHEE, 1), (GHEE, 1))) == [f"2 × {GHEE}"]
