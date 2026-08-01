"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-08-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')  # gen_random_uuid()

    op.create_table(
        "neighborhoods",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("borough", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("centroid_lat", sa.Numeric),
        sa.Column("centroid_lon", sa.Numeric),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("borough", "name"),
    )

    op.create_table(
        "wishlist_criteria",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("label", sa.Text, nullable=False),
        sa.Column("weight", sa.Numeric, nullable=False, server_default="1"),
        sa.Column("rule", postgresql.JSONB, nullable=False),
        sa.Column("active", sa.Boolean, server_default=sa.true()),
    )

    op.create_table(
        "transit_stations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("gtfs_stop_id", sa.Text, nullable=False, unique=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("lat", sa.Numeric, nullable=False),
        sa.Column("lon", sa.Numeric, nullable=False),
        sa.Column("routes", postgresql.ARRAY(sa.Text)),
    )

    op.create_table(
        "parking_regulations",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("neighborhood_id", sa.Integer, sa.ForeignKey("neighborhoods.id")),
        sa.Column("source_dataset", sa.Text, nullable=False),
        sa.Column("regulation_type", sa.Text),
        sa.Column("raw", postgresql.JSONB),
        sa.Column("loaded_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "pipeline_runs",
        sa.Column(
            "id", postgresql.UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")
        ),
        sa.Column("run_date", sa.Date, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("stage_timings", postgresql.JSONB),
        sa.Column("records_fetched_rentcast", sa.Integer, server_default="0"),
        sa.Column("records_scraped", sa.Integer, server_default="0"),
        sa.Column("records_enriched", sa.Integer, server_default="0"),
        sa.Column("records_audited", sa.Integer, server_default="0"),
        sa.Column("ollama_used_count", sa.Integer, server_default="0"),
        sa.Column("claude_fallback_count", sa.Integer, server_default="0"),
        sa.Column("error_summary", sa.Text),
        sa.CheckConstraint("status IN ('running','success','partial_failure','failed')"),
    )

    op.create_table(
        "pipeline_run_events",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("run_id", postgresql.UUID, sa.ForeignKey("pipeline_runs.id")),
        sa.Column("stage", sa.Text, nullable=False),
        sa.Column("level", sa.Text, nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("level IN ('info','warn','error')"),
    )

    op.create_table(
        "listings",
        sa.Column(
            "id", postgresql.UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")
        ),
        sa.Column("external_id", sa.Text, nullable=False),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("neighborhood_id", sa.Integer, sa.ForeignKey("neighborhoods.id")),
        sa.Column("address", sa.Text),
        sa.Column("unit", sa.Text),
        sa.Column("lat", sa.Numeric),
        sa.Column("lon", sa.Numeric),
        sa.Column("bedrooms", sa.Numeric),
        sa.Column("bathrooms", sa.Numeric),
        sa.Column("sqft", sa.Integer),
        sa.Column("current_price_cents", sa.Integer),
        sa.Column("listing_url", sa.Text),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("is_active", sa.Boolean, server_default=sa.true()),
        sa.Column("raw_payload", postgresql.JSONB),
        sa.UniqueConstraint("source", "external_id"),
        sa.CheckConstraint("source IN ('rentcast','craigslist_agg','streeteasy_agg')"),
    )
    op.create_index("ix_listings_neighborhood_id", "listings", ["neighborhood_id"])

    op.create_table(
        "listing_price_history",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("listing_id", postgresql.UUID, sa.ForeignKey("listings.id")),
        sa.Column("run_id", postgresql.UUID, sa.ForeignKey("pipeline_runs.id")),
        sa.Column("price_cents", sa.Integer),
        sa.Column("is_active", sa.Boolean),
        sa.Column("observed_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("listing_id", "run_id"),
    )
    op.create_index(
        "ix_listing_price_history_listing_observed",
        "listing_price_history",
        ["listing_id", "observed_at"],
    )

    op.create_table(
        "neighborhood_scrape_snapshots",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("neighborhood_id", sa.Integer, sa.ForeignKey("neighborhoods.id")),
        sa.Column("run_id", postgresql.UUID, sa.ForeignKey("pipeline_runs.id")),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("bedroom_type", sa.Text),
        sa.Column("listing_count", sa.Integer),
        sa.Column("median_price_cents", sa.Integer),
        sa.Column("scraped_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("was_blocked", sa.Boolean, server_default=sa.false()),
    )

    op.create_table(
        "neighborhood_scores",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("neighborhood_id", sa.Integer, sa.ForeignKey("neighborhoods.id")),
        sa.Column("run_id", postgresql.UUID, sa.ForeignKey("pipeline_runs.id")),
        sa.Column("transit_proximity_score", sa.Numeric),
        sa.Column("parking_ease_score", sa.Numeric),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "listing_scores",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("listing_id", postgresql.UUID, sa.ForeignKey("listings.id")),
        sa.Column("run_id", postgresql.UUID, sa.ForeignKey("pipeline_runs.id")),
        sa.Column("wishlist_match_score", sa.Numeric),
        sa.Column("transit_score", sa.Numeric),
        sa.Column("parking_score", sa.Numeric),
        sa.Column("composite_score", sa.Numeric),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "audit_flags",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("listing_id", postgresql.UUID, sa.ForeignKey("listings.id")),
        sa.Column("run_id", postgresql.UUID, sa.ForeignKey("pipeline_runs.id")),
        sa.Column("flag_type", sa.Text, nullable=False),
        sa.Column("confidence", sa.Numeric),
        sa.Column("rationale", sa.Text),
        sa.Column("model_used", sa.Text, nullable=False),
        sa.Column("raw_llm_response", postgresql.JSONB),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint(
            "flag_type IN ('likely_duplicate','likely_scam','missing_info','price_anomaly')"
        ),
    )
    op.create_index("ix_audit_flags_listing_id", "audit_flags", ["listing_id"])
    op.create_index("ix_pipeline_run_events_run_level", "pipeline_run_events", ["run_id", "level"])


def downgrade() -> None:
    op.drop_table("audit_flags")
    op.drop_table("listing_scores")
    op.drop_table("neighborhood_scores")
    op.drop_table("neighborhood_scrape_snapshots")
    op.drop_table("listing_price_history")
    op.drop_table("listings")
    op.drop_table("pipeline_run_events")
    op.drop_table("pipeline_runs")
    op.drop_table("parking_regulations")
    op.drop_table("transit_stations")
    op.drop_table("wishlist_criteria")
    op.drop_table("neighborhoods")
