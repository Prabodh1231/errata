// Row shapes of the named queries in public/data/queries.json (src/tracegraph/queries.py).
// Column names are the contract in docs/design.md section 5; the UI only reads these.

export type Severity = 'high' | 'medium' | 'info';

export type StepState =
  | 'DONE'
  | 'DONE_LATE'
  | 'OUT_OF_ORDER'
  | 'SKIPPED'
  | 'WAITING'
  | 'OVERDUE'
  | 'NOT_REACHED'
  | 'NOT_REQUIRED';

/** 1. dashboard_kpis */
export interface Kpis {
  applications: number;
  open_applications: number;
  overdue_applications: number;
  completed_applications: number;
  rejected_applications: number;
  open_cases: number;
  cases: number;
  actions: number;
  documents: number;
  employees: number;
  departments: number;
  median_days_to_close: number | null;
}

/** 2. department_load */
export interface DepartmentLoad {
  dept_id: string;
  department: string;
  employees: number;
  open_items: number;
  overdue_items: number;
  completed_steps: number;
  avg_step_days: number | null;
  late_steps: number;
}

/** 3. bottleneck_employees */
export interface BottleneckEmployee {
  emp_id: string;
  name: string;
  role: string;
  dept_id: string;
  department: string;
  holding: number;
  overdue: number;
  oldest_days: number | null;
  app_ids: string[];
  absent_uncovered: boolean | number | null;
}

/** 4. bottleneck_steps */
export interface BottleneckStep {
  workflow_id: string;
  workflow: string;
  step_id: string;
  step_code: string;
  step_name: string;
  dept_id: string | null;
  department: string | null;
  sla_days: number;
  completed: number;
  avg_days: number | null;
  max_days: number | null;
  late: number;
  waiting_now: number;
  waiting_overdue: number;
}

/** 5. findings */
export interface Finding {
  app_id: string;
  code: string;
  severity: Severity;
  title: string;
  detail: string;
  evidence_ids: string[] | null;
  employee_ids: string[] | null;
  policy_id: string | null;
  at: string | null;
}

/** 6. finding_patterns */
export interface FindingPattern {
  code: string;
  severity: Severity;
  title: string;
  findings: number;
  app_ids: string[];
  top_employee_id: string | null;
  top_employee_name: string | null;
  top_employee_findings: number | null;
  policy_id: string | null;
}

export interface DecisionRef {
  id: string;
  outcome: string;
  at: string;
  by_id: string | null;
  by_name: string | null;
}

/** 7. application_summary */
export interface ApplicationSummary {
  app_id: string;
  name: string;
  type: string;
  status: string;
  amount: number | null;
  submitted_at: string;
  closed_at: string | null;
  days_open: number | null;
  sla_days: number | null;
  overdue: boolean | null;
  student_id: string | null;
  student_name: string | null;
  workflow_id: string | null;
  workflow: string | null;
  waiting_step_code: string | null;
  waiting_step_name: string | null;
  holder_id: string | null;
  holder_name: string | null;
  holder_department: string | null;
  documents: string[] | null;
  decisions: DecisionRef[] | null;
  case_ids: string[] | null;
}

/** 8. application_timeline */
export interface TimelineEvent {
  action_id: string;
  at: string;
  kind: string;
  actor_id: string | null;
  actor_name: string | null;
  actor_role: string | null;
  dept_id: string | null;
  department: string | null;
  step_code: string | null;
  step_seq: number | null;
  step_name: string | null;
  from_status: string | null;
  to_status: string | null;
  reason: string | null;
  note: string | null;
  handed_to_id: string | null;
  handed_to_name: string | null;
  document_ids: string[] | null;
  decision_id: string | null;
  decision_outcome: string | null;
  gap_days: number | null;
  out_of_order: boolean | null;
  off_workflow: boolean | null;
}

/** 9. workflow_comparison */
export interface StepComparison {
  seq: number;
  step_id: string;
  step_code: string;
  step_name: string;
  role: string | null;
  dept_id: string | null;
  department: string | null;
  sla_days: number | null;
  required: boolean | null;
  state: StepState;
  action_ids: string[] | null;
  first_at: string | null;
  actor_ids: string[] | null;
  actor_names: string[] | null;
  days: number | null;
  note: string | null;
}

/** 10. application_graph */
export interface GraphEdgeRow {
  from_id: string;
  from_label: string;
  from_name: string | null;
  rel_type: string;
  to_id: string;
  to_label: string;
  to_name: string | null;
}

/** 11. shared_documents */
export interface SharedDocument {
  doc_id: string;
  name: string;
  kind: string;
  ref_no: string | null;
  holder_name: string | null;
  students: number;
  student_ids: string[];
  student_names: string[];
  app_ids: string[];
  verified_by_ids: string[];
  verified_by_names: string[];
}

/** 12. document_impact */
export interface DocumentImpact {
  app_id: string;
  student_id: string;
  student_name: string;
  uploaded_at: string | null;
  status: string;
  amount: number | null;
  verified_by_ids: string[] | null;
  verified_by_names: string[] | null;
  decision_outcomes: string[] | null;
  decided_by_names: string[] | null;
  disbursed_amount: number | null;
  disbursed_at: string | null;
  case_ids: string[] | null;
}

/** 13. uncovered_absences */
export interface UncoveredAbsence {
  absence_id: string;
  emp_id: string;
  name: string;
  department: string | null;
  kind: string;
  starts_at: string;
  ends_at: string;
  days: number | null;
  held: number;
  held_app_ids: string[] | null;
}

/** 17. node */
export interface NodeRow {
  id: string;
  label: string;
  name: string | null;
  props: Record<string, unknown>;
}

/** 18. neighbours */
export interface NeighbourRow {
  rel_type: string;
  direction: 'out' | 'in';
  other_id: string;
  other_label: string;
  other_name: string | null;
  total: number;
}

/** 19. search */
export interface SearchRow {
  id: string;
  label: string;
  name: string | null;
}

/** 20. applications */
export interface ApplicationRow {
  app_id: string;
  name: string;
  type: string;
  status: string;
  submitted_at: string;
  closed_at: string | null;
  student_name: string | null;
  amount: number | null;
}
