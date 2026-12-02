export const meta = {
  name: 'fresh-misses-blind-reading',
  description: 'Three blind judges read the 33 fresh-test misses against the frozen v2.1 codebook',
  phases: [{ title: 'Judge', detail: 'three independent readings, codes shown as X and Y' }],
}

const CODEBOOK = '<project-root>/config/prompts/codebook_v2_1_prompt.md'
const SCHEMA = {
  type: 'object',
  properties: {
    cases: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          case: { type: 'string' },
          rules_code: { type: 'string', description: 'The code V01-V23 the written rules give' },
          verdict: { type: 'string', enum: ['X', 'Y', 'neither', 'ambiguous'] },
          rule: { type: 'string', description: 'Rule number(s) or cover text relied on' },
          reason: { type: 'string', description: 'At most 40 words' },
        },
        required: ['case', 'rules_code', 'verdict', 'rule', 'reason'],
      },
    },
  },
  required: ['cases'],
}

const LENSES = [
  { key: 'literal', text: 'Apply the rules in the order the codebook tells you to apply them, literally, as a careful rater with only this codebook would.' },
  { key: 'advocate', text: 'For each case, first make the strongest argument from the codebook text for X, then for Y; then decide which the written rules actually give.' },
  { key: 'strict', text: 'Be strict about ambiguity: mark a case ambiguous whenever the written rules, read fairly, do not clearly settle it between X and Y, and say which words are unclear.' },
]

const caseList = args.map(c => `${c.case} | ${c.text} | X=${c.X} | Y=${c.Y}`).join('\n')

const prompt = lens => `You are judging which code a written labeling codebook gives to each of 33 institutional affiliation strings.

Read the whole codebook first: ${CODEBOOK}
It holds the 23 codes (V01-V23) with what each covers, the decision rules 1-7 and "Reading the text". Read that file only. Do not open any other file in the repository (nothing under data/, outputs_v2/, docs/, Reports/ or scripts/), and do not search for these strings: the judgment must rest on the codebook text and the affiliation text alone.

Each case shows two candidate codes, X and Y. Nothing tells you where either came from; do not guess.
For each case: apply the written rules to the affiliation text, decide the code the rules give (any of V01-V23), then give a verdict:
- X: the rules give X.
- Y: the rules give Y.
- neither: the rules give a third code (put it in rules_code).
- ambiguous: the written rules, read fairly, support both X and Y, or are silent so that either is defensible (put your best reading in rules_code).
Cite the rule numbers or cover text you rely on. Use no outside knowledge about an organization beyond what the codebook's "Reading the text" allows.

${lens}

Cases (case | affiliation | X | Y):
${caseList}

Return all 33 cases.`

phase('Judge')
const results = await parallel(LENSES.map(l => () =>
  agent(prompt(l.text), { label: `judge:${l.key}`, phase: 'Judge', schema: SCHEMA, effort: 'high' })
    .then(r => ({ lens: l.key, cases: r ? r.cases : null }))
))
return results.filter(Boolean)
