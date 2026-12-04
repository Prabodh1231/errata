// Write a synthetic exam-cycle seed (~2.5k nodes, ~8k relationships) for load benchmarks.
//   node web/scripts/gen-synthetic-seed.mjs [out=web/public/data/synthetic.seed.json]
import { writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const out = process.argv[2] ?? fileURLToPath(new URL('../public/data/synthetic.seed.json', import.meta.url));

let state = 42;
const rand = () => ((state = (state * 1103515245 + 12345) % 2147483648) / 2147483648);
const pick = (arr) => arr[Math.floor(rand() * arr.length)];

const nodes = [];
const relationships = [];
const add = (label, properties) => {
  nodes.push({ id: nodes.length, labels: [label], properties });
  return nodes.length - 1;
};
const rel = (type, start_node, end_node, properties = {}) =>
  relationships.push({ id: relationships.length, type, start_node, end_node, properties });

const rooms = Array.from({ length: 20 }, (_, i) => add('Room', { code: `R${100 + i}`, capacity: 40 + (i % 5) * 20 }));
const topics = Array.from({ length: 80 }, (_, i) => add('Topic', { name: `topic-${i}`, area: pick(['algo', 'math', 'systems', 'theory']) }));
const courses = Array.from({ length: 60 }, (_, i) => add('Course', { code: `C${1000 + i}`, title: `Course ${i}`, credits: 3 + (i % 3) }));
const exams = courses.flatMap((c, i) => [0, 1].map((k) => {
  const e = add('Exam', { code: `C${1000 + i}-${k ? 'RESIT' : 'MAIN'}`, session: '2026W', durationMin: 120 + k * 30 });
  rel('HAS_EXAM', c, e);
  rel('HELD_IN', e, pick(rooms), { slot: Math.floor(rand() * 20) });
  return e;
}));
const questions = exams.flatMap((e) => Array.from({ length: 5 }, (_, n) => {
  const q = add('Question', { number: n + 1, marks: 5 + Math.floor(rand() * 16), text: `Question ${n + 1} of exam ${e}` });
  rel('CONTAINS', e, q, { order: n + 1 });
  rel('ON_TOPIC', q, pick(topics));
  rel('ON_TOPIC', q, pick(topics));
  return q;
}));
const errata = Array.from({ length: 120 }, (_, i) => {
  const r = add('Erratum', { text: `Correction ${i}`, severity: pick(['minor', 'major', 'critical']), filedAt: `2026-01-${String(1 + (i % 28)).padStart(2, '0')}` });
  rel('CORRECTS', r, pick(questions));
  return r;
});
for (let i = 0; i < 80; i++) rel('PREREQ', pick(topics), pick(topics));
const students = Array.from({ length: 1560 }, (_, i) => add('Student', { sid: `S${100000 + i}`, cohort: 2023 + (i % 4) }));
for (const s of students) {
  for (let k = 0; k < 3; k++) rel('ENROLLED_IN', s, pick(courses), { grade: Math.floor(rand() * 100) });
  if (rand() < 0.8) rel('FLAGGED', s, pick(errata));
}

writeFileSync(out, JSON.stringify({ format: 'errata-seed/v1', nodes, relationships, schema: [
  'CREATE INDEX exam_code IF NOT EXISTS FOR (e:Exam) ON (e.code)',
  'CREATE INDEX student_sid IF NOT EXISTS FOR (s:Student) ON (s.sid)',
] }));
console.log(`${out}: ${nodes.length} nodes, ${relationships.length} relationships`);
