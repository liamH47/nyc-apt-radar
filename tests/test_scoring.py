from app.services.scoring import (
    CommuteInfo,
    CompositeWeights,
    ListingFacts,
    NeighborhoodFactors,
    RentBenchmark,
    ScoreResult,
    ScoreWeights,
    WishlistCriterionFacts,
    compute_composite_score,
    compute_neighborhood_composite_score,
    compute_value_score,
    compute_wishlist_match_score,
)


def _listing(**overrides: object) -> ListingFacts:
    defaults: dict[str, object] = {
        "listing_id": "l1",
        "neighborhood_id": 1,
        "bedroom_type": "1br",
        "price_cents": 300_000,
        "sqft": 650,
        "bedrooms": 1.0,
        "bathrooms": 1.0,
        "amenities": frozenset(),
    }
    defaults.update(overrides)
    return ListingFacts(**defaults)  # type: ignore[arg-type]


def _benchmark(**overrides: object) -> RentBenchmark:
    defaults: dict[str, object] = {
        "neighborhood_id": 1,
        "bedroom_type": "1br",
        "median_rent_cents": 300_000,
        "average_rent_cents": 310_000,
        "source": "rentcast_markets",
    }
    defaults.update(overrides)
    return RentBenchmark(**defaults)  # type: ignore[arg-type]


# --- compute_value_score ---------------------------------------------------


def test_compute_value_score_returns_none_without_benchmark() -> None:
    result = compute_value_score(_listing(), None)
    assert result.score is None
    assert result.notes


def test_compute_value_score_returns_none_without_usable_price() -> None:
    result = compute_value_score(_listing(price_cents=None), _benchmark())
    assert result.score is None


def test_compute_value_score_at_median_price_scores_mid_range() -> None:
    # price == benchmark, sqft == typical, no amenities -> ratio == 1.0,
    # which sits at the midpoint of the default [0.7, 1.3] mapping window.
    result = compute_value_score(_listing(), _benchmark())
    assert result.score is not None
    assert 0.45 < result.score < 0.55


def test_compute_value_score_cheaper_than_benchmark_scores_higher() -> None:
    cheap = compute_value_score(_listing(price_cents=200_000), _benchmark())
    fair = compute_value_score(_listing(price_cents=300_000), _benchmark())
    assert cheap.score is not None
    assert fair.score is not None
    assert cheap.score > fair.score


def test_compute_value_score_is_clamped_to_unit_interval() -> None:
    very_cheap = compute_value_score(_listing(price_cents=1), _benchmark())
    very_expensive = compute_value_score(_listing(price_cents=100_000_000), _benchmark())
    assert very_cheap.score == 1.0
    assert very_expensive.score == 0.0


def test_compute_value_score_amenities_raise_the_expected_rent() -> None:
    bare = compute_value_score(_listing(), _benchmark())
    with_amenities = compute_value_score(
        _listing(amenities=frozenset({"dishwasher", "in_unit_laundry", "doorman"})), _benchmark()
    )
    assert bare.score is not None
    assert with_amenities.score is not None
    assert with_amenities.score > bare.score


# --- compute_neighborhood_composite_score ----------------------------------


def test_compute_neighborhood_composite_score_all_missing_returns_none() -> None:
    result = compute_neighborhood_composite_score(
        NeighborhoodFactors(neighborhood_id=1), [], ScoreWeights()
    )
    assert result.score is None


def test_compute_neighborhood_composite_score_averages_available_factors() -> None:
    factors = NeighborhoodFactors(neighborhood_id=1, safety_score=1.0, noise_score=0.0)
    weights = ScoreWeights(safety=1.0, noise=1.0)
    result = compute_neighborhood_composite_score(factors, [], weights)
    assert result.score is not None
    assert 0.49 < result.score < 0.51


def test_compute_neighborhood_composite_score_ignores_missing_factors_in_denominator() -> None:
    # Only safety is present; every other factor should be excluded, not
    # treated as a zero that would drag the average down.
    factors = NeighborhoodFactors(neighborhood_id=1, safety_score=1.0)
    result = compute_neighborhood_composite_score(factors, [], ScoreWeights())
    assert result.score == 1.0


