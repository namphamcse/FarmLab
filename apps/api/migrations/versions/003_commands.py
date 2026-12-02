"""Apply MVP schema revision 003_commands."""

from alembic import op

revision = "003_commands"
down_revision = '002_runs_workers_readings'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE simulation_commands (
            command_id uuid PRIMARY KEY,
            simulation_id uuid NOT NULL REFERENCES simulation_runs (id),
            type text NOT NULL CHECK (type IN (
                'SIMULATION_START', 'SIMULATION_PAUSE', 'SIMULATION_RESUME', 'SIMULATION_STOP',
                'IRRIGATE', 'FERTILIZE', 'CHANGE_WEATHER'
            )),
            payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
            status text NOT NULL DEFAULT 'pending_publish'
                CHECK (status IN ('pending_publish', 'queued', 'applied', 'failed')),
            created_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz,
            failure_source text CHECK (failure_source IN ('publish', 'worker', 'worker_lost')),
            error_code text,
            error_message text,
            CONSTRAINT command_in_run UNIQUE (simulation_id, command_id),
            CONSTRAINT command_outcome_consistent CHECK (
                (status IN ('pending_publish', 'queued') AND finished_at IS NULL
                    AND failure_source IS NULL AND error_code IS NULL AND error_message IS NULL)
                OR (status = 'applied' AND finished_at IS NOT NULL
                    AND failure_source IS NULL AND error_code IS NULL AND error_message IS NULL)
                OR (status = 'failed' AND finished_at IS NOT NULL
                    AND failure_source IS NOT NULL AND error_code IS NOT NULL)
            )
        )
        """
    )
    op.execute(
        """
        CREATE INDEX simulation_commands_run_history
            ON simulation_commands (simulation_id, created_at, command_id)
        """
    )
    op.execute(
        """
        ALTER TABLE simulation_runs ADD CONSTRAINT pending_command_in_same_run
            FOREIGN KEY (id, pending_command_id)
            REFERENCES simulation_commands (simulation_id, command_id)
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE simulation_runs DROP CONSTRAINT pending_command_in_same_run")
    op.execute("DROP TABLE simulation_commands")
