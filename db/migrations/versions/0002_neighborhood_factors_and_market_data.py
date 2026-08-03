"""neighborhood factors and market data

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("neighborhoods", sa.Column("zip_codes", postgresql.ARRAY(sa.Text)))

    op.create_table(
        "job_hubs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.Text, nullable=False, unique=True),
        sa.Column("borough", sa.Text, nullable=False),
        sa.Column("lat", sa.Numeric, nullable=False),
        sa.Column("lon", sa.Numeric, nullable=False),
        sa.Column("category", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        "neighborhood_factors",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("neighborhood_id", sa.Integer, sa.ForeignKey("neighborhoods.id")),
        sa.Column("run_id", postgresql.UUID, sa.ForeignKey("pipeline_runs.id")),
        sa.Column("factor_type", sa.Text, nullable=False),
        sa.Column("score", sa.Numeric),
        sa.Column("raw_value", sa.Numeric),
        sa.Column("raw_unit", sa.Text),
        sa.Column("source_dataset", sa.Text),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint(
            "factor_type IN "
            "('walkability','transit_connectivity','safety','noise','tree_canopy',"
            "'grocery_access')"
        ),
        sa.UniqueConstraint("neighborhood_id", "run_id", "factor_type"),
    )

    op.create_table(
        "neighborhood_commute_times",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("neighborhood_id", sa.Integer, sa.ForeignKey("neighborhoods.id")),
        sa.Column("job_hub_id", sa.Integer, sa.ForeignKey("job_hubs.id")),
        sa.Column("run_id", postgresql.UUID, sa.ForeignKey("pipeline_runs.id")),
        sa.Column("method", sa.Text, nullable=False),
        sa.Column("transit_score", sa.Numeric),
        sa.Column("commute_minutes", sa.Numeric),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("method IN ('gtfs_proxy','google_routes')"),
        sa.UniqueConstraint("neighborhood_id", "job_hub_id", "run_id", "method"),
    )

    op.create_table(
        "rent_benchmarks",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("neighborhood_id", sa.Integer, sa.ForeignKey("neighborhoods.id")),
        sa.Column("run_id", postgresql.UUID, sa.ForeignKey("pipeline_runs.id")),
        sa.Column("bedroom_type", sa.Text, nullable=False),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("median_rent_cents", sa.Integer),
        sa.Column("average_rent_cents", sa.Integer),
        sa.Column("sample_size", sa.Integer),
        sa.Column("period", sa.Text),
        sa.Column("loaded_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.CheckConstraint("bedroom_type IN ('studio','1br','2br','3br','4br','5br','6br_plus')"),
        sa.CheckConstraint("source IN ('rentcast_markets','census_acs','streeteasy_dashboard')"),
        sa.UniqueConstraint("neighborhood_id", "bedroom_type", "source", "run_id"),
    )

    op.create_table(
        "neighborhood_market_stats",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("neighborhood_id", sa.Integer, sa.ForeignKey("neighborhoods.id")),
        sa.Column("run_id", postgresql.UUID, sa.ForeignKey("pipeline_runs.id")),
        sa.Column("bedroom_type", sa.Text, nullable=False),
        sa.Column("source", sa.Text, nullable=False, server_default="rentcast_markets"),
        sa.Column("median_days_on_market", sa.Numeric),
        sa.Column("average_days_on_market", sa.Numeric),
        sa.Column("new_listings_count", sa.Integer),
        sa.Column("total_listings_count", sa.Integer),
        sa.Column("median_rent_cents", sa.Integer),
        sa.Column("average_rent_cents", sa.Integer),
        sa.Column("period", sa.Text),
        sa.Column("loaded_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.UniqueConstraint("neighborhood_id", "bedroom_type", "run_id"),
    )

    op.add_column("neighborhood_scores", sa.Column("walkability_score", sa.Numeric))
    op.add_column("neighborhood_scores", sa.Column("transit_connectivity_score", sa.Numeric))
    op.add_column("neighborhood_scores", sa.Column("safety_score", sa.Numeric))
    op.add_column("neighborhood_scores", sa.Column("noise_score", sa.Numeric))
    op.add_column("neighborhood_scores", sa.Column("tree_canopy_score", sa.Numeric))
    op.add_column("neighborhood_scores", sa.Column("grocery_access_score", sa.Numeric))
    op.add_column("neighborhood_scores", sa.Column("overall_desirability_score", sa.Numeric))
    op.add_column("neighborhood_scores", sa.Column("score_components", postgresql.JSONB))

    op.add_column("listing_scores", sa.Column("value_score", sa.Numeric))
    op.add_column("listing_scores", sa.Column("score_components", postgresql.JSONB))


def downgrade() -> None:
    op.drop_column("listing_scores", "score_components")
    op.drop_column("listing_scores", "value_score")

    op.drop_column("neighborhood_scores", "score_components")
    op.drop_column("neighborhood_scores", "overall_desirability_score")
    op.drop_column("neighborhood_scores", "grocery_access_score")
    op.drop_column("neighborhood_scores", "tree_canopy_score")
    op.drop_column("neighborhood_scores", "noise_score")
    op.drop_column("neighborhood_scores", "safety_score")
    op.drop_column("neighborhood_scores", "transit_connectivity_score")
    op.drop_column("neighborhood_scores", "walkability_score")

    op.drop_table("neighborhood_market_stats")
    op.drop_table("rent_benchmarks")
    op.drop_table("neighborhood_commute_times")
    op.drop_table("neighborhood_factors")
    op.drop_table("job_hubs")

    op.drop_column("neighborhoods", "zip_codes")