def test_compute_neighborhood_composite_score_folds_in_commute_scores() -> None:
    factors = NeighborhoodFactors(neighborhood_id=1, safety_score=1.0)
    commutes = [CommuteInfo(job_hub_name="Flatiron", commute_minutes=None, transit_score=0.0)]
    result = compute_neighborhood_composite_score(factors, commutes, ScoreWeights())
    assert result.score is not None
    assert 0.49 < result.score < 0.51
    assert result.components["commute:Flatiron"] == 0.0


def test_compute_neighborhood_composite_score_commute_missing_transit_score_excluded() -> None:
    factors = NeighborhoodFactors(neighborhood_id=1, safety_score=1.0)
    commutes = [CommuteInfo(job_hub_name="Flatiron", commute_minutes=None, transit_score=None)]
    result = compute_neighborhood_composite_score(factors, commutes, ScoreWeights())
    # The un-computed commute must not drag the score down or crash the average.
    assert result.score == 1.0
    assert result.components["commute:Flatiron"] is None


# --- compute_wishlist_match_score ------------------------------------------


def test_compute_wishlist_match_score_no_criteria_returns_none() -> None:
    result = compute_wishlist_match_score(_listing(), None, [], [])
    assert result.score is None


def test_compute_wishlist_match_score_all_matched_scores_one() -> None:
    criteria = [
        WishlistCriterionFacts(label="budget", weight=1.0, rule={"max_price_cents": 400_000}),
        WishlistCriterionFacts(label="size", weight=1.0, rule={"min_bedrooms": 1}),
    ]
    result = compute_wishlist_match_score(_listing(), None, [], criteria)
    assert result.score == 1.0


def test_compute_wishlist_match_score_partial_match() -> None:
    criteria = [
        WishlistCriterionFacts(label="budget", weight=1.0, rule={"max_price_cents": 400_000}),
        WishlistCriterionFacts(label="too_big", weight=1.0, rule={"min_bedrooms": 5}),
    ]
    result = compute_wishlist_match_score(_listing(), None, [], criteria)
    assert result.score == 0.5


def test_compute_wishlist_match_score_weights_criteria() -> None:
    criteria = [
        WishlistCriterionFacts(label="important", weight=3.0, rule={"min_bedrooms": 1}),
        WishlistCriterionFacts(label="fails", weight=1.0, rule={"min_bedrooms": 5}),
    ]
    result = compute_wishlist_match_score(_listing(), None, [], criteria)
    assert result.score == 0.75  # (3*1 + 1*0) / 4


def test_compute_wishlist_match_score_amenity_rule() -> None:
    criteria = [WishlistCriterionFacts(label="dw", weight=1.0, rule={"dishwasher": True})]
    with_dw = compute_wishlist_match_score(
        _listing(amenities=frozenset({"dishwasher"})), None, [], criteria
    )
    without_dw = compute_wishlist_match_score(_listing(), None, [], criteria)
    assert with_dw.score == 1.0
    assert without_dw.score == 0.0


def test_compute_wishlist_match_score_inactive_criterion_is_ignored() -> None:
    criteria = [
        WishlistCriterionFacts(label="off", weight=10.0, rule={"min_bedrooms": 99}, active=False),
        WishlistCriterionFacts(label="on", weight=1.0, rule={"min_bedrooms": 1}),
    ]
    result = compute_wishlist_match_score(_listing(), None, [], criteria)
    assert result.score == 1.0


def test_compute_wishlist_match_score_missing_neighborhood_factor_excluded_not_penalized() -> None:
    criteria = [
        WishlistCriterionFacts(label="safe", weight=1.0, rule={"min_safety_score": 0.8}),
        WishlistCriterionFacts(label="budget", weight=1.0, rule={"max_price_cents": 400_000}),
    ]
    # No neighborhood data at all -> min_safety_score can't be evaluated and
    # should be dropped from the denominator, leaving only "budget" (matched).
    result = compute_wishlist_match_score(_listing(), None, [], criteria)
    assert result.score == 1.0
    assert result.components["safe"] is None


