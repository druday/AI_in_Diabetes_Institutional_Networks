export const meta = {
  name: 'l2-handcheck-second-reading',
  description: 'Blind second reading of the 300 L2 hand-check strings: two lenses per chunk, flagged rows verified by three judges',
  phases: [
    { title: 'Read', detail: 'two independent readers per chunk of 50 strings' },
    { title: 'Verify', detail: 'three judges on every flagged row, majority decides' },
  ],
}

const DIR = args.dir
const CHUNKS = args.chunks // [{file, kind, rows}]

const CRITERIA = {
  map: `Each row is one cleaned unit. Compare raw_string with unit_text.
Mark "yes" if unit_text keeps all of the affiliation (department, institution, city, country and so on) and the only things removed are e-mail addresses, the words that introduce them (such as "Electronic address:"), footnote markers, identifier tags (GRID, ISNI, Ringgold, ROR, with their IDs) and HTML codes, plus connectors at a split point ("and", ";").
Mark "no" if anything else was removed or changed, if one of those things was left in, or if the row holds the wrong part of the string. The rules column names the rules that fired. A string split into parts has one row per part (part_index), and each part should be one complete affiliation.
Trailing or doubled punctuation and whitespace changes are cosmetic and still "yes".`,
  split: `Each row is one part of a string that was split into several affiliations (all parts of a string share its raw_string).
Mark "yes" if the part is one complete affiliation and the split is in the right place.
Mark "no" if the part is only a piece of an affiliation (for example a department cut off from its hospital or university, or a city/country cut off), if it still holds two or more affiliations, or if text was lost at the split.
A semicolon can separate levels of ONE affiliation ("Department of X; Y Hospital, City") and then must not split it. Removed e-mail addresses, footnote markers and identifier tags are expected. Cosmetic punctuation and whitespace are still "yes".`,
}

const LENSES = {
  map: [
    { key: 'removed', text: 'Your lens: WHAT WAS REMOVED. For every row, work out exactly which text is in raw_string but not in unit_text, and check each removed span is one of the allowed kinds. Any removed word that carries affiliation content (a name, department, place, postcode) makes the row "no".' },
    { key: 'kept', text: 'Your lens: WHAT WAS KEPT. For every row, check unit_text for anything that should have gone (an e-mail or part of one, "Electronic address", "E-mail", a GRID/ISNI/Ringgold/ROR tag or ID, a footnote number or symbol, an HTML code) and check that the unit is one complete affiliation in its own right (not a fragment, not two affiliations).' },
  ],
  split: [
    { key: 'boundaries', text: 'Your lens: SPLIT BOUNDARIES. For every string, decide where the affiliation boundaries really are, then check each part against them: is each part a complete affiliation, and was no semicolon that joins levels of one affiliation used as a split point?' },
    { key: 'completeness', text: 'Your lens: COMPLETENESS. For every part, check whether it still holds two or more affiliations (should have been split further), and whether any text of the raw string is missing from all of its parts apart from e-mails, footnote markers and identifier tags.' },
  ],
}

const ROWS_SCHEMA = {
  type: 'object',
  properties: {
    rows: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          string_id: { type: 'string' },
          part_index: { type: 'string' },
          ok: { type: 'string', enum: ['yes', 'no'] },
          problem: { type: 'string', description: 'Empty for yes. For no: the exact text removed wrongly, left in, or split wrongly.' },
        },
        required: ['string_id', 'part_index', 'ok', 'problem'],
      },
    },
  },
  required: ['rows'],
}

const RULES = `Read ONLY the file named below (use the Read tool; it is a CSV, fields may be quoted). Do not open anything under outputs_v2/ or data/labels_v2/: another checker's answers may be there and this reading must stay independent. Do not change any file. Judge every row in the file and return one entry per row, with string_id and part_index copied exactly (part_index as a string, e.g. "0").`

const key = r => `${r.string_id}#${r.part_index}`

const results = await pipeline(
  CHUNKS,
  (c, _orig, i) => parallel(LENSES[c.kind].map(lens => () =>
    agent(`You are checking the cleaning of PubMed affiliation strings for a research study (plan step L2 hand checks).

Criterion:
${CRITERIA[c.kind]}

${lens.text}

${RULES}
File: ${DIR}/${c.file}  (${c.rows} rows)`, { label: `read:${c.file}:${lens.key}`, phase: 'Read', schema: ROWS_SCHEMA })
  )).then(readings => ({ c, readings: readings.filter(Boolean) })),
  async ({ c, readings }) => {
    const byLens = readings.map(r => new Map(r.rows.map(x => [key(x), x])))
    const all = new Set(readings.flatMap(r => r.rows.map(key)))
    if (all.size !== c.rows || readings.length < 2) log(`${c.file}: ${readings.length} readings, ${all.size} of ${c.rows} rows returned`)
    const flagged = [...all].filter(k => byLens.some(m => m.get(k) && m.get(k).ok === 'no'))
    let votes = []
    if (flagged.length) {
      const brief = flagged.map(k => {
        const probs = byLens.map(m => m.get(k)).filter(x => x && x.ok === 'no').map(x => x.problem)
        return `- ${k}: flagged because: ${probs.join(' | ')}`
      }).join('\n')
      votes = (await parallel([0, 1, 2].map(j => () =>
        agent(`You are a skeptical judge in a hand check of PubMed affiliation-string cleaning (plan step L2). Another reader flagged the rows below as faulty. For each, decide independently whether the fault is REAL under the criterion. Say "no" (faulty) only if you can point to the exact text that was removed wrongly, left in wrongly, or split wrongly; a cosmetic difference or a flag you cannot confirm in the text is "yes".

Criterion:
${CRITERIA[c.kind]}

${RULES}
File: ${DIR}/${c.file}. Judge only these rows (string_id#part_index), and return only them:
${brief}`, { label: `verify:${c.file}:${j + 1}`, phase: 'Verify', schema: ROWS_SCHEMA })
      ))).filter(Boolean)
    }
    const voteMaps = votes.map(v => new Map(v.rows.map(x => [key(x), x])))
    const rows = [...all].map(k => {
      const [string_id, part_index] = k.split('#')
      const reads = byLens.map(m => m.get(k))
      const vs = voteMaps.map(m => m.get(k)).filter(Boolean)
      const noVotes = vs.filter(v => v.ok === 'no').length
      const isFlagged = flagged.includes(k)
      const final = !isFlagged ? 'yes' : (noVotes * 2 > vs.length ? 'no' : 'yes')
      return {
        file: c.file, string_id, part_index,
        reader_1: reads[0] ? reads[0].ok : '', reader_1_problem: reads[0] ? reads[0].problem : '',
        reader_2: reads[1] ? reads[1].ok : '', reader_2_problem: reads[1] ? reads[1].problem : '',
        judges_no: isFlagged ? `${noVotes}/${vs.length}` : '',
        judge_reasons: vs.filter(v => v.ok === 'no').map(v => v.problem).join(' | '),
        final,
      }
    })
    log(`${c.file}: ${rows.length} rows, ${flagged.length} flagged, ${rows.filter(r => r.final === 'no').length} confirmed`)
    return rows
  }
)
return { rows: results.filter(Boolean).flat() }
