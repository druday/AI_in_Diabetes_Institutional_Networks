export const meta = {
  name: 'l2-rule-change-review',
  description: 'Review every string changed by the go-day L2 rule fixes (396): two readers per chunk, three judges on any change called worse',
  phases: [
    { title: 'Read', detail: 'two independent readers per chunk of 40 changed strings' },
    { title: 'Verify', detail: 'three judges on every change a reader called worse' },
  ],
}

const DIR = args.dir
const CHUNKS = args.chunks

const CONTEXT = `You are reviewing a change to the rules that clean PubMed affiliation strings into labeling units (plan step L2 of a bibliometric study). Each row is one raw string, with its units before and after the change ("||" separates units). A later step labels each unit with the domain of the institution, so each unit should be ONE complete affiliation.

What the cleaning may remove: e-mail addresses and the words that introduce them, a web address given in place of an e-mail ("Electronic address: https://twitter.com/x"), footnote markers (a leading "1", "1.", "1,", "a", "*", "†"), identifier tags (GRID, ISNI, Ringgold, ROR with their IDs), HTML codes, and "and" at a split point. Nothing else.

What the split should do: split a string at semicolons only when it holds several complete affiliations. A complete affiliation names an organization or gives a name with its city and country/state. A semicolon that separates levels of ONE affiliation ("Department of X; Y Hospital, City, Country") must not split it, and a place alone ("Boston, MA") is not an affiliation. Author initials in parentheses are not a problem.

For each row decide:
- "better": the after-units are right and the before-units were not (e.g. two affiliations were stuck in one unit, or a marker/e-mail/tag was left in);
- "worse": the after-units introduce an error (an affiliation cut into pieces that are not complete affiliations, a department cut off from the institution it belongs to, a place-only unit, or a removed word that carried content such as a street or building number);
- "same": neither version is clearly better.
Give the exact text for any "worse".`

const SCHEMA = {
  type: 'object',
  properties: {
    rows: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          string_id: { type: 'string' },
          verdict: { type: 'string', enum: ['better', 'worse', 'same'] },
          problem: { type: 'string' },
        },
        required: ['string_id', 'verdict', 'problem'],
      },
    },
  },
  required: ['rows'],
}

const LENSES = [
  'Your lens: look at each AFTER unit on its own and ask whether it is one complete affiliation that a reader could attribute to an institution.',
  'Your lens: compare BEFORE and AFTER as a whole and ask whether the change moved the string closer to one unit per real affiliation, and whether any content word was lost.',
]

const RULES = `Read ONLY the file named below (Read tool; CSV with quoted fields). Do not open anything under outputs_v2/ or data/labels_v2/. Do not change any file. Return one entry per row, string_id copied exactly.`

const results = await pipeline(
  CHUNKS,
  c => parallel(LENSES.map((lens, j) => () =>
    agent(`${CONTEXT}\n\n${lens}\n\n${RULES}\nFile: ${DIR}/${c.file} (${c.rows} rows)`,
      { label: `read:${c.file}:${j + 1}`, phase: 'Read', schema: SCHEMA })
  )).then(rs => ({ c, rs: rs.filter(Boolean) })),
  async ({ c, rs }) => {
    const maps = rs.map(r => new Map(r.rows.map(x => [x.string_id, x])))
    const ids = [...new Set(rs.flatMap(r => r.rows.map(x => x.string_id)))]
    if (ids.length !== c.rows) log(`${c.file}: ${ids.length} of ${c.rows} rows returned`)
    const flagged = ids.filter(id => maps.some(m => m.get(id) && m.get(id).verdict === 'worse'))
    let votes = []
    if (flagged.length) {
      const brief = flagged.map(id => `- ${id}: ${maps.map(m => m.get(id)).filter(x => x && x.verdict === 'worse').map(x => x.problem).join(' | ')}`).join('\n')
      votes = (await parallel([0, 1, 2].map(j => () =>
        agent(`${CONTEXT}\n\nYou are a skeptical judge. A reader called the changes below "worse". For each, decide independently. Answer "worse" only if you can point to the exact unit that is not a complete affiliation or the exact content word lost; otherwise answer "better" or "same".\n\n${RULES}\nFile: ${DIR}/${c.file}. Judge only these rows and return only them:\n${brief}`,
          { label: `verify:${c.file}:${j + 1}`, phase: 'Verify', schema: SCHEMA })
      ))).filter(Boolean)
    }
    const vmaps = votes.map(v => new Map(v.rows.map(x => [x.string_id, x])))
    const rows = ids.map(id => {
      const reads = maps.map(m => m.get(id))
      const vs = vmaps.map(m => m.get(id)).filter(Boolean)
      const worse = vs.filter(v => v.verdict === 'worse').length
      const isFlagged = flagged.includes(id)
      const verdicts = reads.filter(Boolean).map(r => r.verdict)
      const final = isFlagged ? (worse * 2 > vs.length ? 'worse' : 'not worse') : (verdicts.includes('better') ? 'better' : 'same')
      return {
        file: c.file, string_id: id,
        reader_1: reads[0] ? reads[0].verdict : '', reader_1_problem: reads[0] ? reads[0].problem : '',
        reader_2: reads[1] ? reads[1].verdict : '', reader_2_problem: reads[1] ? reads[1].problem : '',
        judges_worse: isFlagged ? `${worse}/${vs.length}` : '',
        judge_reasons: vs.filter(v => v.verdict === 'worse').map(v => v.problem).join(' | '),
        final,
      }
    })
    log(`${c.file}: ${rows.length} rows, ${flagged.length} called worse by a reader, ${rows.filter(r => r.final === 'worse').length} confirmed worse`)
    return rows
  }
)
return { rows: results.filter(Boolean).flat() }
