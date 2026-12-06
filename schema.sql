BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

CREATE TABLE calls (
    id TEXT NOT NULL, 
    from_phone TEXT NOT NULL, 
    answered_by_role TEXT NOT NULL, 
    status TEXT NOT NULL, 
    note TEXT, 
    received_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    answered_at TIMESTAMP WITH TIME ZONE, 
    ended_at TIMESTAMP WITH TIME ZONE, 
    CONSTRAINT pk_calls PRIMARY KEY (id), 
    CONSTRAINT ck_calls_status_timestamps CHECK ((status = 'ringing' AND answered_at IS NULL AND ended_at IS NULL) OR (status = 'answered' AND answered_at IS NOT NULL AND ended_at IS NULL) OR (status = 'missed' AND answered_at IS NULL AND ended_at IS NOT NULL) OR (status = 'ended' AND answered_at IS NOT NULL AND ended_at IS NOT NULL)), 
    CONSTRAINT ck_calls_role CHECK (answered_by_role IN ('front_desk', 'vet')), 
    CONSTRAINT ck_calls_from_phone_e164 CHECK (from_phone ~ '^\+[1-9][0-9]{6,14}$'), 
    CONSTRAINT ck_calls_status CHECK (status IN ('ringing', 'answered', 'missed', 'ended')), 
    CONSTRAINT ck_calls_note_length CHECK (char_length(note) <= 500)
);

CREATE INDEX ix_calls_from_phone_received_at ON calls (from_phone, received_at DESC);

CREATE INDEX ix_calls_ringing_received_at ON calls (received_at) WHERE status = 'ringing';

CREATE TABLE card_versions (
    id INTEGER GENERATED ALWAYS AS IDENTITY, 
    name TEXT NOT NULL, 
    structure JSONB NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_card_versions PRIMARY KEY (id), 
    CONSTRAINT uq_card_versions_name UNIQUE (name)
);

CREATE TABLE clients (
    id TEXT NOT NULL, 
    name TEXT NOT NULL, 
    phone TEXT NOT NULL, 
    client_since DATE NOT NULL, 
    CONSTRAINT pk_clients PRIMARY KEY (id), 
    CONSTRAINT ck_clients_phone_e164 CHECK (phone ~ '^\+[1-9][0-9]{6,14}$')
);

CREATE INDEX ix_clients_phone ON clients (phone);

CREATE TABLE clinic (
    id SMALLINT NOT NULL, 
    name TEXT NOT NULL, 
    timezone TEXT NOT NULL, 
    today DATE, 
    CONSTRAINT pk_clinic PRIMARY KEY (id), 
    CONSTRAINT ck_clinic_single_row CHECK (id = 1)
);

CREATE TABLE call_cards (
    call_id TEXT NOT NULL, 
    card_version_id INTEGER NOT NULL, 
    card JSONB NOT NULL, 
    model_status TEXT NOT NULL, 
    workflow_version TEXT NOT NULL, 
    audience TEXT NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_call_cards PRIMARY KEY (call_id), 
    CONSTRAINT ck_call_cards_audience CHECK (audience = 'front_desk'), 
    CONSTRAINT ck_call_cards_model_status CHECK (model_status IN ('ready', 'skipped', 'late', 'invalid', 'error', 'off')), 
    CONSTRAINT fk_call_cards_call_id_calls FOREIGN KEY(call_id) REFERENCES calls (id), 
    CONSTRAINT fk_call_cards_card_version_id_card_versions FOREIGN KEY(card_version_id) REFERENCES card_versions (id)
);

CREATE TABLE invoices (
    id TEXT NOT NULL, 
    client_id TEXT NOT NULL, 
    issued DATE NOT NULL, 
    total_cents INTEGER NOT NULL, 
    paid_cents INTEGER NOT NULL, 
    CONSTRAINT pk_invoices PRIMARY KEY (id), 
    CONSTRAINT ck_invoices_paid_within_total CHECK (paid_cents >= 0 AND paid_cents <= total_cents), 
    CONSTRAINT fk_invoices_client_id_clients FOREIGN KEY(client_id) REFERENCES clients (id)
);

CREATE INDEX ix_invoices_client_id ON invoices (client_id);

