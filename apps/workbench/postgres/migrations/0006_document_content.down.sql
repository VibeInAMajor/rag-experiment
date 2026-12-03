DROP TRIGGER immutable_evidence_source_version ON workbench.source_versions;
DROP FUNCTION workbench.protect_evidence_source_version();
DROP TABLE workbench.chunk_evidence_links;
DROP TABLE workbench.evidence_references;
DROP TABLE workbench.content_representations;
DROP TABLE workbench.document_elements;
DROP TABLE workbench.document_assets;
DROP FUNCTION workbench.reject_content_mutation();
ALTER TABLE workbench.chunks DROP CONSTRAINT chunks_content_scope;
