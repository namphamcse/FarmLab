"""Apply MVP schema revision 001_farms."""

from alembic import op

revision = "001_farms"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE farms (
            id uuid PRIMARY KEY,
            name text NOT NULL CHECK (name ~ '[^[:space:]]'),
            area_m2 double precision NOT NULL CHECK (area_m2 > 0 AND area_m2 < 'Infinity'),
            weather text NOT NULL CHECK (weather IN ('sunny', 'cloudy', 'rainy', 'storm')),
            soil_type text NOT NULL CHECK (soil_type IN ('sandy', 'loam', 'clay')),
            initial_moisture_percent double precision NOT NULL
                CHECK (initial_moisture_percent BETWEEN 0 AND 100),
            speed_multiplier smallint NOT NULL CHECK (speed_multiplier IN (1, 60, 360)),
            random_seed numeric NOT NULL CHECK (
                random_seed >= 0 AND random_seed < 'Infinity'::numeric
                AND random_seed = trunc(random_seed)
            ),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE farms")
