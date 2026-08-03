from collections.abc import Hashable


def min_max_scale[K: Hashable](values: dict[K, float], invert: bool = False) -> dict[K, float]:
    """Rescale `values` to 0-1, where 1.0 always means "better" per this
    project's score convention (see docs/schema.md).

    `invert=True` for raw metrics where a *lower* value is better (e.g. crime
    complaint counts, where fewer complaints should score closer to 1.0).

    Edge cases, handled explicitly rather than left to divide-by-zero:
    - Empty input -> empty output.
    - All values equal (including a single-item input) -> every key maps to
      0.5. There's no basis to call any of them better or worse than the
      others, so this is a neutral "can't differentiate" score rather than
      overclaiming best (1.0) or worst (0.0).
    """
    if not values:
        return {}

    lo = min(values.values())
    hi = max(values.values())

    if lo == hi:
        return dict.fromkeys(values, 0.5)

    scaled = {key: (value - lo) / (hi - lo) for key, value in values.items()}
    if invert:
        scaled = {key: 1.0 - value for key, value in scaled.items()}
    return scaled
