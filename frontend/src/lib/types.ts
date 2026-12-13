export type JobStatus =
  | "SUBMITTED" | "ANALYZING" | "TWIN_CREATED" | "REPRODUCING" | "FIX_GENERATED" | "TESTING" | "VERIFIED"
  | "NEEDS_INVESTIGATION" | "FAILED" | "WAITING_FOR_APPROVAL" | "APPROVED" | "REJECTED" | "PR_CREATED" | "COMPLETED";

export interface User {
  id: number; email: string; full_name: string; company: string; role: "customer" | "admin";
  is_active: boolean; email_verified: boolean; created_at: string; last_login_at: string | null;
  phone?: string | null; notify_sms?: boolean; notify_whatsapp?: boolean; whatsapp_free_ready?: boolean;
}

export interface Project {
  id: number; name: string; description: string; language: string; framework: string; source_type: string;
  github_repo: string | null; github_branch: string | null; is_demo: boolean; file_count: number; total_lines: number;
  nightly_patch_enabled: boolean; nightly_patch_hour: number; last_patch_run_at: string | null; created_at: string;
  has_source: boolean; job_count?: number; owner_email?: string;
  retention_policy: string; encrypted_at_rest: boolean; data_deleted_at: string | null;
}

export interface ScanSummary {
  id: number; project_id: number; project_name: string | null; job_id: string | null; scan_type: string; status: string;
  risk_level: string; counts: Record<string, number>; tools_run: string[];
  tools_unavailable: { tool: string; reason: string }[];
  recommended_upgrades: { package: string; current: string; target: string; advisories: string[]; severity: string; file: string }[];
  created_at: string; findings?: Finding[];
}

export interface Finding {
  category: string; rule: string; severity: string; file: string; line: number; title: string; detail: string;
  tool: string; recommendation: string; package?: string; installed?: string; fixed_in?: string;
}

export interface JobSummary {
  id: string; job_type: "repair" | "security_patch"; status: JobStatus; progress: number; project_id: number;
  project_name: string | null; issue_id: number | null; title: string; severity: string; category: string;
  ai_provider: string; demo_mode: boolean; runner: string; created_at: string; updated_at: string;
  finished_at: string | null; duration_seconds: number | null; pr_url: string | null; owner_email?: string;
  error_message?: string | null;
}

export interface JobEvent {
  id: number; status: string; stage: string; level: "info" | "success" | "warning" | "error"; message: string;
  details: Record<string, any>; created_at: string;
}

export interface TestRun {
  id: number; phase: "before" | "after"; suite: "reproduction" | "regression"; outcome: string; total: number;
  passed: number; failed: number; errors: number; duration_seconds: number; exit_code: number; executed: boolean;
  tests: { name: string; classname: string; outcome: string; time: number; message: string }[]; log: string;
}

export interface Twin {
  twin_id: string; runner: string; image: string; status: string; cpu_limit: string; memory_limit: string;
  network: string; timeout_seconds: number; files_copied: number; files_excluded: string[];
  mocks: { dependency: string; kind: string; replacement: string; used_in: string[] }[];
  synthetic_env_keys: string[]; created_at: string; expires_at: string | null; destroyed_at: string | null;
  deletion_record: Record<string, any>; job_id?: string;
}

export interface Analysis {
  provider: string; model: string; is_mock: boolean; error_summary: string; root_cause: string; explanation: string;
  affected_files: string[]; affected_functions: string[]; proposed_solution: string; potential_risks: string[];
  recommended_tests: string[]; complexity: string; confidence: number; verified_by_tests: boolean;
}

export interface Report {
  id: number; status: string; summary: string; checks: { name: string; passed: boolean; detail?: string; info?: boolean }[];
  repro_before: string; repro_after: string; regression_before: Record<string, any>; regression_after: Record<string, any>;
  modified_files: string[]; reproduction_test: string; signature: string; created_at: string;
}

export interface Issue {
  id: number; project_id: number; title: string; description: string; error_log: string; repro_test?: string; severity: string;
  category: string; tier: string; attachments: { name: string; size: number; kind: string }[]; created_at: string;
}

