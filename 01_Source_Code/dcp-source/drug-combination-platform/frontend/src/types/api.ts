/** Types mirroring the backend's response contracts.
 *
 * These are written by hand against the live OpenAPI responses rather than
 * generated, so every optional field reflects something the backend genuinely
 * omits — which matters here, because a missing field usually means "this
 * evidence does not exist", and the UI has to render that state deliberately.
 */

export type EvidenceGrade =
  | 'human_clinical'
  | 'human_observational'
  | 'animal_in_vivo'
  | 'in_vitro'
  | 'computational_prediction'
  | 'mechanistic_hypothesis'
  | 'no_evidence';

export type ConcernLevel = 'significant' | 'concern' | 'monitor' | 'informational' | 'none';

export type AnalysisStatus = 'queued' | 'running' | 'completed' | 'failed';

export type StageState = 'pending' | 'running' | 'completed' | 'skipped' | 'failed';

export type SummaryCategory =
  | 'promising_evidence_profile'
  | 'further_investigation_required'
  | 'significant_concerns_identified'
  | 'insufficient_evidence';

export interface Provenance {
  source_type: string;
  source_name: string;
  identifier: string | null;
  url: string | null;
  title: string | null;
  publication_date: string | null;
  study_type: string | null;
  experimental_model: string | null;
  retrieved_at: string | null;
}

export interface DoseContext {
  description: string | null;
  dose_a: string | null;
  dose_b: string | null;
  concentration: string | null;
  route: string | null;
  duration: string | null;
}

export interface EvidenceItem {
  id: string;
  statement: string;
  grade: EvidenceGrade;
  provenance: Provenance;
  dose_context: DoseContext | null;
  direction: string | null;
  quantitative_effect: string | null;
  limitations: string[];
  tags: string[];
  relevance: number | null;
}

export interface Finding {
  id: string;
  module: string;
  headline: string;
  detail: string;
  grade: EvidenceGrade;
  evidence_ids: string[];
  concern_level: ConcernLevel;
  mechanism: string | null;
  conflicts_with: string[];
}

export interface ModuleResult {
  module: string;
  display_name: string;
  findings: Finding[];
  evidence: EvidenceItem[];
  evidence_gaps: string[];
  recommended_investigations: string[];
  detail: Record<string, unknown>;
  inconclusive: boolean;
}

export interface SourceStatus {
  source: string;
  status: 'ok' | 'unavailable' | 'empty' | 'disabled' | string;
  detail: string | null;
  records_returned: number;
  latency_ms: number | null;
}

export interface FormAnnotation {
  raw_input: string;
  base_name: string;
  salt_or_hydrate: string | null;
  stereochemistry: string | null;
  notes: string[];
}

export interface Ingredient {
  query: string;
  resolved: boolean;
  preferred_name: string | null;
  form: FormAnnotation;
  smiles: string | null;
  canonical_smiles: string | null;
  inchikey: string | null;
  molecular_formula: string | null;
  molecular_weight: number | null;
  scaffold: string | null;
  descriptors: Record<string, number> | null;
  structure_source: string | null;
  pubchem_cid: string | null;
  chembl_id: string | null;
  synonyms: string[];
  therapeutic_class: string | null;
  mechanism: string | null;
  targets: { name: string; action?: string; [k: string]: unknown }[];
  pathways: string[];
  indications: string[];
  cyp: {
    substrate: string[];
    inhibitor: { enzyme: string; strength: string }[];
    inducer: { enzyme: string; strength: string }[];
  };
  transporters: { substrate: string[]; inhibitor: string[] };
  pd_effects: string[];
  adverse_effects: { effect: string; organ_system: string }[];
  formulation: Record<string, unknown>;
  narrow_therapeutic_index: boolean;
  activation_dependent_on: string[];
  metabolism_notes: string | null;
  max_phase: number | null;
  first_approval: number | null;
  catalogue_key: string | null;
  sources_used: string[];
  source_statuses: SourceStatus[];
  unresolved_reason: string | null;
  missing_information: string[];
}

export interface EndpointPrediction {
  endpoint: string;
  label: string;
  assay_description?: string;
  probability: number | null;
  calibrated: boolean;
  threshold: number | null;
  flagged_active: boolean | null;
  model_family: string;
  model_version: string;
  test_auprc: number | null;
  test_auprc_baseline: number | null;
  test_auroc: number | null;
  test_mcc: number | null;
  in_applicability_domain: boolean;
  max_train_similarity: number | null;
  applicability_note: string | null;
  measured_in_training_data: boolean;
  measured_value: number | null;
  measured_note: string | null;
  interpretation: string | null;
  confidence_note?: string | null;
}

