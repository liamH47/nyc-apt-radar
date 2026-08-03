import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Neighborhood(Base):
    __tablename__ = "neighborhoods"
    __table_args__ = (UniqueConstraint("borough", "name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    borough: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    centroid_lat: Mapped[Decimal | None] = mapped_column(Numeric)
    centroid_lon: Mapped[Decimal | None] = mapped_column(Numeric)
    zip_codes: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class JobHub(Base):
    __tablename__ = "job_hubs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    borough: Mapped[str] = mapped_column(Text, nullable=False)
    lat: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    lon: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WishlistCriterion(Base):
    __tablename__ = "wishlist_criteria"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    weight: Mapped[Decimal] = mapped_column(Numeric, nullable=False, default=1)
    rule: Mapped[dict[str, object]] = mapped_column(JSONB, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class TransitStation(Base):
    __tablename__ = "transit_stations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gtfs_stop_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    lat: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    lon: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    routes: Mapped[list[str] | None] = mapped_column(ARRAY(Text))


class ParkingRegulation(Base):
    __tablename__ = "parking_regulations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    neighborhood_id: Mapped[int | None] = mapped_column(ForeignKey("neighborhoods.id"))
    source_dataset: Mapped[str] = mapped_column(Text, nullable=False)
    regulation_type: Mapped[str | None] = mapped_column(Text)
    raw: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PipelineRun(Base):
    __tablename__ = "pipeline_runs"
    __table_args__ = (
        CheckConstraint("status IN ('running','success','partial_failure','failed')"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, default=uuid.uuid4)
    run_date: Mapped[date] = mapped_column(Date, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False)
    stage_timings: Mapped[dict[str, float] | None] = mapped_column(JSONB)
    records_fetched_rentcast: Mapped[int] = mapped_column(Integer, default=0)
    records_scraped: Mapped[int] = mapped_column(Integer, default=0)
    records_enriched: Mapped[int] = mapped_column(Integer, default=0)
    records_audited: Mapped[int] = mapped_column(Integer, default=0)
    ollama_used_count: Mapped[int] = mapped_column(Integer, default=0)
    claude_fallback_count: Mapped[int] = mapped_column(Integer, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text)


class PipelineRunEvent(Base):
    __tablename__ = "pipeline_run_events"
    __table_args__ = (CheckConstraint("level IN ('info','warn','error')"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pipeline_runs.id"))
    stage: Mapped[str] = mapped_column(Text, nullable=False)
    level: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Listing(Base):
    __tablename__ = "listings"
    __table_args__ = (
        UniqueConstraint("source", "external_id"),
        CheckConstraint("source IN ('rentcast','craigslist_agg','streeteasy_agg')"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID, primary_key=True, default=uuid.uuid4)
    external_id: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    neighborhood_id: Mapped[int | None] = mapped_column(ForeignKey("neighborhoods.id"))
    address: Mapped[str | None] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[Decimal | None] = mapped_column(Numeric)
    lon: Mapped[Decimal | None] = mapped_column(Numeric)
    bedrooms: Mapped[Decimal | None] = mapped_column(Numeric)
    bathrooms: Mapped[Decimal | None] = mapped_column(Numeric)
    sqft: Mapped[int | None] = mapped_column(Integer)
    current_price_cents: Mapped[int | None] = mapped_column(Integer)
    listing_url: Mapped[str | None] = mapped_column(Text)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    raw_payload: Mapped[dict[str, object] | None] = mapped_column(JSONB)


class ListingPriceHistory(Base):
    __tablename__ = "listing_price_history"
    __table_args__ = (UniqueConstraint("listing_id", "run_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("listings.id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pipeline_runs.id"))
    price_cents: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool | None] = mapped_column(Boolean)
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class NeighborhoodScrapeSnapshot(Base):
    __tablename__ = "neighborhood_scrape_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    neighborhood_id: Mapped[int | None] = mapped_column(ForeignKey("neighborhoods.id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pipeline_runs.id"))
    source: Mapped[str] = mapped_column(Text, nullable=False)
    bedroom_type: Mapped[str | None] = mapped_column(Text)
    listing_count: Mapped[int | None] = mapped_column(Integer)
    median_price_cents: Mapped[int | None] = mapped_column(Integer)
    scraped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    was_blocked: Mapped[bool] = mapped_column(Boolean, default=False)


class NeighborhoodFactor(Base):
    __tablename__ = "neighborhood_factors"
    __table_args__ = (
        CheckConstraint(
            "factor_type IN "
            "('walkability','transit_connectivity','safety','noise','tree_canopy',"
            "'grocery_access')"
        ),
        UniqueConstraint("neighborhood_id", "run_id", "factor_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    neighborhood_id: Mapped[int | None] = mapped_column(ForeignKey("neighborhoods.id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pipeline_runs.id"))
    factor_type: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[Decimal | None] = mapped_column(Numeric)
    raw_value: Mapped[Decimal | None] = mapped_column(Numeric)
    raw_unit: Mapped[str | None] = mapped_column(Text)
    source_dataset: Mapped[str | None] = mapped_column(Text)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class NeighborhoodCommuteTime(Base):
    __tablename__ = "neighborhood_commute_times"
    __table_args__ = (
        CheckConstraint("method IN ('gtfs_proxy','google_routes')"),
        UniqueConstraint("neighborhood_id", "job_hub_id", "run_id", "method"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    neighborhood_id: Mapped[int | None] = mapped_column(ForeignKey("neighborhoods.id"))
    job_hub_id: Mapped[int | None] = mapped_column(ForeignKey("job_hubs.id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pipeline_runs.id"))
    method: Mapped[str] = mapped_column(Text, nullable=False)
    transit_score: Mapped[Decimal | None] = mapped_column(Numeric)
    commute_minutes: Mapped[Decimal | None] = mapped_column(Numeric)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class RentBenchmark(Base):
    __tablename__ = "rent_benchmarks"
    __table_args__ = (
        CheckConstraint("bedroom_type IN ('studio','1br','2br','3br','4br','5br','6br_plus')"),
        CheckConstraint("source IN ('rentcast_markets','census_acs','streeteasy_dashboard')"),
        UniqueConstraint("neighborhood_id", "bedroom_type", "source", "run_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    neighborhood_id: Mapped[int | None] = mapped_column(ForeignKey("neighborhoods.id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pipeline_runs.id"))
    bedroom_type: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    median_rent_cents: Mapped[int | None] = mapped_column(Integer)
    average_rent_cents: Mapped[int | None] = mapped_column(Integer)
    sample_size: Mapped[int | None] = mapped_column(Integer)
    period: Mapped[str | None] = mapped_column(Text)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NeighborhoodMarketStats(Base):
    __tablename__ = "neighborhood_market_stats"
    __table_args__ = (UniqueConstraint("neighborhood_id", "bedroom_type", "run_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    neighborhood_id: Mapped[int | None] = mapped_column(ForeignKey("neighborhoods.id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pipeline_runs.id"))
    bedroom_type: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False, default="rentcast_markets")
    median_days_on_market: Mapped[Decimal | None] = mapped_column(Numeric)
    average_days_on_market: Mapped[Decimal | None] = mapped_column(Numeric)
    new_listings_count: Mapped[int | None] = mapped_column(Integer)
    total_listings_count: Mapped[int | None] = mapped_column(Integer)
    median_rent_cents: Mapped[int | None] = mapped_column(Integer)
    average_rent_cents: Mapped[int | None] = mapped_column(Integer)
    period: Mapped[str | None] = mapped_column(Text)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NeighborhoodScore(Base):
    __tablename__ = "neighborhood_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    neighborhood_id: Mapped[int | None] = mapped_column(ForeignKey("neighborhoods.id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pipeline_runs.id"))
    transit_proximity_score: Mapped[Decimal | None] = mapped_column(Numeric)
    parking_ease_score: Mapped[Decimal | None] = mapped_column(Numeric)
    walkability_score: Mapped[Decimal | None] = mapped_column(Numeric)
    transit_connectivity_score: Mapped[Decimal | None] = mapped_column(Numeric)
    safety_score: Mapped[Decimal | None] = mapped_column(Numeric)
    noise_score: Mapped[Decimal | None] = mapped_column(Numeric)
    tree_canopy_score: Mapped[Decimal | None] = mapped_column(Numeric)
    grocery_access_score: Mapped[Decimal | None] = mapped_column(Numeric)
    overall_desirability_score: Mapped[Decimal | None] = mapped_column(Numeric)
    score_components: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ListingScore(Base):
    __tablename__ = "listing_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("listings.id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pipeline_runs.id"))
    wishlist_match_score: Mapped[Decimal | None] = mapped_column(Numeric)
    transit_score: Mapped[Decimal | None] = mapped_column(Numeric)
    parking_score: Mapped[Decimal | None] = mapped_column(Numeric)
    composite_score: Mapped[Decimal | None] = mapped_column(Numeric)
    value_score: Mapped[Decimal | None] = mapped_column(Numeric)
    score_components: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AuditFlag(Base):
    __tablename__ = "audit_flags"
    __table_args__ = (
        CheckConstraint(
            "flag_type IN ('likely_duplicate','likely_scam','missing_info','price_anomaly')"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("listings.id"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pipeline_runs.id"))
    flag_type: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric)
    rationale: Mapped[str | None] = mapped_column(Text)
    model_used: Mapped[str] = mapped_column(Text, nullable=False)
    raw_llm_response: Mapped[dict[str, object] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