export interface JobDetail extends JobSummary {
  issue: Issue | null; ai_model: string; error_message: string | null; investigation_notes: string | null;
  security_warnings: { file: string; severity: string; title: string; detail: string }[];
  injection_findings: { source: string; line: number; rule: string; severity: string; snippet: string; action: string }[];
  localization: Localization | null;
  repair_search: RepairSearch | null;
  quality: QualityReport | null;
  pr_number: number | null; pr_branch: string | null; pr_state: string | null; commit_sha: string | null;
  started_at: string | null; events: JobEvent[]; analysis: Analysis | null; twin: Twin | null;
  code_changes: { file_path: string; diff: string; before: string; after: string; lines_added: number; lines_removed: number }[];
  test_results: TestRun[]; report: Report | null; approvals: { decision: string; feedback: string; created_at: string }[];
  has_patch: boolean;
  invoice: Invoice | null;
  delivery: { tier: string; tier_label: string; reproduced_at: string | null; promised_by: string | null; delivered_at: string | null; on_time: boolean | null };
}

export interface Notification { id: number; kind: string; title: string; message: string; link: string | null; read: boolean; created_at: string }

export interface Scenario {
  key: string; number: number; label: string; title: string; category: string; severity: string; tier: string;
  description: string; error_log: string;
}

export interface SystemInfo {
  ai_provider: "llm" | "mock"; ai_model: string; demo_mode: boolean; task_backend: string;
  twin_runner: { configured: string; docker_available: boolean; twin_image_present: boolean; local_sandbox_for_uploads: boolean };
  limits: Record<string, number>;
  payment_mode: "razorpay" | "test"; support: { name: string; email: string; whatsapp?: string | null };
  google_client_id?: string | null;
  messaging?: { sms: boolean; whatsapp: boolean };
  email: { enabled: boolean; require_verification: boolean };
}

export interface Invoice {
  id: number; number: string; job_id: string; tier: string; tier_label: string; currency: string; list_amount: number;
  discount_amount: number; amount_due: number; discount_reason: string; promised_by: string | null; delivered_at: string | null;
  on_time: boolean; status: "pending" | "paid" | "waived"; payment_mode: "razorpay" | "test" | "prepaid" | "coupon"; provider_payment_id: string | null;
  paid_at: string | null; created_at: string; title?: string; owner_email?: string; coupon_code?: string | null; coupon_discount?: number;
}
export interface Pricing {
  currency: string; payment_mode: "razorpay" | "test";
  tiers: { tier: string; label: string; hours: number; price: number }[]; rules: string[];
  support: { name: string; email: string };
}

export interface BugRegion {
  rank: number; file: string; function: string; kind: string; start: number; end: number; score: number;
  stack_trace_hit: boolean; suspicious_lines: { line: number; score: number }[];
  code: { line: number; text: string; score: number | null }[];
}

export interface Localization {
  status: "ok" | "no_failing_test" | "no_coverage"; formula: string; failing_tests: number; passing_tests: number;
  regions: BugRegion[]; functions: { file: string; function: string; score: number }[];
  top_lines: { file: string; line: number; score: number }[]; app_lines_total: number;
  lines_executed_by_failing: number; isolated_lines: number; reduction_pct: number; duration_ms: number; message: string;
  context_chars_full?: number; context_chars_focused?: number;
}

export interface SearchAttempt {
  n: number; file: string; line: number; pattern: string; before: string; after: string; result?: string;
  behaviour_change?: number; report_overlap?: number; chosen?: boolean;
}
export interface RepairSearch {
  tried: number; generated: number; seconds: number; stopped: string; attempts: SearchAttempt[];
  alternatives: SearchAttempt[];
  confidence?: "high" | "low" | ""; confidence_reasons?: string[]; site_probes?: { tested: number; also_pass: string[] };
  fix?: { file: string; line: number; function: string; pattern: string; pattern_title: string; before: string; after: string; suspiciousness: number };
}
export interface QualityReport {
  version: number; generated_at: string; engine: string; cost_inr: number | null;
  defect: { odc_type: string; ieee1044_type: string; cwe: { id: string; name: string } | null; severity: string; category: string; location: string; pattern: string | null };
  root_cause: string;
  change: { files: string[]; lines_added: number; lines_removed: number; complexity: { file: string; function: string; before: number | null; after: number | null }[] };
  verification: { reproduction_before: string; reproduction_after: string; regression_passed: number; regression_total: number; newly_broken: string[]; pre_existing_failures: string[] };
  static_analysis: { ran: boolean; tools: string[]; unavailable: { tool: string; reason: string }[]; new_findings: any[]; resolved_findings: any[]; error?: string };
  style: { name: string; passed: boolean }[];
  standards: { standard: string; characteristic: string; evidence: string; met: boolean }[];
  checklist: { item: string; met: boolean | null }[];
  verdict: string; commit_message: string; pr_description: string; regression_test: string;
}
