ALTER TABLE workbench.chunks ADD CONSTRAINT chunks_content_scope
    UNIQUE(workspace_id,source_id,version_id,chunk_id);

CREATE TABLE workbench.document_assets (
    workspace_id text NOT NULL,
    source_id text NOT NULL,
    version_id text NOT NULL,
    asset_id text NOT NULL CHECK(asset_id ~ '^[A-Za-z0-9_-]{1,128}$'),
    storage_ref text NOT NULL CHECK(storage_ref ~ '^[a-f0-9]{32}$'),
    content_sha256 text NOT NULL CHECK(content_sha256 ~ '^[a-f0-9]{64}$'),
    byte_length bigint NOT NULL CHECK(byte_length BETWEEN 1 AND 8388608),
    derivation_parent_asset_id text,
    record jsonb NOT NULL CHECK(jsonb_typeof(record)='object' AND octet_length(record::text)<=32768),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(workspace_id,source_id,version_id,asset_id),
    UNIQUE(workspace_id,source_id,version_id,storage_ref),
    FOREIGN KEY(workspace_id,source_id,version_id)
        REFERENCES workbench.source_versions(workspace_id,source_id,version_id),
    FOREIGN KEY(workspace_id,source_id,version_id,derivation_parent_asset_id)
        REFERENCES workbench.document_assets(workspace_id,source_id,version_id,asset_id)
        DEFERRABLE INITIALLY DEFERRED,
    CHECK((record->>'workspace_id'=workspace_id AND record->>'source_id'=source_id
        AND record->>'version_id'=version_id AND record->>'asset_id'=asset_id
        AND record->>'storage_ref'=storage_ref AND record->>'content_sha256'=content_sha256
        AND (record->>'byte_length')::bigint=byte_length) IS TRUE),
    CHECK((record->>'storage_state' IN ('staged','committed','orphaned')) IS TRUE),
    CHECK((record->>'retention_class' IN ('original','derived','temporary')) IS TRUE),
    CHECK((record->>'derivation_parent_asset_id') IS NOT DISTINCT FROM derivation_parent_asset_id)
);

CREATE TABLE workbench.document_elements (
    workspace_id text NOT NULL,
    source_id text NOT NULL,
    version_id text NOT NULL,
    element_id text NOT NULL CHECK(element_id ~ '^[A-Za-z0-9_-]{1,128}$'),
    parent_element_id text,
    record jsonb NOT NULL CHECK(jsonb_typeof(record)='object' AND octet_length(record::text)<=65536),
    PRIMARY KEY(workspace_id,source_id,version_id,element_id),
    FOREIGN KEY(workspace_id,source_id,version_id)
        REFERENCES workbench.source_versions(workspace_id,source_id,version_id),
    FOREIGN KEY(workspace_id,source_id,version_id,parent_element_id)
        REFERENCES workbench.document_elements(workspace_id,source_id,version_id,element_id)
        DEFERRABLE INITIALLY DEFERRED,
    CHECK((record->>'workspace_id'=workspace_id AND record->>'source_id'=source_id
        AND record->>'version_id'=version_id AND record->>'element_id'=element_id) IS TRUE),
    CHECK((record->>'origin_type' IN ('direct_source','deterministic_parse','model_inferred','human_verified')) IS TRUE),
    CHECK((record->>'verification_state' IN ('observed','unverified','reviewed')) IS TRUE),
    CHECK((record->>'origin_type'<>'model_inferred' OR record->>'verification_state'='unverified') IS TRUE),
    CHECK((record->>'parent_element_id') IS NOT DISTINCT FROM parent_element_id),
    CHECK(parent_element_id IS NULL OR parent_element_id<>element_id)
);

