"""Pure scoring functions — no ORM imports, no I/O. Every function here takes
its inputs as explicit plain dataclasses and returns a ScoreResult; weights
and preference criteria are always passed in, never read from a hardcoded
global. That's deliberate: it's what keeps this trivially unit-testable now,
and it's the seam a future multi-user site would hang a per-user preference
profile off of, without any of this module changing.

Score convention (applies to every *_score field everywhere in this project,
see docs/schema.md): 0-1, where 1.0 always means "better" — e.g. noise_score
means quietness, not raw noise level.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

BedroomType = Literal["studio", "1br", "2br", "3br", "4br", "5br", "6br_plus"]


@dataclass(frozen=True)
class ListingFacts:
    listing_id: str
    neighborhood_id: int | None
    bedroom_type: BedroomType | None
    price_cents: int | None
    sqft: int | None
    bedrooms: float | None
    bathrooms: float | None
    amenities: frozenset[str] = field(default_factory=frozenset)
    lat: float | None = None
    lon: float | None = None


@dataclass(frozen=True)
class NeighborhoodFactors:
    neighborhood_id: int
    walkability_score: float | None = None
    transit_connectivity_score: float | None = None
    transit_proximity_score: float | None = None
    safety_score: float | None = None
    noise_score: float | None = None
    parking_ease_score: float | None = None
    tree_canopy_score: float | None = None
    grocery_access_score: float | None = None


@dataclass(frozen=True)
class RentBenchmark:
    neighborhood_id: int
    bedroom_type: BedroomType
    median_rent_cents: int | None
    average_rent_cents: int | None
    source: str


@dataclass(frozen=True)
class CommuteInfo:
    job_hub_name: str
    commute_minutes: float | None
    transit_score: float | None  # 0-1, gtfs_proxy method


@dataclass(frozen=True)
class WishlistCriterionFacts:
    label: str
    weight: float
    rule: dict[str, Any]
    active: bool = True


@dataclass(frozen=True)
class ScoreWeights:
    """Per-factor weights for compute_neighborhood_composite_score — the
    multi-user "seam": always passed explicitly, never a global."""

    walkability: float = 1.0
    transit_connectivity: float = 1.0
    transit_proximity: float = 1.0
    safety: float = 1.0
    noise: float = 0.5
    parking_ease: float = 1.0
    tree_canopy: float = 0.25
    grocery_access: float = 0.5
    commute: dict[str, float] = field(default_factory=dict)  # hub_name -> weight, default 1.0


@dataclass(frozen=True)
class CompositeWeights:
    value: float = 1.0
    neighborhood: float = 1.0
    wishlist: float = 1.0


@dataclass(frozen=True)
class ScoreResult:
    score: float | None
    components: dict[str, float | None]
    notes: list[str] = field(default_factory=list)


DEFAULT_TYPICAL_SQFT_BY_BEDROOM: dict[BedroomType, int] = {
    "studio": 450,
    "1br": 650,
    "2br": 900,
    "3br": 1150,
    "4br": 1400,
    "5br": 1650,
    "6br_plus": 1900,
}

# Small, uncalibrated bonus weights: amenity-rich units command somewhat
# higher fair rent, so the "expected" rent used for comparison goes up too —
# same honesty level as this project's other not-yet-calibrated scores (see
# the parking_ease_score comment in app/jobs/load_enrichment.py).
DEFAULT_AMENITY_BONUS_WEIGHTS: dict[str, float] = {
    "dishwasher": 0.02,
    "in_unit_laundry": 0.05,
    "doorman": 0.05,
    "elevator": 0.03,
    "outdoor_space": 0.04,
    "parking": 0.05,
}


def compute_value_score(
    listing: ListingFacts,
    benchmark: RentBenchmark | None,
    *,
    typical_sqft_by_bedroom: dict[BedroomType, int] | None = None,
    amenity_bonus_weights: dict[str, float] | None = None,
    ratio_low: float = 0.7,
    ratio_high: float = 1.3,
) -> ScoreResult:
    """How good a deal `listing` is, relative to `benchmark` (the neighborhood
    + bedroom-count rent benchmark). Never crashes or fabricates: returns
    score=None with an explanatory note when there's nothing to compare
    against."""
    if benchmark is None or benchmark.median_rent_cents is None:
        return ScoreResult(
            score=None,
            components={},
            notes=["no rent benchmark available for this neighborhood/bedroom_type"],
        )
    if listing.price_cents is None or listing.price_cents <= 0:
        return ScoreResult(score=None, components={}, notes=["listing has no usable price"])

    sqft_table = typical_sqft_by_bedroom or DEFAULT_TYPICAL_SQFT_BY_BEDROOM
    amenity_weights = (
        amenity_bonus_weights
        if amenity_bonus_weights is not None
        else DEFAULT_AMENITY_BONUS_WEIGHTS
    )

    sqft_factor = 1.0
    if listing.sqft is not None and listing.bedroom_type is not None:
        typical = sqft_table.get(listing.bedroom_type)
        if typical:
            sqft_factor = max(0.5, min(2.0, listing.sqft / typical))

    amenity_factor = 1.0 + sum(amenity_weights.get(a, 0.0) for a in listing.amenities)

    adjusted_expected_cents = benchmark.median_rent_cents * sqft_factor * amenity_factor
    ratio = adjusted_expected_cents / listing.price_cents
    score = max(0.0, min(1.0, (ratio - ratio_low) / (ratio_high - ratio_low)))

    return ScoreResult(
        score=score,
        components={
            "adjusted_expected_rent_cents": adjusted_expected_cents,
            "actual_price_cents": float(listing.price_cents),
            "ratio": ratio,
            "sqft_factor": sqft_factor,
            "amenity_factor": amenity_factor,
        },
        notes=[],
    )


def compute_neighborhood_composite_score(
    factors: NeighborhoodFactors, commutes: list[CommuteInfo], weights: ScoreWeights
) -> ScoreResult:
    factor_values: dict[str, float | None] = {
        "walkability": factors.walkability_score,
        "transit_connectivity": factors.transit_connectivity_score,
        "transit_proximity": factors.transit_proximity_score,
        "safety": factors.safety_score,
        "noise": factors.noise_score,
        "parking_ease": factors.parking_ease_score,
        "tree_canopy": factors.tree_canopy_score,
        "grocery_access": factors.grocery_access_score,
    }
    factor_weights: dict[str, float] = {
        "walkability": weights.walkability,
        "transit_connectivity": weights.transit_connectivity,
        "transit_proximity": weights.transit_proximity,
        "safety": weights.safety,
        "noise": weights.noise,
        "parking_ease": weights.parking_ease,
        "tree_canopy": weights.tree_canopy,
        "grocery_access": weights.grocery_access,
    }

    components: dict[str, float | None] = dict(factor_values)
    notes: list[str] = []
    weighted_sum = 0.0
    weight_total = 0.0

    for key, value in factor_values.items():
        if value is None:
            notes.append(f"{key} not available for this run")
            continue
        w = factor_weights[key]
        weighted_sum += value * w
        weight_total += w

    for commute in commutes:
        component_key = f"commute:{commute.job_hub_name}"
        if commute.transit_score is None:
            components[component_key] = None
            notes.append(f"commute transit_score not available for hub {commute.job_hub_name}")
            continue
        w = weights.commute.get(commute.job_hub_name, 1.0)
        weighted_sum += commute.transit_score * w
        weight_total += w
        components[component_key] = commute.transit_score

    if weight_total == 0:
        return ScoreResult(
            score=None, components=components, notes=[*notes, "no factors available to score"]
        )

    return ScoreResult(score=weighted_sum / weight_total, components=components, notes=notes)


RuleEvaluator = Callable[
    [ListingFacts, "NeighborhoodFactors | None", list[CommuteInfo], Any], bool | None
]


def _rule_max_price_cents(
    listing: ListingFacts, _n: NeighborhoodFactors | None, _c: list[CommuteInfo], value: Any
) -> bool | None:
    if listing.price_cents is None:
        return None
    return listing.price_cents <= float(value)


def _rule_min_bedrooms(
    listing: ListingFacts, _n: NeighborhoodFactors | None, _c: list[CommuteInfo], value: Any
) -> bool | None:
    if listing.bedrooms is None:
        return None
    return listing.bedrooms >= float(value)


def _amenity_rule(amenity: str) -> RuleEvaluator:
    def _evaluator(
        listing: ListingFacts, _n: NeighborhoodFactors | None, _c: list[CommuteInfo], _value: Any
    ) -> bool | None:
        return amenity in listing.amenities

    return _evaluator


def _min_neighborhood_score_rule(
    getter: Callable[[NeighborhoodFactors], float | None],
) -> RuleEvaluator:
    def _evaluator(
        _l: ListingFacts,
        neighborhood: NeighborhoodFactors | None,
        _c: list[CommuteInfo],
        value: Any,
    ) -> bool | None:
        if neighborhood is None:
            return None
        factor_value = getter(neighborhood)
        if factor_value is None:
            return None
        return factor_value >= float(value)

    return _evaluator


def _rule_max_commute_minutes_to_hub(
    _l: ListingFacts, _n: NeighborhoodFactors | None, commutes: list[CommuteInfo], value: Any
) -> bool | None:
    if not isinstance(value, dict) or "hub_name" not in value or "minutes" not in value:
        return None
    hub_name = value["hub_name"]
    max_minutes = float(value["minutes"])
    for commute in commutes:
        if commute.job_hub_name == hub_name:
            if commute.commute_minutes is None:
                return None
            return commute.commute_minutes <= max_minutes
    return None  # this run has no commute data for that hub yet


_RULE_EVALUATORS: dict[str, RuleEvaluator] = {
    "max_price_cents": _rule_max_price_cents,
    "min_bedrooms": _rule_min_bedrooms,
    "dishwasher": _amenity_rule("dishwasher"),
    "in_unit_laundry": _amenity_rule("in_unit_laundry"),
    "min_transit_proximity_score": _min_neighborhood_score_rule(
        lambda n: n.transit_proximity_score
    ),
    "min_parking_ease_score": _min_neighborhood_score_rule(lambda n: n.parking_ease_score),
    "min_walkability_score": _min_neighborhood_score_rule(lambda n: n.walkability_score),
    "min_safety_score": _min_neighborhood_score_rule(lambda n: n.safety_score),
    "min_noise_score": _min_neighborhood_score_rule(lambda n: n.noise_score),
    "min_transit_connectivity_score": _min_neighborhood_score_rule(
        lambda n: n.transit_connectivity_score
    ),
    "min_tree_canopy_score": _min_neighborhood_score_rule(lambda n: n.tree_canopy_score),
    "min_grocery_access_score": _min_neighborhood_score_rule(lambda n: n.grocery_access_score),
    "max_commute_minutes_to_hub": _rule_max_commute_minutes_to_hub,
}


def compute_wishlist_match_score(
    listing: ListingFacts,
    neighborhood: NeighborhoodFactors | None,
    commutes: list[CommuteInfo],
    criteria: list[WishlistCriterionFacts],
) -> ScoreResult:
    """Weighted match against `criteria`. A criterion whose rule can't be
    evaluated yet (missing factor data, or an unrecognized rule key) is
    excluded from the weighted denominator entirely — never counted as a
    miss — consistent with this project's circuit-breaker-not-crash ethos."""
    components: dict[str, float | None] = {}
    notes: list[str] = []
    weighted_sum = 0.0
    weight_total = 0.0

    for criterion in criteria:
        if not criterion.active or not criterion.rule:
            continue

        results: list[bool] = []
        skip = False
        for rule_key, rule_value in criterion.rule.items():
            evaluator = _RULE_EVALUATORS.get(rule_key)
            if evaluator is None:
                notes.append(
                    f"unrecognized wishlist rule key '{rule_key}' (criterion: {criterion.label})"
                )
                continue
            result = evaluator(listing, neighborhood, commutes, rule_value)
            if result is None:
                notes.append(
                    f"'{rule_key}' not yet computable for this run (criterion: {criterion.label})"
                )
                skip = True
                break
            results.append(result)

        if skip or not results:
            components[criterion.label] = None
            continue

        matched = all(results)
        score = 1.0 if matched else 0.0
        components[criterion.label] = score
        weighted_sum += score * criterion.weight
        weight_total += criterion.weight

    if weight_total == 0:
        return ScoreResult(
            score=None, components=components, notes=[*notes, "no criteria could be evaluated"]
        )

    return ScoreResult(score=weighted_sum / weight_total, components=components, notes=notes)


def compute_composite_score(
    value: ScoreResult, neighborhood: ScoreResult, wishlist: ScoreResult, weights: CompositeWeights
) -> ScoreResult:
    parts: dict[str, tuple[float | None, float]] = {
        "value": (value.score, weights.value),
        "neighborhood": (neighborhood.score, weights.neighborhood),
        "wishlist": (wishlist.score, weights.wishlist),
    }
    components: dict[str, float | None] = {}
    notes: list[str] = []
    weighted_sum = 0.0
    weight_total = 0.0

    for key, (score, w) in parts.items():
        components[key] = score
        if score is None:
            notes.append(f"{key} score not available")
            continue
        weighted_sum += score * w
        weight_total += w

    if weight_total == 0:
        return ScoreResult(
            score=None, components=components, notes=[*notes, "no component scores available"]
        )

    return ScoreResult(score=weighted_sum / weight_total, components=components, notes=notes)