export interface IndividualToxicity {
  ingredient: string;
  has_structure: boolean;
  narrow_therapeutic_index: boolean;
  documented_adverse_effects: { effect: string; organ_system: string }[];
  organ_systems_affected: string[];
  model_predictions: EndpointPrediction[];
  model_summary: {
    n_endpoints_evaluated: number;
    n_flagged_active: number;
    n_out_of_applicability_domain: number;
    n_recalled_from_training_data: number;
    note: string;
  } | null;
  structural_alerts: { alert: string; description?: string; smarts?: string; note?: string }[];
  note: string;
}

export interface ToxicityDetail {
  individual_a: IndividualToxicity;
  individual_b: IndividualToxicity;
  combination_specific: {
    status: string;
    established: boolean;
    documented_pair_facts: number;
    retrieved_combination_records: number;
    retrieved_experimental_records: number;
    model_available: boolean;
    model_unavailable_reason: string;
    note: string;
  };
  shared_profile: {
    shared_organ_systems: string[];
    organ_systems_a_only: string[];
    organ_systems_b_only: string[];
    shared_effect_axes: {
      key?: string;
      label: string;
      organ_system?: string;
      concern?: string;
      [k: string]: unknown;
    }[];
    note: string;
  };
  separation_guarantee: string;
}

export interface AssessmentDimension {
  key: string;
  label: string;
  status: string;
  headline: string;
  governing_grade: EvidenceGrade;
  governing_grade_display: string;
  best_available_grade: EvidenceGrade | null;
  best_available_grade_display: string | null;
  finding_ids: string[];
  n_findings: number;
  gaps: string[];
  detail: Record<string, unknown>;
}

export interface AssessmentSummary {
  category: SummaryCategory;
  label: string;
  meaning: string;
  rationale: string[];
  rule_basis: string;
  disclaimer: string;
  categories: Record<string, { label: string; meaning: string }>;
}

export interface Assessment {
  dimensions: AssessmentDimension[];
  summary: AssessmentSummary;
  conflicting_findings: {
    topic?: string;
    finding_a?: string;
    finding_b?: string;
    description?: string;
    [k: string]: unknown;
  }[];
  no_single_score_rationale: string;
  recommended_investigations: string[];
}

export interface StageLogEntry {
  stage: string;
  label: string;
  status: StageState;
  duration_ms: number | null;
  error: string | null;
}

export interface RetrievalInfo {
  queries_run: { query: string; source?: string; n_results?: number; [k: string]: unknown }[];
  index_stats: {
    n_records: number;
    n_chunks: number;
    embedder: string | Record<string, unknown>;
    vector_backend: string;
    lexical_backend: string;
  };
  notes: string[];
  n_records: number;
  n_evidence: number;
}

export interface AnalysisResult {
  analysis_id: string;
  status: AnalysisStatus;
  created_at: string;
  completed_at: string | null;
  request: {
    ingredient_a: string;
    ingredient_b: string;
    therapeutic_area: string | null;
    research_objective: string | null;
    dosage_form: string | null;
    additional_context: string | null;
  };
  ingredient_a: Ingredient | null;
  ingredient_b: Ingredient | null;
  modules: {
    therapeutic?: ModuleResult;
    pk?: ModuleResult;
    pd?: ModuleResult;
    toxicity?: ModuleResult;
    formulation?: ModuleResult;
  } | null;
  assessment: Assessment | null;
  retrieval: RetrievalInfo | null;
  source_statuses: SourceStatus[];
  stage_log: StageLogEntry[];
  provenance: {
    platform_version: string;
    featurizer_version: string;
    model_versions: Record<string, string>;
    graph_backend: string;
    vector_backend: string;
  } | null;
  error_code: string | null;
  error_message: string | null;
}

export interface StageStatus {
  key: string;
  label: string;
  weight: number;
  status: StageState;
  duration_ms: number | null;
  error: string | null;
}

export interface AnalysisStatusResponse {
  analysis_id: string;
  status: AnalysisStatus;
  progress_percent: number;
  current_stage: string | null;
  stages: StageStatus[];
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  ingredient_a_name: string | null;
  ingredient_b_name: string | null;
  error_code: string | null;
  error_message: string | null;
}

