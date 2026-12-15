import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';

/** rule -> selector -> places ("site/page@viewport") where the violation is known. */
export type Baseline = Record<string, Record<string, string[]>>;

export interface Finding {
  rule: string;
  selector: string;
}

const baseline: Baseline = JSON.parse(
  readFileSync(new URL('../accessibility-baseline.json', import.meta.url), 'utf8'),
).violations;

/** WCAG 2.2 level A and AA, which includes the 2.0 and 2.1 rules. */
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

/** Takes out the parts of a selector that change with every build or request. */
export function stableSelector(selector: string): string {
  return selector
    .replace(/\/_assets\/[0-9a-f]{32}\//g, '/_assets/*/')
    .replace(/(_[0-9a-f]{10})(?=\.(?:webp|png|jpe?g|svg|avif))/g, '_*')
    .replace(/\?\d{9,}/g, '')
    .replace(/cHash(=|%3D)[0-9a-f]+/g, 'cHash$1*');
}

export async function findViolations(page: Page, within?: string): Promise<Finding[]> {
  const axe = new AxeBuilder({ page }).withTags(TAGS);
  const { violations } = await (within ? axe.include(within) : axe).analyze();
  const findings = new Map<string, Finding>();
  for (const { id: rule, nodes } of violations) {
    for (const { target } of nodes) {
      const selector = stableSelector(target.flat().join(' >>> '));
      findings.set(`${rule} ${selector}`, { rule, selector });
    }
  }
  return [...findings.values()];
}

/** Keeps what was found, for update-baseline.mjs and as an artifact of the CI run. */
export function recordFindings(place: string, findings: Finding[]): void {
  const directory = new URL('../observed/', import.meta.url);
  mkdirSync(directory, { recursive: true });
  writeFileSync(
    new URL(`${place.replace(/\W+/g, '-')}.json`, directory),
    JSON.stringify({ place, findings }, null, 2),
  );
}

const byText = (a: string, b: string) => a.localeCompare(b, 'en');

export function compareWithBaseline(place: string, findings: Finding[]) {
  const known = new Set<string>();
  for (const [rule, selectors] of Object.entries(baseline)) {
    for (const [selector, places] of Object.entries(selectors)) {
      if (places.includes(place)) {
        known.add(`${rule}: ${selector}`);
      }
    }
  }
  const found = new Set(findings.map(({ rule, selector }) => `${rule}: ${selector}`));
  return {
    added: [...found].filter((entry) => !known.has(entry)).sort(byText),
    fixed: [...known].filter((entry) => !found.has(entry)).sort(byText),
  };
}
