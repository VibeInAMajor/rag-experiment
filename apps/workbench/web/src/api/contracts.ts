export const contractRevision = "rag-api-v1.0";

export type ApiMeta = {
  contract_revision: typeof contractRevision;
  request_id: string;
  trace_id: string;
};

export type ApiFailure = ApiMeta & {
  error: {
    code: string;
    message: string;
    retryable: boolean;
    http_status: number;
    run_id?: string | null;
    job_id?: string | null;
    fields?: Array<{ field: string; code: string }> | null;
  };
};

export type LiveResponse = ApiMeta & {
  status: "alive";
  backend_revision: string;
};

export type ReadyResponse = ApiMeta & {
  status: "ready";
  backend_revision: string;
  ready_profile_ids: string[];
};

type BackendProfileBase = {
  profile_id: string;
  profile_revision: string;
  workspace_ids: string[];
  corpus_id: string;
  parameters: {
    query: { type: "string"; min_length: 1; max_length: number };
    top_k: { type: "integer"; default: number; minimum: 1; maximum: number };
  };
  limits: {
    max_request_bytes: number;
    timeout_ms: number;
    max_concurrent_searches: number;
    max_corpus_chunks: number;
    max_corpus_bytes: number;
  };
};

export type BackendProfile = BackendProfileBase &
  (
    | { kind: "lexical_search"; score_type: "postgres_ts_rank_cd" | "bm25_raw" }
    | {
        kind: "dense_search";
        score_type: "cosine_distance";
        score_direction: "lower_is_better";
        embedding_profile_revision: string;
        index_generation: number;
        min_coverage: 1;
      }
  );

export type BackendCapabilities = ApiMeta & {
  backend_revision: string;
  deployment_mode: "single_workspace_dev";
  service_state: "starting" | "running" | "stopping" | "stopped";
  profiles: BackendProfile[];
  features: {
    documents: boolean;
    search: boolean;
    upload: boolean;
    upload_folders?: boolean;
    document_details: boolean;
    jobs: boolean;
    agent_operations?: boolean;
    original_evidence?: boolean;
  };
  pdf_ingestion: PdfIngestionCapabilities;
  dependencies: {
    database: {
      status:
        "unconfigured" | "ready" | "unavailable" | "incompatible" | "empty";
      schema_revision?: string | null;
      workspace_id?: string | null;
      source_count?: number | null;
      chunk_count?: number | null;
    };
  };
};

export type AgentSelection = { profile_id: string; revision: string };
export type AgentMoney = string | null;
export type AgentTariff = {
  version: string;
  provider: string;
  model: string;
  service_tier: string;
  currency: "USD";
  unit: "per_million_tokens";
  ordinary_input: AgentMoney;
  cached_read: AgentMoney;
  cached_write: AgentMoney;
  output: AgentMoney;
  source_url: string | null;
  effective_at: string | null;
  verified_at: string | null;
  cache_ttl_seconds: number | null;
  status: "verified" | "stale" | "unknown";
};
export type AgentProfile = {
  profile_id: string;
  provider: string;
  model: string;
  modes: string[];
  reasoning_effort: string | null;
  max_estimated_input_tokens: number;
  max_output_tokens: number;
  max_request_bytes: number | null;
  max_response_bytes: number | null;
  timeout_seconds: number | null;
  reserve_usd: AgentMoney;
  cache_mode: string;
  cache_ttl_seconds: number | null;
  qualification: {
    state: "qualified" | "unqualified" | "blocked" | "stale";
    revision: string | null;
    verified_at: string | null;
    reason: string | null;
  };
  tariff: AgentTariff | null;
  execution_eligible?: boolean;
  selectable: boolean;
};
export type AgentOperationsAgent = {
  agent_id: string;
  display_name: string;
  selection_policy_revision?: "configured-capabilities/v1" | null;
  runtime_revision: string;
  modes: string[];
  default_profile_id: string;
  selection: AgentSelection;
  profiles: AgentProfile[];
};
export type AgentCatalog = ApiMeta & {
  scope: "local-operator";
  history_available: boolean;
  agents: AgentOperationsAgent[];
};
export type AgentSelectionResult = ApiMeta & {
  scope: "local-operator";
  agent_id: string;
  selection: AgentSelection;
};

