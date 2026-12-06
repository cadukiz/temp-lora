"""Create the tables

Every table of plan/database.md, with its constraints and indexes, and the
trigger that keeps a stored card as it was shown.

Revision ID: 0001
Revises:
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "calls",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("from_phone", sa.Text(), nullable=False),
        sa.Column("answered_by_role", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'ringing' AND answered_at IS NULL AND ended_at IS NULL) OR (status = 'answered' AND answered_at IS NOT NULL AND ended_at IS NULL) OR (status = 'missed' AND answered_at IS NULL AND ended_at IS NOT NULL) OR (status = 'ended' AND answered_at IS NOT NULL AND ended_at IS NOT NULL)",
            name=op.f("ck_calls_status_timestamps"),
        ),
        sa.CheckConstraint("answered_by_role IN ('front_desk', 'vet')", name=op.f("ck_calls_role")),
        sa.CheckConstraint(
            "from_phone ~ '^\\+[1-9][0-9]{6,14}$'", name=op.f("ck_calls_from_phone_e164")
        ),
        sa.CheckConstraint(
            "status IN ('ringing', 'answered', 'missed', 'ended')", name=op.f("ck_calls_status")
        ),
        sa.CheckConstraint("char_length(note) <= 500", name=op.f("ck_calls_note_length")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calls")),
    )
    op.create_index(
        "ix_calls_from_phone_received_at",
        "calls",
        ["from_phone", sa.literal_column("received_at DESC")],
        unique=False,
    )
    op.create_index(
        "ix_calls_ringing_received_at",
        "calls",
        ["received_at"],
        unique=False,
        postgresql_where=sa.text("status = 'ringing'"),
    )
    op.create_table(
        "card_versions",
        sa.Column("id", sa.Integer(), sa.Identity(always=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("structure", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_card_versions")),
        sa.UniqueConstraint("name", name=op.f("uq_card_versions_name")),
    )
    op.create_table(
        "clients",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("phone", sa.Text(), nullable=False),
        sa.Column("client_since", sa.Date(), nullable=False),
        sa.CheckConstraint("phone ~ '^\\+[1-9][0-9]{6,14}$'", name=op.f("ck_clients_phone_e164")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clients")),
    )
    op.create_index("ix_clients_phone", "clients", ["phone"], unique=False)
    op.create_table(
        "clinic",
        sa.Column("id", sa.SmallInteger(), autoincrement=False, nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("timezone", sa.Text(), nullable=False),
        sa.Column("today", sa.Date(), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_clinic_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_clinic")),
    )
    op.create_table(
        "call_cards",
        sa.Column("call_id", sa.Text(), nullable=False),
        sa.Column("card_version_id", sa.Integer(), nullable=False),
        sa.Column("card", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("model_status", sa.Text(), nullable=False),
        sa.Column("workflow_version", sa.Text(), nullable=False),
        sa.Column("audience", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("audience = 'front_desk'", name=op.f("ck_call_cards_audience")),
        sa.CheckConstraint(
            "model_status IN ('ready', 'skipped', 'late', 'invalid', 'error', 'off')",
            name=op.f("ck_call_cards_model_status"),
        ),
        sa.ForeignKeyConstraint(
            ["call_id"], ["calls.id"], name=op.f("fk_call_cards_call_id_calls")
        ),
        sa.ForeignKeyConstraint(
            ["card_version_id"],
            ["card_versions.id"],
            name=op.f("fk_call_cards_card_version_id_card_versions"),
        ),
        sa.PrimaryKeyConstraint("call_id", name=op.f("pk_call_cards")),
    )
    op.create_table(
        "invoices",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("issued", sa.Date(), nullable=False),
        sa.Column("total_cents", sa.Integer(), nullable=False),
        sa.Column("paid_cents", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "paid_cents >= 0 AND paid_cents <= total_cents",
            name=op.f("ck_invoices_paid_within_total"),
        ),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.id"], name=op.f("fk_invoices_client_id_clients")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoices")),
    )
    op.create_index("ix_invoices_client_id", "invoices", ["client_id"], unique=False)
    op.create_table(
        "llm_calls",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("call_id", sa.Text(), nullable=True),
        sa.Column("client_id", sa.Text(), nullable=True),
        sa.Column("step", sa.Text(), nullable=False),
        sa.Column("input_hash", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("workflow_version", sa.Text(), nullable=False),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("output", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outcome IN ('ready', 'skipped', 'late', 'invalid', 'error')",
            name=op.f("ck_llm_calls_outcome"),
        ),
        sa.ForeignKeyConstraint(["call_id"], ["calls.id"], name=op.f("fk_llm_calls_call_id_calls")),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.id"], name=op.f("fk_llm_calls_client_id_clients")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_calls")),
    )
    op.create_index("ix_llm_calls_call_id", "llm_calls", ["call_id"], unique=False)
    op.create_index("ix_llm_calls_input_hash", "llm_calls", ["input_hash"], unique=False)
    op.create_table(
        "messages",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("direction", sa.Text(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("automated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.CheckConstraint(
            "direction IN ('inbound', 'outbound')", name=op.f("ck_messages_direction")
        ),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.id"], name=op.f("fk_messages_client_id_clients")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_messages")),
    )
    op.create_index(
        "ix_messages_client_id_sent_at",
        "messages",
        ["client_id", sa.literal_column("sent_at DESC")],
        unique=False,
    )
    op.create_table(
        "pets",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("species", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("status_date", sa.Date(), nullable=True),
        sa.CheckConstraint(
            "status <> 'deceased' OR status_date IS NOT NULL",
            name=op.f("ck_pets_deceased_has_date"),
        ),
        sa.CheckConstraint("status IN ('active', 'deceased')", name=op.f("ck_pets_status")),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.id"], name=op.f("fk_pets_client_id_clients")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pets")),
    )
    op.create_index("ix_pets_client_id", "pets", ["client_id"], unique=False)
    op.create_table(
        "staff_notes",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("visibility", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "visibility IN ('front_desk', 'vet_only')", name=op.f("ck_staff_notes_visibility")
        ),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.id"], name=op.f("fk_staff_notes_client_id_clients")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_staff_notes")),
    )
    op.create_index("ix_staff_notes_client_id", "staff_notes", ["client_id"], unique=False)
    op.create_table(
        "appointments",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("pet_id", sa.Text(), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_by", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL) AND (status = 'cancelled' OR cancelled_by IS NULL)",
            name=op.f("ck_appointments_cancellation"),
        ),
        sa.CheckConstraint(
            "status IN ('scheduled', 'completed', 'cancelled')", name=op.f("ck_appointments_status")
        ),
        sa.ForeignKeyConstraint(["pet_id"], ["pets.id"], name=op.f("fk_appointments_pet_id_pets")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_appointments")),
    )
    op.create_index(
        "ix_appointments_pet_id_scheduled_at",
        "appointments",
        ["pet_id", "scheduled_at"],
        unique=False,
    )
    # D3: the card of a call is the record of what the receptionist saw.
    op.execute(
        """
        CREATE FUNCTION refuse_card_update() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'a stored card is never changed';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        """
        CREATE TRIGGER call_cards_no_update
        BEFORE UPDATE ON call_cards
        FOR EACH ROW EXECUTE FUNCTION refuse_card_update()
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER call_cards_no_update ON call_cards")
    op.execute("DROP FUNCTION refuse_card_update()")
    op.drop_index("ix_appointments_pet_id_scheduled_at", table_name="appointments")
    op.drop_table("appointments")
    op.drop_index("ix_staff_notes_client_id", table_name="staff_notes")
    op.drop_table("staff_notes")
    op.drop_index("ix_pets_client_id", table_name="pets")
    op.drop_table("pets")
    op.drop_index("ix_messages_client_id_sent_at", table_name="messages")
    op.drop_table("messages")
    op.drop_index("ix_llm_calls_input_hash", table_name="llm_calls")
    op.drop_index("ix_llm_calls_call_id", table_name="llm_calls")
    op.drop_table("llm_calls")
    op.drop_index("ix_invoices_client_id", table_name="invoices")
    op.drop_table("invoices")
    op.drop_table("call_cards")
    op.drop_table("clinic")
    op.drop_index("ix_clients_phone", table_name="clients")
    op.drop_table("clients")
    op.drop_table("card_versions")
    op.drop_index(
        "ix_calls_ringing_received_at",
        table_name="calls",
        postgresql_where=sa.text("status = 'ringing'"),
    )
    op.drop_index("ix_calls_from_phone_received_at", table_name="calls")
    op.drop_table("calls")
