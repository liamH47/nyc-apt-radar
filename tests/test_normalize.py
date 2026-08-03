from app.services.normalize import min_max_scale


def test_min_max_scale_empty_input_returns_empty() -> None:
    assert min_max_scale({}) == {}


def test_min_max_scale_maps_extremes_to_zero_and_one() -> None:
    result = min_max_scale({"a": 10.0, "b": 20.0, "c": 30.0})
    assert result["a"] == 0.0
    assert result["c"] == 1.0
    assert result["b"] == 0.5


def test_min_max_scale_all_equal_returns_neutral_half() -> None:
    result = min_max_scale({"a": 5.0, "b": 5.0, "c": 5.0})
    assert result == {"a": 0.5, "b": 0.5, "c": 0.5}


def test_min_max_scale_single_item_returns_neutral_half() -> None:
    assert min_max_scale({"only": 42.0}) == {"only": 0.5}


def test_min_max_scale_invert_flips_which_extreme_wins() -> None:
    # Lower raw value (fewer complaints) should score closer to 1.0 when inverted.
    result = min_max_scale({"quiet": 2.0, "loud": 100.0}, invert=True)
    assert result["quiet"] == 1.0
    assert result["loud"] == 0.0


def test_min_max_scale_invert_all_equal_still_neutral() -> None:
    result = min_max_scale({"a": 5.0, "b": 5.0}, invert=True)
    assert result == {"a": 0.5, "b": 0.5}