export interface AnalysisSummaryRow {
  analysis_id: string;
  status: AnalysisStatus;
  created_at: string;
  completed_at: string | null;
  ingredient_a_name: string | null;
  ingredient_b_name: string | null;
  summary_category: SummaryCategory | null;
  summary_label: string | null;
  n_findings: number;
  n_evidence: number;
  highest_concern: ConcernLevel | null;
}

export interface GraphNode {
  id: string;
  type: string;
  label: string;
  properties: Record<string, unknown>;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  type: string;
  label: string;
  grade: EvidenceGrade;
  grade_display: string;
  is_experimental: boolean;
  evidence_ids: string[];
  properties: Record<string, unknown>;
}

export interface GraphResponse {
  analysis_id: string;
  backend: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  statistics: {
    n_nodes: number;
    n_edges: number;
    nodes_by_type: Record<string, number>;
    edges_by_type: Record<string, number>;
    edges_by_evidence_grade: Record<string, number>;
    [k: string]: unknown;
  };
  legend?: Record<string, string>;
}

export interface EvidenceListItem {
  evidence_id: string;
  statement: string;
  grade: EvidenceGrade;
  is_experimental: boolean;
  about_combination: boolean;
  source_type: string;
  source_name: string;
  identifier: string | null;
  url: string | null;
  title: string | null;
  publication_date: string | null;
  study_type: string | null;
  experimental_model: string | null;
  dose_context: DoseContext | null;
  limitations: string[];
  tags: string[];
  modules: string[];
  relevance: number | null;
}

export interface EvidenceResponse {
  analysis_id: string;
  total: number;
  returned: number;
  filters_applied: Record<string, unknown>;
  available_filters: { grades: EvidenceGrade[]; source_types: string[]; tags: string[] };
  items: EvidenceListItem[];
}

export interface ModelEndpointStatus {
  endpoint: string;
  model_family: string;
  model_version: string;
  label: string;
  test_auprc: number | null;
  test_auprc_baseline: number | null;
  test_auroc: number | null;
  test_mcc: number | null;
  test_n: number | null;
  split_strategy: string;
  loaded: boolean;
}

export interface ModelsStatus {
  featurizer_version: string;
  artifacts_dir: string;
  n_endpoints_available: number;
  endpoints: ModelEndpointStatus[];
  load_errors: Record<string, string>;
  training_summary: {
    generated_at?: string;
    random_seed?: number;
    environment?: Record<string, string>;
    protocol?: Record<string, string>;
    n_trained?: number;
    n_skipped?: number;
    trained_endpoints?: Record<string, unknown>[];
    skipped_endpoints?: Record<string, unknown>[];
  } | null;
  combination_capability: { available: boolean; reason: string; [k: string]: unknown };
}

export interface DashboardResponse {
  platform: {
    name: string;
    version: string;
    environment: string;
    purpose: string;
    scope_limits: string[];
  };
  counts: {
    total_analyses: number;
    completed_analyses: number;
    failed_analyses: number;
    in_progress_analyses: number;
    evidence_items: number;
    combination_specific_evidence: number;
  };
  recent_analyses: AnalysisSummaryRow[];
  recent_pairs: {
    analysis_id: string;
    a: string;
    b: string;
    status: string;
    summary_label: string | null;
    created_at: string;
  }[];
  models: ModelsStatus;
  evidence_index?: Record<string, unknown>;
  external_sources?: Record<string, unknown>;
  health?: Record<string, unknown>;
}

export interface HealthResponse {
  status: string;
  version: string;
  environment: string;
  checked_at: string;
  components: Record<string, { status: string; detail?: string; [k: string]: unknown }>;
  [k: string]: unknown;
}

export interface Suggestion {
  key: string;
  name: string;
  matched_on: string;
  therapeutic_class: string;
  source: string;
}

export interface ResolveResponse {
  ingredient: Ingredient;
  [k: string]: unknown;
}

export interface ResolvePairResponse {
  a: Ingredient;
  b: Ingredient;
  distinct: boolean;
  conflict: string | null;
  [k: string]: unknown;
}

export interface ReferenceMetadata {
  evidence_grades: { value: EvidenceGrade; display: string; rank: number; is_experimental: boolean }[];
  source_types: string[];
  assessment_dimensions: { key: string; label: string; module: string | null }[];
  summary_categories: Record<string, { label: string; meaning: string }>;
  rationale_categories: Record<string, { label: string; meaning: string }>;
  [k: string]: unknown;
}

export interface ApiError {
  code: string;
  message: string;
  detail?: Record<string, unknown> | null;
  request_id?: string | null;
}
