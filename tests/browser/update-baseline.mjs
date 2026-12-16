// Writes accessibility-baseline.json from the files that the last test run left
// in observed/. Places that the run did not visit keep their entries.
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';

const file = new URL('accessibility-baseline.json', import.meta.url);
const directory = new URL('observed/', import.meta.url);
const current = JSON.parse(readFileSync(file, 'utf8'));
const runs = readdirSync(directory)
  .filter((name) => name.endsWith('.json'))
  .map((name) => JSON.parse(readFileSync(new URL(name, directory), 'utf8')));
const visited = new Set(runs.map(({ place }) => place));

const entries = [];
for (const [rule, selectors] of Object.entries(current.violations)) {
  for (const [selector, places] of Object.entries(selectors)) {
    entries.push(...places.filter((place) => !visited.has(place)).map((place) => [rule, selector, place]));
  }
}
for (const { place, findings } of runs) {
  entries.push(...findings.map(({ rule, selector }) => [rule, selector, place]));
}

const violations = {};
for (const [rule, selector, place] of entries.sort((a, b) => (a.join('\n') < b.join('\n') ? -1 : 1))) {
  violations[rule] ??= {};
  violations[rule][selector] ??= [];
  violations[rule][selector].push(place);
}
writeFileSync(file, JSON.stringify({ ...current, violations }, null, 2) + '\n');
console.log(`${entries.length} known violations in ${new Set(entries.map(([, , place]) => place)).size} places`);