export const agentRunStatuses = [
  "queued",
  "running",
  "completed",
  "failed",
  "cancelled",
  "interrupted",
  "blocked",
] as const;
export type AgentRunStatus = (typeof agentRunStatuses)[number];
export const agentOperations = [
  "derive_reference",
  "judge_evidence",
  "judge_context",
  "judge_answer",
  "scoring",
] as const;
export type AgentOperation = (typeof agentOperations)[number];
export type AgentUsage = {
  input_tokens: number | null;
  ordinary_input_tokens: number | null;
  cached_read_tokens: number | null;
  cached_write_tokens: number | null;
  output_tokens: number | null;
  reasoning_tokens: number | null;
  total_tokens: number | null;
};
export type AgentInputMeasurement = {
  schema_version: 1;
  wire_bytes: number;
  instructions_bytes: number;
  schema_bytes: number;
  input_bytes: number;
  reference_bytes: number | null;
  candidate_bytes: number | null;
  context_bytes: number | null;
  answer_bytes: number | null;
  control_bytes: number | null;
  instructions_tokens: number | null;
  schema_tokens: number | null;
  input_tokens: number | null;
  reference_tokens: number | null;
  candidate_tokens: number | null;
  context_tokens: number | null;
  answer_tokens: number | null;
  control_tokens: number | null;
  estimated_input_tokens: number | null;
  token_estimate_method: "utf8-upper-bound/v1" | "o200k_base/offline/v1" | null;
  estimates_additive: false;
  billable: false;
};
export type AgentQuotaObservation = {
  schema_version: 1;
  source: "provider_headers/v1";
  request_limit: number | null;
  request_remaining: number | null;
  token_limit: number | null;
  token_remaining: number | null;
  reset_requests_seconds: number | null;
  reset_tokens_seconds: number | null;
  retry_after_seconds: number | null;
};
export type AgentCacheObservation = {
  schema_version: 1;
  policy_revision: "explicit-30m/v2" | "explicit-30m/v3";
  policy_fingerprint: string;
  requested_layout: "auto" | "static" | "disabled" | "scoped-reference";
  layout_revision:
    "no-breakpoint/v1" | "static-developer/v1" | "scoped-reference/v1";
  eligibility:
    | "disabled"
    | "static_prefix_too_short"
    | "prefix_too_short"
    | "tokenizer_unavailable"
    | "scope_required"
    | "unsupported_profile"
    | "eligible";
  scope_hash: string | null;
  key_hash: string | null;
  prefix_tokens: number | null;
  suffix_tokens: number | null;
  estimate_method: "o200k_base/offline/v1" | null;
};
export type AgentAccountingObservation = {
  schema_version: 1;
  policy_revision: "usage-accounting/v2";
  tariff_fingerprint: string;
  pricing_version: string;
  currency: "USD";
  regional_allowance: string;
  cost_is_invoice: false;
  estimated_without_cache_usd: AgentMoney;
  estimated_net_savings_usd: string | null;
  savings_basis: "exact_categories" | "not_measurable";
  unknown_reason: "missing_usage" | "invalid_usage" | "model_mismatch" | null;
};
type AgentCoverage = { known_calls: number; total_calls: number };
export type AgentRun = {
  run_id: string;
  agent_id: string;
  mode: string;
  origin: "evaluation" | "calibration";
  profile_id: string;
  model: string;
  provider: string;
  runtime_revision: string;
  prompt_revision: string | null;
  schema_revision: string | null;
  cache_mode: string;
  tariff: AgentTariff | null;
  planned_cases: number | null;
  budget_usd: AgentMoney;
  queued_at: string;
  started_at: string | null;
  finished_at: string | null;
  status: AgentRunStatus;
  stage: string | null;
  last_sequence: number;
  last_event_at?: string | null;
  operation?: AgentOperation | null;
  stage_progress?: {
    mode: AgentOperation;
    planned_cases: number | null;
    completed_cases: number;
  }[];
  completed_cases: number;
  reused_cases: number;
  failed_cases: number;
  blocked_cases: number;
  unknown_cases?: number | null;
  actual_models: string[];
  selection_revision: string | null;
  physical_requests: number;
  pending_calls: number;
  cache_observed_requests: number;
  cache_hit_requests: number;
  cache_hit_percent: number | null;
  cache_read_percent: number | null;
  cache_read_share_observed_requests?: number | null;
  cache_write_observed_requests?: number | null;
  usage: AgentUsage | null;
  usage_coverage: AgentCoverage;
  estimated_cost_usd: AgentMoney;
  cost_coverage: AgentCoverage;
  pending_reserve_usd: AgentMoney;
  cache_savings?: {
    estimated_without_cache_usd: AgentMoney;
    estimated_net_savings_usd: string | null;
    coverage: AgentCoverage;
    unavailable_reason?: "missing_observations" | "aggregate_limit" | null;
  } | null;
};
export type AgentEvent = {
  run_id: string;
  sequence: number;
  timestamp: string;
  kind:
    | "run_queued"
    | "run_started"
    | "stage_changed"
    | "call_pending"
    | "call_completed"
    | "case_completed"
    | "checkpoint_reused"
    | "run_finished";
  stage: string | null;
  status: AgentRunStatus | null;
  reason: string | null;
  case_id: string | null;
  mode?: AgentOperation | null;
  language?: "en" | "ru" | "uk" | null;
  call_id?: string | null;
  replayed?: boolean;
  diagnostic?: {
    stage?:
      | "request_guard"
      | "transport"
      | "provider_response"
      | "output_schema"
      | "evidence_validation"
      | null;
    reason?: string | null;
    field?: string | null;
    validation?: "passed" | "failed" | null;
  } | null;
  semantic?: {
    category?: string | null;
    grade?: 0 | 1 | 3 | null;
    sufficiency?: string | null;
    answerability?: string | null;
    abstention?: string | null;
    expected_no_answer?: boolean | null;
  } | null;
  call: {
    call_id: string;
    case_id: string;
    mode: string | null;
    actual_model: string | null;
    provider_request_id: string | null;
    requests: number | null;
    elapsed_ms: number | null;
    usage: AgentUsage | null;
    estimated_cost_usd: AgentMoney;
    estimated_cost_kind?:
      "exact_categories" | "conservative_upper_bound" | null;
    cache_layout_revision?:
      "static-developer/v1" | "no-breakpoint/v1" | "scoped-reference/v1" | null;
    wire_request_bytes?: number | null;
    estimated_cache_prefix_tokens?: number | null;
    cache?: AgentCacheObservation | null;
    input_measurement?: AgentInputMeasurement | null;
    quota?: AgentQuotaObservation | null;
    accounting?: AgentAccountingObservation | null;
    accounting_rejection?:
      | "model_mismatch"
      | "incomplete_usage"
      | "unmeasurable_savings"
      | "inconsistent_savings"
      | "tariff_mismatch"
      | null;
    reserve_usd: AgentMoney;
  } | null;
};
export type AgentRunPage = ApiMeta & {
  scope: "local-operator";
  runs: AgentRun[];
  next_cursor: string | null;
};
export type AgentRunDetail = ApiMeta & {
  scope: "local-operator";
  run: AgentRun;
  events: AgentEvent[];
  next_cursor: string | null;
  older_cursor?: string | null;
  has_more: boolean;
};