CREATE TABLE workbench.content_representations (
    workspace_id text NOT NULL,
    source_id text NOT NULL,
    version_id text NOT NULL,
    representation_id text NOT NULL CHECK(representation_id ~ '^[A-Za-z0-9_-]{1,128}$'),
    element_id text NOT NULL,
    asset_id text,
    record jsonb NOT NULL CHECK(jsonb_typeof(record)='object' AND octet_length(record::text)<=8388608),
    PRIMARY KEY(workspace_id,source_id,version_id,representation_id),
    UNIQUE(workspace_id,source_id,version_id,representation_id,element_id),
    FOREIGN KEY(workspace_id,source_id,version_id,element_id)
        REFERENCES workbench.document_elements(workspace_id,source_id,version_id,element_id),
    FOREIGN KEY(workspace_id,source_id,version_id,asset_id)
        REFERENCES workbench.document_assets(workspace_id,source_id,version_id,asset_id),
    CHECK((record->>'workspace_id'=workspace_id AND record->>'source_id'=source_id
        AND record->>'version_id'=version_id AND record->>'representation_id'=representation_id
        AND record->>'element_id'=element_id) IS TRUE),
    CHECK((record->>'asset_id') IS NOT DISTINCT FROM asset_id),
    CHECK((record->>'text' IS NULL)<>(asset_id IS NULL)),
    CHECK((record->>'provenance_kind' IN ('direct_source','deterministic_parse','model_inferred','human_verified')) IS TRUE),
    CHECK((record->>'status' IN ('ready','unverified','failed')) IS TRUE),
    CHECK((record->>'verification_state' IN ('observed','unverified','reviewed')) IS TRUE),
    CHECK(record->>'representation_kind' IS NOT NULL),
    CHECK((record->>'provenance_kind'<>'model_inferred'
        OR (record->>'verification_state'='unverified' AND record->>'status'='unverified'
            AND record->>'representation_kind'<>'original_source')) IS TRUE),
    CHECK((record->>'representation_kind'<>'model_description' OR record->>'provenance_kind'='model_inferred') IS TRUE),
    CHECK((record->>'provenance_kind' NOT IN ('direct_source','human_verified')
        OR NOT jsonb_path_exists(record,'$.fields[*] ? (@.provenance_kind == "model_inferred")')) IS TRUE)
);

CREATE TABLE workbench.evidence_references (
    workspace_id text NOT NULL,
    source_id text NOT NULL,
    version_id text NOT NULL,
    evidence_id text NOT NULL CHECK(evidence_id ~ '^[A-Za-z0-9_-]{1,128}$'),
    element_id text NOT NULL,
    representation_id text,
    asset_id text,
    record jsonb NOT NULL CHECK(jsonb_typeof(record)='object' AND octet_length(record::text)<=65536),
    PRIMARY KEY(workspace_id,source_id,version_id,evidence_id),
    UNIQUE(workspace_id,source_id,version_id,evidence_id,element_id,representation_id),
    FOREIGN KEY(workspace_id,source_id,version_id,element_id)
        REFERENCES workbench.document_elements(workspace_id,source_id,version_id,element_id),
    FOREIGN KEY(workspace_id,source_id,version_id,representation_id,element_id)
        REFERENCES workbench.content_representations(workspace_id,source_id,version_id,representation_id,element_id),
    FOREIGN KEY(workspace_id,source_id,version_id,asset_id)
        REFERENCES workbench.document_assets(workspace_id,source_id,version_id,asset_id),
    CHECK((record->>'workspace_id'=workspace_id AND record->>'source_id'=source_id
        AND record->>'version_id'=version_id AND record->>'evidence_id'=evidence_id
        AND record->>'element_id'=element_id) IS TRUE),
    CHECK((record->>'integrity_hash' ~ '^[a-f0-9]{64}$') IS TRUE),
    CHECK((record->>'representation_id') IS NOT DISTINCT FROM representation_id),
    CHECK((record->>'asset_id') IS NOT DISTINCT FROM asset_id)
);

