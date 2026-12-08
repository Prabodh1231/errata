// The visual vocabulary: node labels (colour + shape), severities and step states.
// One place, so every screen paints the same thing the same way.
import type { Severity, StepState } from './rows.ts';

export type Shape = 'circle' | 'square' | 'diamond' | 'hexagon' | 'dot';

export interface LabelStyle {
  label: string;
  /** Plural noun for legends and lists. */
  plural: string;
  colour: string;
  shape: Shape;
  /** Radius in the force graph. */
  r: number;
}

// Hues: the light steps of the validated categorical palette (eight slots; adjacent
// pairs pass on white). Decision takes a deeper magenta for contrast. No eight hues
// separate in every pair, so identity never rests on colour alone: each label also has
// its own shape, every node is captioned, and a legend sits under every drawing.
// Structural labels are neutral and carry a distinct shape.
export const LABELS: Record<string, LabelStyle> = {
  Application: { label: 'Application', plural: 'Applications', colour: '#f2a600', shape: 'square', r: 13 },
  Student: { label: 'Student', plural: 'Students', colour: '#257de0', shape: 'circle', r: 10 },
  Employee: { label: 'Employee', plural: 'Employees', colour: '#00b894', shape: 'circle', r: 10 },
  Action: { label: 'Action', plural: 'Actions', colour: '#6a4ce2', shape: 'dot', r: 7 },
  Document: { label: 'Document', plural: 'Documents', colour: '#f47230', shape: 'square', r: 9 },
  Decision: { label: 'Decision', plural: 'Decisions', colour: '#d6338a', shape: 'diamond', r: 9 },
  Case: { label: 'Case', plural: 'Cases', colour: '#ec4647', shape: 'square', r: 11 },
  Policy: { label: 'Policy', plural: 'Policies', colour: '#008a17', shape: 'hexagon', r: 9 },
  Absence: { label: 'Absence', plural: 'Absences', colour: '#9b6b98', shape: 'circle', r: 8 },
  WorkflowStep: { label: 'Workflow step', plural: 'Workflow steps', colour: '#6f8499', shape: 'diamond', r: 7 },
  Workflow: { label: 'Workflow', plural: 'Workflows', colour: '#6f8499', shape: 'hexagon', r: 10 },
  Department: { label: 'Department', plural: 'Departments', colour: '#8a8270', shape: 'hexagon', r: 10 },
  Organization: { label: 'Organization', plural: 'Organizations', colour: '#8a8270', shape: 'square', r: 12 },
};

export const LABEL_ORDER = [
  'Application',
  'Student',
  'Employee',
  'Action',
  'Document',
  'Decision',
  'Policy',
  'Case',
  'Absence',
  'WorkflowStep',
  'Workflow',
  'Department',
  'Organization',
];

const FALLBACK: LabelStyle = { label: 'Node', plural: 'Nodes', colour: '#7d8896', shape: 'circle', r: 8 };

export const labelStyle = (label: string | null | undefined): LabelStyle =>
  (label && LABELS[label]) || { ...FALLBACK, label: label ?? 'Node' };

const APP_PREFIX = /^(SCH|REF|HST|TRN|BON|REV)-\d/;

/** The label a domain id belongs to, from its prefix (ids are globally unique, prefix tells the label). */
export function labelOfId(id: string): string {
  if (APP_PREFIX.test(id)) return 'Application';
  if (/^WF-[A-Z]+-\d+$/.test(id)) return 'WorkflowStep';
  if (id.startsWith('WF-')) return 'Workflow';
  const prefix = id.split('-')[0];
  return (
    {
      ORG: 'Organization',
      DEP: 'Department',
      EMP: 'Employee',
      STU: 'Student',
      CASE: 'Case',
      ACT: 'Action',
      DOC: 'Document',
      DEC: 'Decision',
      POL: 'Policy',
      ABS: 'Absence',
    }[prefix] ?? 'Node'
  );
}

export const isApplicationId = (id: string) => APP_PREFIX.test(id);

// ---- severities ----

export const SEVERITY_ORDER: Severity[] = ['high', 'medium', 'info'];