export type WorkspaceItem = {
  workspace_id: string;
  name: string;
  status: "ready" | "unavailable";
};

export type WorkspacePage = ApiMeta & {
  items: WorkspaceItem[];
  next_cursor: string | null;
};

export type SearchRequest = {
  query: string;
  top_k: number;
  profile_id: string;
  expected_profile_revision: string;
};

export type SearchResult = {
  chunk_id: string;
  source_id: string;
  source_version_id: string;
  title: string;
  page?: number | null;
  content: string;
  rank: number;
  score: number;
  score_type: "postgres_ts_rank_cd" | "cosine_distance";
};

export type SearchResponse = ApiMeta & {
  mode: "live";
  workspace_id: string;
  corpus_revision: string;
  profile_id: string;
  profile_revision: string;
  run_id: string;
  status: "success";
  duration_ms: number;
  embedding_profile_revision?: string;
  index_generation?: number;
  model_revision?: string;
  model_digest?: string;
  tokenizer_digest?: string;
  input_format_revision?: string;
  stages: Array<{
    stage:
      | "corpus_load"
      | "retrieval"
      | "query_embedding"
      | "vector_search"
      | "projection";
    status: "success" | "skipped";
    duration_ms: number;
    started_at?: string;
    finished_at?: string;
  }>;
  results: SearchResult[];
};

export type UploadLocation = {
  group_id: string;
  path: string;
  folder_totals: number[];
};

