from pathlib import Path
from typing import Any

import yaml

from app.services.scoring import _RULE_EVALUATORS

WISHLIST_YAML_PATH = Path(__file__).parent.parent / "db" / "seed" / "wishlist.yaml"


def _load_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = yaml.safe_load(WISHLIST_YAML_PATH.read_text(encoding="utf-8"))
    return rows


def test_wishlist_seed_parses_with_required_fields() -> None:
    rows = _load_rows()

    assert rows
    for row in rows:
        assert isinstance(row["label"], str) and row["label"]
        assert isinstance(row["weight"], int | float)
        assert isinstance(row["rule"], dict) and row["rule"]


def test_wishlist_seed_rule_keys_are_all_recognized() -> None:
    # An unrecognized rule key is silently skipped (not an error) by
    # compute_wishlist_match_score -- a typo here would quietly never match
    # anything instead of failing loudly, so this is the check that catches it.
    rows = _load_rows()
    unrecognized = {key for row in rows for key in row["rule"] if key not in _RULE_EVALUATORS}
    assert unrecognized == set()


def test_wishlist_seed_max_commute_minutes_to_hub_has_expected_value_shape() -> None:
    rows = _load_rows()
    commute_rows = [row for row in rows if "max_commute_minutes_to_hub" in row["rule"]]

    assert commute_rows
    for row in commute_rows:
        value = row["rule"]["max_commute_minutes_to_hub"]
        assert set(value.keys()) == {"hub_name", "minutes"}
        assert isinstance(value["hub_name"], str)
        assert isinstance(value["minutes"], int | float)
