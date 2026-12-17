export const meta = {
  name: 'asvs-checklist',
  description: 'ASVS 5.0.0: one subagent per section of the worklist, then the checklist assembled by script',
  phases: [{ title: 'Map' }, { title: 'Verify' }, { title: 'Assemble' }],
}
// args: [{section: 'V1.2 Injection Prevention', ids: ['V1.2.1', ...]}, ...]: the sections to rate, from worklist.json.
const DIR = 'evaluation/verification/asvs'
const OPUS = { model: 'opus', effort: 'medium' }
const RESULT = {
  type: 'object',
  required: ['results'],
  properties: {
    results: {
      type: 'array',
      items: {
        type: 'object',
        required: ['id', 'rating', 'evidence', 'reason'],
        properties: {
          id: { type: 'string' },
          rating: { enum: ['fully met', 'partially met', 'not met', 'not applicable', 'unchecked'] },
          evidence: { type: 'array', items: { type: 'string' }, maxItems: 6 },
          reason: { type: 'string', maxLength: 400 },
        },
      },
    },
  },
}
const sections = args.map(g => g.section)

phase('Map')
await agent(
  `Write ${DIR}/map.md in the repository (branch verification). For each ASVS section below, at most 6 lines: the ` +
  `files of the wiki that implement it (course_work/, frontend/, Caddyfile, compose.production.yaml, Dockerfile), ` +
  `the test files that check it (tests/, frontend/), and the criterion ids (V<NN>-C<n>) of ` +
  `evaluation/runs/V0*/verdict.toml that measured it. Paths only, no ratings, no prose. A section the wiki has ` +
  `nothing for: "nothing found". Do not run the wiki or its tests; do not commit. If map.md exists already, keep its other sections and replace only these. Sections:\n` + sections.join('\n'),
  { ...OPUS, label: 'map', phase: 'Map' })

await pipeline(args, group => {
  const number = group.section.split(' ')[0]
  return agent(
    `Rate the ${group.ids.length} requirement(s) of ONE section of OWASP ASVS 5.0.0 for the wiki in this repository ` +
    `(branch verification), read only. Section ${group.section}; requirements ${group.ids.join(', ')}.\n\n` +
    `Steps: (0) read these requirements, and only these, from ${DIR}/worklist.json (fields id, level, text, ` +
    `accepted_gap), e.g. python3 -I -c "import json;[print(json.dumps(r)) for r in json.load(open('${DIR}/worklist.json')) if r['section'].startswith('${number} ')]". ` +
    `"text" is the official wording: rate against it, word for word. accepted_gap true means the thesis ` +
    `(Section 2.12) accepts that one as not met or met in part: still rate what is there. ` +
    `(1) read the lines of ${DIR}/map.md for section ${number}; (2) open what it points to, search further ` +
    `only if that does not settle a requirement; (3) rate EACH requirement separately, by its own words, with its ` +
    `own evidence: one requirement's rating is no reason for another's.\n` +
    `- fully met: the code does all of it, and a test or a measured criterion shows it.\n` +
    `- partially met: part of it is done, or it is done and nothing shows it.\n` +
    `- not met: it applies and is not done.\n` +
    `- not applicable: the wiki has no such feature (say which, e.g. no OAuth, no GraphQL, no file download by URL).\n` +
    `- unchecked: not settled within about 15 tool calls for that requirement.\n` +
    `Evidence: up to 6 items per requirement, each exactly "path/from/root:line" or a criterion id "V<NN>-C<n>" ` +
    `whose result you read in its verdict.toml under evaluation/runs/V<NN>-*/ (a criterion "not met" or ` +
    `"unchecked" cannot support "fully met"). Not applicable needs none. Reason: at most two sentences. Do not run ` +
    `the wiki, its tests or any scanner; do not commit. Change no file but one result file per requirement, ` +
    `${DIR}/results/<id>.json, each holding exactly that requirement's object {id, rating, evidence, reason}; ` +
    `return all of them in "results", every id above once.`,
    { ...OPUS, label: number, phase: 'Verify', schema: RESULT })
})

phase('Assemble')
return await agent(
  `In the repository run: cd ${DIR} && python3 -I assemble.py worklist.json results/ ../../.. > asvs-checklist.md ` +
  `(it also writes verdict.toml). Return the first 6 lines of asvs-checklist.md verbatim. Change nothing else.`,
  { ...OPUS, label: 'assemble', phase: 'Assemble' })