CREATE TABLE workbench.chunk_evidence_links (
    workspace_id text NOT NULL,
    source_id text NOT NULL,
    version_id text NOT NULL,
    chunk_id text NOT NULL,
    element_id text NOT NULL,
    representation_id text NOT NULL,
    evidence_id text NOT NULL,
    record jsonb NOT NULL CHECK(jsonb_typeof(record)='object' AND octet_length(record::text)<=262144),
    PRIMARY KEY(workspace_id,source_id,version_id,chunk_id,evidence_id),
    FOREIGN KEY(workspace_id,source_id,version_id,chunk_id)
        REFERENCES workbench.chunks(workspace_id,source_id,version_id,chunk_id),
    FOREIGN KEY(workspace_id,source_id,version_id,evidence_id,element_id,representation_id)
        REFERENCES workbench.evidence_references(workspace_id,source_id,version_id,evidence_id,element_id,representation_id),
    CHECK((record->>'workspace_id'=workspace_id AND record->>'source_id'=source_id
        AND record->>'version_id'=version_id AND record->>'chunk_id'=chunk_id
        AND record->>'element_id'=element_id AND record->>'representation_id'=representation_id
        AND record->>'evidence_id'=evidence_id) IS TRUE)
);

CREATE INDEX evidence_references_lookup ON workbench.evidence_references(workspace_id,source_id,evidence_id);
CREATE INDEX document_assets_recovery ON workbench.document_assets(workspace_id,source_id,version_id,created_at);

CREATE FUNCTION workbench.reject_content_mutation() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    RAISE EXCEPTION 'Published content records are immutable';
END;
$$;

CREATE FUNCTION workbench.protect_evidence_source_version() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
    IF (NEW.workspace_id,NEW.source_id,NEW.version_id,NEW.content_hash,NEW.created_at)
        IS DISTINCT FROM (OLD.workspace_id,OLD.source_id,OLD.version_id,OLD.content_hash,OLD.created_at)
        AND (EXISTS(SELECT 1 FROM workbench.document_elements e WHERE
            (e.workspace_id,e.source_id,e.version_id)=(OLD.workspace_id,OLD.source_id,OLD.version_id))
        OR EXISTS(SELECT 1 FROM workbench.document_assets a WHERE
            (a.workspace_id,a.source_id,a.version_id)=(OLD.workspace_id,OLD.source_id,OLD.version_id))) THEN
        RAISE EXCEPTION 'Evidence source version identity and hash are immutable';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER immutable_evidence_source_version BEFORE UPDATE ON workbench.source_versions
    FOR EACH ROW EXECUTE FUNCTION workbench.protect_evidence_source_version();

DO $$
DECLARE table_name text;
BEGIN
    FOREACH table_name IN ARRAY ARRAY['document_assets','document_elements','content_representations',
                                      'evidence_references','chunk_evidence_links'] LOOP
        EXECUTE format('ALTER TABLE workbench.%I ENABLE ROW LEVEL SECURITY',table_name);
        EXECUTE format('ALTER TABLE workbench.%I FORCE ROW LEVEL SECURITY',table_name);
        EXECUTE format('CREATE POLICY workspace_scope ON workbench.%I
            USING (workspace_id=current_setting(''workbench.workspace_id'',true))
            WITH CHECK (workspace_id=current_setting(''workbench.workspace_id'',true))',table_name);
        EXECUTE format('CREATE TRIGGER immutable_content_record BEFORE UPDATE OR DELETE ON workbench.%I
            FOR EACH ROW EXECUTE FUNCTION workbench.reject_content_mutation()',table_name);
        EXECUTE format('REVOKE ALL ON workbench.%I FROM PUBLIC',table_name);
    END LOOP;
END;
$$;
REVOKE ALL ON FUNCTION workbench.reject_content_mutation() FROM PUBLIC;
REVOKE ALL ON FUNCTION workbench.protect_evidence_source_version() FROM PUBLIC;