CREATE TABLE llm_calls (
    id BIGINT GENERATED ALWAYS AS IDENTITY, 
    call_id TEXT, 
    client_id TEXT, 
    step TEXT NOT NULL, 
    input_hash TEXT NOT NULL, 
    model TEXT NOT NULL, 
    workflow_version TEXT NOT NULL, 
    outcome TEXT NOT NULL, 
    latency_ms INTEGER, 
    input_tokens INTEGER, 
    output_tokens INTEGER, 
    output JSONB, 
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL, 
    CONSTRAINT pk_llm_calls PRIMARY KEY (id), 
    CONSTRAINT ck_llm_calls_outcome CHECK (outcome IN ('ready', 'skipped', 'late', 'invalid', 'error')), 
    CONSTRAINT fk_llm_calls_call_id_calls FOREIGN KEY(call_id) REFERENCES calls (id), 
    CONSTRAINT fk_llm_calls_client_id_clients FOREIGN KEY(client_id) REFERENCES clients (id)
);

CREATE INDEX ix_llm_calls_call_id ON llm_calls (call_id);

CREATE INDEX ix_llm_calls_input_hash ON llm_calls (input_hash);

CREATE TABLE messages (
    id TEXT NOT NULL, 
    client_id TEXT NOT NULL, 
    direction TEXT NOT NULL, 
    sent_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    body TEXT NOT NULL, 
    automated BOOLEAN DEFAULT false NOT NULL, 
    CONSTRAINT pk_messages PRIMARY KEY (id), 
    CONSTRAINT ck_messages_direction CHECK (direction IN ('inbound', 'outbound')), 
    CONSTRAINT fk_messages_client_id_clients FOREIGN KEY(client_id) REFERENCES clients (id)
);

CREATE INDEX ix_messages_client_id_sent_at ON messages (client_id, sent_at DESC);

CREATE TABLE pets (
    id TEXT NOT NULL, 
    client_id TEXT NOT NULL, 
    name TEXT NOT NULL, 
    species TEXT NOT NULL, 
    status TEXT NOT NULL, 
    status_date DATE, 
    CONSTRAINT pk_pets PRIMARY KEY (id), 
    CONSTRAINT ck_pets_deceased_has_date CHECK (status <> 'deceased' OR status_date IS NOT NULL), 
    CONSTRAINT ck_pets_status CHECK (status IN ('active', 'deceased')), 
    CONSTRAINT fk_pets_client_id_clients FOREIGN KEY(client_id) REFERENCES clients (id)
);

CREATE INDEX ix_pets_client_id ON pets (client_id);

CREATE TABLE staff_notes (
    id TEXT NOT NULL, 
    client_id TEXT NOT NULL, 
    visibility TEXT NOT NULL, 
    body TEXT NOT NULL, 
    CONSTRAINT pk_staff_notes PRIMARY KEY (id), 
    CONSTRAINT ck_staff_notes_visibility CHECK (visibility IN ('front_desk', 'vet_only')), 
    CONSTRAINT fk_staff_notes_client_id_clients FOREIGN KEY(client_id) REFERENCES clients (id)
);

CREATE INDEX ix_staff_notes_client_id ON staff_notes (client_id);

CREATE TABLE appointments (
    id TEXT NOT NULL, 
    pet_id TEXT NOT NULL, 
    scheduled_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    reason TEXT NOT NULL, 
    status TEXT NOT NULL, 
    cancelled_at TIMESTAMP WITH TIME ZONE, 
    cancelled_by TEXT, 
    CONSTRAINT pk_appointments PRIMARY KEY (id), 
    CONSTRAINT ck_appointments_cancellation CHECK ((status = 'cancelled') = (cancelled_at IS NOT NULL) AND (status = 'cancelled' OR cancelled_by IS NULL)), 
    CONSTRAINT ck_appointments_status CHECK (status IN ('scheduled', 'completed', 'cancelled')), 
    CONSTRAINT fk_appointments_pet_id_pets FOREIGN KEY(pet_id) REFERENCES pets (id)
);

CREATE INDEX ix_appointments_pet_id_scheduled_at ON appointments (pet_id, scheduled_at);

CREATE FUNCTION refuse_card_update() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'a stored card is never changed';
        END;
        $$ LANGUAGE plpgsql;

CREATE TRIGGER call_cards_no_update
        BEFORE UPDATE ON call_cards
        FOR EACH ROW EXECUTE FUNCTION refuse_card_update();

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

COMMIT;

