"""Idempotently load neighborhoods.yaml and wishlist.yaml into Postgres.

Run with: python -m db.seed.seed
"""

from pathlib import Path
from typing import Any

import yaml
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.db.models import JobHub, Neighborhood, WishlistCriterion
from app.db.session import get_session

SEED_DIR = Path(__file__).parent


def _load(name: str) -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = yaml.safe_load((SEED_DIR / name).read_text())
    return data


def seed_neighborhoods() -> None:
    rows = _load("neighborhoods.yaml")
    with get_session() as session:
        stmt = pg_insert(Neighborhood).values(rows)
        stmt = stmt.on_conflict_do_nothing(index_elements=["borough", "name"])
        session.execute(stmt)


def seed_job_hubs() -> None:
    rows = _load("job_hubs.yaml")
    with get_session() as session:
        stmt = pg_insert(JobHub).values(rows)
        stmt = stmt.on_conflict_do_nothing(index_elements=["name"])
        session.execute(stmt)


def seed_wishlist() -> None:
    rows = _load("wishlist.yaml")
    with get_session() as session:
        existing_labels = {label for (label,) in session.query(WishlistCriterion.label)}
        new_rows = [r for r in rows if r["label"] not in existing_labels]
        if new_rows:
            session.add_all(WishlistCriterion(**r) for r in new_rows)


def main() -> None:
    seed_neighborhoods()
    seed_job_hubs()
    seed_wishlist()
    print("Seed complete.")


if __name__ == "__main__":
    main()
