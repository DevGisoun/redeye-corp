"""P0/P1 실험과 감사 기록."""

from alembic import op

revision = "0001_poc"
down_revision = None


def upgrade():
    op.execute("""
    CREATE TABLE sessions (
        id uuid PRIMARY KEY, room_id uuid UNIQUE NOT NULL,
        mode text NOT NULL CHECK (mode IN ('REAL', 'SIMULATED')),
        started_at timestamptz NOT NULL DEFAULT clock_timestamp(),
        closed_at timestamptz
    );
    CREATE TABLE participants (
        id uuid PRIMARY KEY, session_id uuid NOT NULL REFERENCES sessions,
        agent text NOT NULL CHECK (agent IN ('Pickle','Cue','Vooy','Muse','SIMULATED')),
        invite_hash text UNIQUE NOT NULL, invite_expires timestamptz NOT NULL,
        joined_at timestamptz, token_hash text UNIQUE, token_expires timestamptz,
        revoked_at timestamptz, left_at timestamptz, leave_reason text, last_cursor int,
        UNIQUE (session_id, agent)
    );
    -- 한 과제에 수락 결과를 최대 하나만 연결. 거절과 재시도는 별도 기록.
    CREATE TABLE tasks (
        id uuid PRIMARY KEY, participant_id uuid NOT NULL REFERENCES participants,
        round int NOT NULL CHECK (round BETWEEN 0 AND 5),
        material jsonb NOT NULL, previous_result_id uuid,
        issued_at timestamptz NOT NULL DEFAULT clock_timestamp(), first_sent_at timestamptz,
        action_id text, request_hash text, answer jsonb, result_id uuid UNIQUE,
        received_at timestamptz, processed_at timestamptz,
        UNIQUE (participant_id, round), UNIQUE (participant_id, action_id),
        UNIQUE (participant_id, result_id),
        FOREIGN KEY (participant_id, previous_result_id) REFERENCES tasks(participant_id, result_id),
        CHECK ((round = 0) = (previous_result_id IS NULL)),
        CHECK (num_nonnulls(action_id, request_hash, answer, result_id, received_at, processed_at) IN (0,6))
    );
    CREATE UNIQUE INDEX one_pending ON tasks (participant_id) WHERE result_id IS NULL;
    CREATE TABLE audit (
        seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        participant_id uuid REFERENCES participants, operation text NOT NULL,
        reason text NOT NULL, action_id text, task_id uuid, result_id uuid,
        received_at timestamptz NOT NULL, recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
    )
    """)


def downgrade():
    op.execute("DROP TABLE audit, tasks, participants, sessions")