def test_compute_wishlist_match_score_unrecognized_rule_key_is_skipped_not_fatal() -> None:
    criteria = [WishlistCriterionFacts(label="mystery", weight=1.0, rule={"some_future_key": 1})]
    result = compute_wishlist_match_score(_listing(), None, [], criteria)
    assert result.score is None
    assert any("unrecognized" in note for note in result.notes)


def test_compute_wishlist_match_score_neighborhood_present_but_factor_unset() -> None:
    # Distinct from "no neighborhood at all": here a NeighborhoodFactors row
    # exists for this run, but safety specifically hasn't been computed yet.
    criteria = [WishlistCriterionFacts(label="safe", weight=1.0, rule={"min_safety_score": 0.8})]
    neighborhood = NeighborhoodFactors(neighborhood_id=1)
    result = compute_wishlist_match_score(_listing(), neighborhood, [], criteria)
    assert result.score is None
    assert result.components["safe"] is None


def test_compute_wishlist_match_score_price_and_bedrooms_rules_with_missing_listing_data() -> None:
    price_criteria = [
        WishlistCriterionFacts(label="budget", weight=1.0, rule={"max_price_cents": 1})
    ]
    bedroom_criteria = [WishlistCriterionFacts(label="size", weight=1.0, rule={"min_bedrooms": 1})]

    assert (
        compute_wishlist_match_score(_listing(price_cents=None), None, [], price_criteria).score
        is None
    )
    assert (
        compute_wishlist_match_score(_listing(bedrooms=None), None, [], bedroom_criteria).score
        is None
    )


def test_compute_wishlist_match_score_commute_rule() -> None:
    criteria = [
        WishlistCriterionFacts(
            label="commute",
            weight=1.0,
            rule={"max_commute_minutes_to_hub": {"hub_name": "Flatiron", "minutes": 30}},
        )
    ]
    good_commute = [CommuteInfo(job_hub_name="Flatiron", commute_minutes=20.0, transit_score=None)]
    bad_commute = [CommuteInfo(job_hub_name="Flatiron", commute_minutes=45.0, transit_score=None)]

    assert compute_wishlist_match_score(_listing(), None, good_commute, criteria).score == 1.0
    assert compute_wishlist_match_score(_listing(), None, bad_commute, criteria).score == 0.0
    # No data for that hub at all this run -> excluded, not penalized.
    assert compute_wishlist_match_score(_listing(), None, [], criteria).score is None


def test_compute_wishlist_match_score_commute_rule_edge_cases() -> None:
    criteria = [
        WishlistCriterionFacts(
            label="commute",
            weight=1.0,
            rule={"max_commute_minutes_to_hub": {"hub_name": "Flatiron", "minutes": 30}},
        )
    ]
    # Hub matched, but this run never computed a minutes figure for it.
    no_minutes_yet = [
        CommuteInfo(job_hub_name="Flatiron", commute_minutes=None, transit_score=None)
    ]
    assert compute_wishlist_match_score(_listing(), None, no_minutes_yet, criteria).score is None

    malformed_criteria = [
        WishlistCriterionFacts(
            label="bad", weight=1.0, rule={"max_commute_minutes_to_hub": "not-a-dict"}
        )
    ]
    assert compute_wishlist_match_score(_listing(), None, [], malformed_criteria).score is None


# --- compute_composite_score ------------------------------------------------


def test_compute_composite_score_blends_three_components() -> None:

    value = ScoreResult(score=1.0, components={})
    neighborhood = ScoreResult(score=0.0, components={})
    wishlist = ScoreResult(score=0.5, components={})

    result = compute_composite_score(value, neighborhood, wishlist, CompositeWeights())

    assert result.score is not None
    assert 0.49 < result.score < 0.51


def test_compute_composite_score_excludes_unavailable_components() -> None:

    value = ScoreResult(score=1.0, components={})
    neighborhood = ScoreResult(score=None, components={})
    wishlist = ScoreResult(score=None, components={})

    result = compute_composite_score(value, neighborhood, wishlist, CompositeWeights())

    assert result.score == 1.0


def test_compute_composite_score_all_unavailable_returns_none() -> None:

    empty = ScoreResult(score=None, components={})
    result = compute_composite_score(empty, empty, empty, CompositeWeights())
    assert result.score is None