export type DocumentItem = {
  source_id: string;
  title: string;
  media_type: string;
  status: "ready" | "processing" | "error";
  active_version_id: string | null;
  chunk_count: number;
  updated_at: string;
  error_code?: string | null;
  upload_location?: UploadLocation | null;
  folder_states?:
    | {
        file_count: number;
        ready_count: number;
        status: "ready" | "processing" | "error";
      }[]
    | null;
};

export type DocumentVersion = {
  version_id: string;
  status: "active" | "superseded";
  created_at: string;
  content_sha256: string | null;
  original_available: boolean;
  original_byte_length: number | null;
};

export type DocumentVersionPage = ApiMeta & {
  workspace_id: string;
  source_id: string;
  items: DocumentVersion[];
  next_after_version_id: string | null;
};

export type DocumentPage = ApiMeta & {
  workspace_id: string;
  corpus_revision: string;
  items: DocumentItem[];
  next_cursor: string | null;
};

export type PdfIngestionCapabilities = {
  available: boolean;
  text_layer: boolean;
  page_provenance: boolean;
  table_rows: boolean;
  original_evidence: false;
  ocr: false;
  visual_understanding: false;
  visual_detection_coverage: "unverified";
  max_bytes: 8388608;
  max_pages: 32;
};

export type JsonValue =
  null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue };

export type DocumentDetail = ApiMeta &
  Omit<DocumentItem, "error_code"> & {
    workspace_id: string;
    corpus_revision: string;
    processing_profile?: Record<string, JsonValue> | null;
    processing_profile_fingerprint?: string | null;
    ingestion_policy_revision?: string | null;
    language_policy?:
      | "unqualified_source_locale"
      | "configured_sentence_language"
      | "configured_structural_boundaries"
      | null;
    default_language?: "en" | "ru" | null;
    document_processing?: Record<string, JsonValue> | null;
    source_content_sha256?: string | null;
    source_bytes?: number | null;
    parsed_element_count?: number | null;
    parser?: Record<string, JsonValue> | null;
    warnings: string[];
    original_content_available: false;
  };

export type ActiveChunkItem = {
  chunk_id: string;
  order: number;
  content: string;
  content_hash: string;
  page?: number | null;
  section_path: string[];
  metadata: Record<string, JsonValue>;
};

export type ActiveChunkPageResponse = ApiMeta & {
  workspace_id: string;
  source_id: string;
  source_version_id: string;
  corpus_revision: string;
  items: ActiveChunkItem[];
  next_cursor: string | null;
};

export type IngestionStageTiming = {
  stage: "parsing" | "chunking" | "publication";
  duration_ms: number;
};

export type IngestionResponse = ApiMeta & {
  workspace_id: string;
  source_id: string;
  source_version_id: string;
  job_id: string;
  outcome: "created" | "updated" | "unchanged";
  status: "completed";
  chunk_count: number;
  corpus_revision: string;
  stages: IngestionStageTiming[];
  replayed: boolean;
};

export type IngestionJobResponse = ApiMeta & {
  workspace_id: string;
  job_id: string;
  source_id: string;
  source_version_id: string | null;
  reserved_version_id: string;
  status:
    "pending" | "parsing" | "chunking" | "publishing" | "completed" | "failed";
  stage:
    "pending" | "parsing" | "chunking" | "publishing" | "completed" | "failed";
  retryable: boolean;
  error_code: string | null;
  chunk_count: number | null;
  outcome: "created" | "updated" | "unchanged" | null;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
  stages: IngestionStageTiming[];
};

export type LocalSourceFile = ApiMeta & {
  name: string | null;
  can_reveal: boolean;
  reason?:
    | "not_registered"
    | "demo_source"
    | "root_unconfigured"
    | "file_unavailable"
    | "host_unavailable"
    | null;
};

export type SourceRevealResponse = ApiMeta & {
  status: "revealed";
};

export type ConfigurationDocument = ApiMeta & {
  scope: "application";
  yaml: string;
  revision: string;
  exists: boolean;
  activation: "active" | "requires_restart";
  max_bytes: 65536;
  effective_default_language: "en" | "ru";
  deployment_overrides: "default_language"[];
};

export type ConfigurationIssue = {
  message: string;
  path: string | null;
  line: number | null;
  column: number | null;
};

export type ConfigurationValidation = ApiMeta & {
  valid: boolean;
  errors: ConfigurationIssue[];
  warnings: string[];
};