export const SEVERITY_WORDS: Record<Severity, { label: string; heading: string; hint: string }> = {
  high: { label: 'High', heading: 'High: flag for review', hint: 'A rule in the graph is not met.' },
  medium: { label: 'Medium', heading: 'Medium: worth a look', hint: 'Timing or record-keeping does not line up.' },
  info: { label: 'Info', heading: 'Context', hint: 'Recorded and explained; not a problem on its own.' },
};

// ---- workflow step states ----

export const STATE_WORDS: Record<StepState, { label: string; hint: string }> = {
  DONE: { label: 'Done', hint: 'Recorded within the step SLA' },
  DONE_LATE: { label: 'Late', hint: 'Recorded after the step SLA' },
  OUT_OF_ORDER: { label: 'Out of order', hint: 'Recorded before an earlier required step' },
  SKIPPED: { label: 'Skipped', hint: 'Required, no record, and a later step was recorded' },
  WAITING: { label: 'Waiting', hint: 'The open file is at this step, within its SLA' },
  OVERDUE: { label: 'Overdue', hint: 'The open file is at this step, past its SLA' },
  NOT_REACHED: { label: 'Not reached', hint: 'Required, but the file never got here' },
  NOT_REQUIRED: { label: 'Not required', hint: 'This step does not apply to this file' },
};

export const STATE_ORDER: StepState[] = [
  'DONE',
  'DONE_LATE',
  'OUT_OF_ORDER',
  'SKIPPED',
  'WAITING',
  'OVERDUE',
  'NOT_REACHED',
  'NOT_REQUIRED',
];

/** Application status words. */
export const STATUS_TONE: Record<string, 'ok' | 'warn' | 'alert' | 'wait' | 'idle'> = {
  SUBMITTED: 'wait',
  IN_PROGRESS: 'wait',
  RETURNED: 'warn',
  APPROVED: 'ok',
  COMPLETED: 'ok',
  REJECTED: 'alert',
  WITHDRAWN: 'idle',
  OPEN: 'wait',
  RESOLVED: 'ok',
};

export const TYPE_WORDS: Record<string, string> = {
  SCHOLARSHIP: 'Scholarship',
  FEE_REFUND: 'Fee refund',
  HOSTEL: 'Hostel allotment',
  TRANSCRIPT: 'Transcript',
  BONAFIDE: 'Bonafide certificate',
  REEVALUATION: 'Re-evaluation',
};

export const ROLE_WORDS: Record<string, string> = {
  CLERK: 'Clerk',
  OFFICER: 'Officer',
  ACCOUNTANT: 'Accountant',
  HEAD: 'Head',
  DEPUTY_REGISTRAR: 'Deputy Registrar',
  REGISTRAR: 'Registrar',
  STUDENT: 'Student',
};

/** "IN_PROGRESS" -> "In progress"; known words first. */
export function words(code: string | null | undefined): string {
  if (!code) return '—';
  if (TYPE_WORDS[code]) return TYPE_WORDS[code];
  if (ROLE_WORDS[code]) return ROLE_WORDS[code];
  const s = code.replace(/_/g, ' ').toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

// ---- node shapes ----

/** SVG path data for a node shape of radius `r`, centred on 0,0. */
export function shapeD(shape: Shape, r: number): string {
  switch (shape) {
    case 'square': {
      const a = r * 0.88;
      const c = a * 0.3;
      return (
        `M${-a + c},${-a} H${a - c} Q${a},${-a} ${a},${-a + c} V${a - c} Q${a},${a} ${a - c},${a} ` +
        `H${-a + c} Q${-a},${a} ${-a},${a - c} V${-a + c} Q${-a},${-a} ${-a + c},${-a} Z`
      );
    }
    case 'diamond': {
      const d = r * 1.18;
      return `M0,${-d} L${d},0 L0,${d} L${-d},0 Z`;
    }
    case 'hexagon': {
      const pts = Array.from({ length: 6 }, (_, i) => {
        const a = (Math.PI / 3) * i + Math.PI / 6;
        return `${(Math.cos(a) * r * 1.08).toFixed(2)},${(Math.sin(a) * r * 1.08).toFixed(2)}`;
      });
      return `M${pts.join(' L')} Z`;
    }
    default:
      return `M${-r},0 A${r},${r} 0 1,0 ${r},0 A${r},${r} 0 1,0 ${-r},0 Z`;
  }
}
