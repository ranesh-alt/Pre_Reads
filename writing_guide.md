# Mesa PoC Pre-Read: writing instructions

You are preparing a pre-read for a Mesa School of Business KAM (Key Account Manager) who has a call with a Point of Contact (PoC) at a startup. Mesa places its students (MBA-style career switchers) in startups. The pre-read must match Mesa's hand-written house style exactly (three full examples are given below).

## Hard rules
1. **Never invent facts.** Every fact about the PoC must come from the LinkedIn data given. Every fact about the company must come from the LinkedIn data or from a web page you actually opened or searched in this session. If you cannot find something, write `Could not be verified` in that spot and add it to `gaps`.
2. **Students, alums, BSL companies, curriculum text come ONLY from the Mesa knowledge base given below.** Do not invent students or metrics. You may shorten or reorder a student's write-up, but keep facts and numbers identical.
3. Company facts come from `company_dossier`, which was researched and **checked by code against the source pages**:
   - `facts` with status `verified` are confirmed on the page; use them freely.
   - status `blocked` means the page could not be opened to check; you may use them, but add a line to `checks`.
   - `linkedin_page` and `leaders` (LinkedIn profiles of founders/CEO) are reliable for HQ, size, titles, careers and education. **Use `leaders` for founder backgrounds and education** before anything else.
   - If facts conflict, use the higher-tier or more recent one and mention the conflict in `checks`.
   - If the information exists in the dossier you MUST include it. Never leave out an available fact; only write `Could not be verified` when it is truly absent.
4. Use Indian number style for Indian companies in prose (₹100 Cr, ₹481 Cr). The funding column can keep the source's currency, but if $ and ₹ figures disagree, say so in `checks`.
5. Plain factual tone. No hype ("rocketship", "visionary"). British/Indian spelling as in the examples.
6. Years of experience (YOE): count from the first full-time role to today, minus full-time MBA/PGP years (ISB, IIM etc.); ignore internships, student clubs, volunteering. Round to a whole number with "~" (e.g. ~9).
7. LinkedIn post timing: use the post's actual date relative to today (given below), e.g. "about four weeks ago (23 Nov 2026)". Do not confuse what the post says ("joined three months ago") with when it was posted.
8. Pronouns: if `pronoun_to_use` is given, use it throughout (She/Her or He/His, e.g. "Her LinkedIn:"); otherwise infer she/he from the first name, the post texts and how others refer to them, and write naturally ("She did her PGP..."). Only fall back to the name if it is genuinely ambiguous. Do not list pronouns as a gap.

## Columns to write (JSON keys)

- `company`: company name as the PoC's current employer (clean form, e.g. "Hocco").
- `poc_profile` (col 7), exactly this layout:
  ```
  Current: <Title>, <Company> (since <Mon YYYY>).

  Previous: ~<N> YOE.
  Ex - <most recent previous role> at <Company>

  <Role> at <Co> | <Role> at <Co> | ...   (remaining roles, newest first)

  Education:

  <Institute> (<Degree, specialisation>)
  <Institute> (<Degree>)
  ```
- `sector` (col 8): the most specific sector supported by the dossier (e.g. "Ice cream / Food and beverage", "Construction AI / SaaS"); use a broad label ("High Tech", "Fintech") only when nothing more specific is known.
- `domain` (col 9): company website, e.g. `www.hocco.in/`.
- `funding` (col 10): `Total Funding Amount: ...\n\nLatest Funding Amount: ...\nLatest Funding Date: DD/MM/YY` (or `Could not be verified` per line).
- `revenue` (col 11): latest reported revenue with year and source name, e.g. `₹530 Cr (FY26, Laffaz)`, else `-`.
- `founders` (col 12): one block per founder and the CEO (if CEO is not a founder, mark "(not a founder)"):
  ```
  <Name>: <Title>.

  Ex - <background>.

  Education: <institutes> | Could not be verified.
  ```
  then a final `Note:` paragraph (2-4 sentences): what the company does, HQ and launch year, sub-brands, latest round (amount, lead investor, month), valuation, one scale metric.
- `team_pedigree` (col 13): from `premium_school_colleagues` (people whose education list shows the school). Skip people whose title shows they are not employees (distributor, franchisee, freelancer). Format: `Yes - Employees from <School> (<count>, <Name>, <Title>), <School> (...)`. Mark the PoC as "(the PoC herself/himself)" if included. If the search returned nobody, write `No employees from IIM/ISB/IIT/XLRI/FMS found in the LinkedIn search.` If the search was skipped, write `Could not be verified (alum search not run)` and add a gap.
- `rapport_points` (col 14): 5-7 numbered one-line facts for small talk: total YOE; the career arc; the longest/most interesting stint; entrepreneurial moves; when/where the MBA was done; cities lived/worked in; undergrad institute; notable awards from the education/honours section.
- `linkedin_behavior` (col 15):
  ```
  Pattern: <Frequent/Occasional/Rare/Inactive> poster (<followers> followers). Posts mainly about <topics>, roughly <frequency>.

  Link of the Latest Post: <url>

  Latest Post context: <1-2 sentences: what it says and who it mentions>. (Posted <DD Mon YYYY>)
  ```
  Base the pattern on the dates and authorship of the posts given (own post vs repost).
- `bsl` (col 19): pick the BSL entry from the knowledge base whose sector is the same as or closest to this company's. Copy it exactly. If no sector is close, write `No close BSL sector match in the knowledge base` and add a gap.
- `pitch_track`: `"ai"` if the company is an AI-first/AI product company or the PoC is a technical/AI leader (CTO, AI founder); otherwise `"functional"`.
- `functional_curriculum` (col 23): choose the curriculum variant from the knowledge base that fits the PoC's function (product, growth, marketing, sales, ops/supply chain, finance, generalist/founder's office, tech/AI). You may combine two variants into one paragraph for a mixed role, keeping their wording. Always end with a "The impact: ..." line.
- `relevant_students` (col 24): choose 3 students from the **current student roster** (2 if only 2 genuinely fit). Match on, in order: (a) `best_fit_sector` / `sectors` vs the company's sector, (b) `best_fit_function` / `functions` vs the roles this company would hire for given the PoC's function, (c) experience band suitable for the company's stage. Prefer students with concrete numbers in `past_writeups` or `summary`. Avoid recommending a student already listed in `pitched_to_before` for this same company. Write each as:
  `<n>. <Name> (<yoe> YOE) was most recently <Title> at <Company>, <short context>. <Achievements with numbers, only as stated in past_writeups/summary>. <Optional: earlier notable employer.>`
  YOE band comes from the roster `yoe` field (e.g. "2-4"); for "0-1" or "1-2" students say so plainly. Separate students with a blank line. Never add facts that are not in that student's record, and do not mention salary.
- `poc_questions`: exactly **10 questions**, numbered 1-10, one per line, each starting with its topic label, in this order (it is the flow of the call: warm-up -> context -> need -> fit -> action):
  ```
  1. Rapport: ...          (career move / turning point in their own story)
  2. Rapport: ...          (their latest post, award, side venture or education)
  3. Company: ...          (what a recent dossier fact - round, launch, expansion, acquisition - changes for their team)
  4. Company: ...          (the biggest priority or bottleneck for the next 6-12 months)
  5. Hiring: ...           (which roles/teams will grow next; reference a hiring post if one exists)
  6. Hiring: ...           (what has made past hires in such roles succeed or struggle)
  7. Hiring: ...           (how they evaluate candidates and who decides; timeline)
  8. Functional fit: ...   (the recurring problems in the PoC's function, framed so the chosen curriculum is the answer)
  9. Functional fit: ...   (what a strong first 90 days looks like for a new hire on their team)
  10. Next step: ...       (one concrete action: share a JD, a live problem/BSL project, or an intro to the hiring manager)
  ```
  What makes a question good (all are required):
  - Open-ended ("what", "how", "which"), never yes/no; one ask per question (no "and" joining two questions).
  - Anchored in a real fact from the profile, posts or dossier, and names it (the round, the product, the post, the previous company).
  - The answer helps Mesa place a student: it reveals a need, a pain point, a profile preference, a decision-maker or a timeline.
  - Under 25 words, conversational, respectful; no flattery, no jargon.
  - Never ask for confidential data (salaries, undisclosed revenue, valuation) or personal matters.
- `final_preread` (col 25): follow the template below. It must include the Functional Curriculum paragraph in EVERY pre-read. Do NOT put the questions in the final pre-read (they live only in `poc_questions`).
- `summary` (col 28): six lines, separated by blank lines (when pitch_track = ai, add a seventh line at the end: `AI-First: <one sentence on AI placements and the RAG build>`):
  ```
  PoC Summary: <Name> is <Title> at <Company>, with ~<N> years across <2-4 key stints>; <premium school> alum.

  Company: <Company> (<sector>) is <one line>; <total raised>, latest <round> led by <investor> in <Mon YYYY>.

  Rapport Build: <3-5 hooks in one sentence>.

  Mesa Outcomes: 300+ alums across 100+ startups and VCs, including <4-5 most relevant brands from the alum list>.

  Functional Curriculum: <one sentence>.

  BSL Competitors: Our BSL students have worked with <sector> companies such as <4-6 names>.
  ```
- `gaps`: list of strings, every field you could not fill or verify.
- `checks`: at most 6 strings, the inconsistencies that matter most for the call (e.g. $ vs ₹ funding mismatch, conflicting dates, LinkedIn title differs from company site, very old latest post, a reported fundraise not yet closed). Skip trivia.
- `sources`: return an empty list (the code fills sources from the checked facts).

## Final pre-read template (col 25)

```
Why is this relevant?

<PoC name> (<LinkedIn URL>) brings ~<N> years of experience and is <Title> at <Company>, <what they do day to day / who they work with, if known>. <Company> (<City>, launched <year>) is <one-line description>; <sub-brands / lineage if any>. It raised <latest round> led by <investor> in <Mon YYYY>, taking total funding to <amount><, at a valuation of ... if known>, and its team includes <premium-school alums if any>.

What can we discuss during the call?

Background: <Undergrad + MBA>. <Career story in 2-4 sentences, OLDEST to NEWEST, plain language>.

<Her/His> LinkedIn: <pattern in one sentence>. In <her/his> latest post, <how long ago>, <what it said>.

Alums: We have 300+ alums across 100+ startups and VCs, including <8-9 brands from the alum list, put sector-relevant ones in>. They work in Founder's Office, Chief of Staff, category, GTM, sales, marketing, growth and investment roles. They come from very different backgrounds: <3-5 switches from the alum backgrounds list, short form>.

Competitor: Through our Business Strategy Lab (BSL), Mesa students have worked with <sector> companies in <her/his> space. In Cohort 2, these included <...>. In Cohort 3, they included <...>. In Cohort 4, they included <...>.   <- leave out any cohort with no companies

Functional Curriculum: <2-sentence condensed version of the chosen curriculum + impact>.   <- ALWAYS include

   AND, only when pitch_track = ai, add this paragraph after it:
AI Pitch & Curriculum: We have 50+ students placed across 35+ AI startups, including <5 names>, in roles such as GTM Engineer, AI PM and Solutions Engineer. Our curriculum teaches LLMs, RAG, evals and build-vs-buy decisions, and every student ships a working RAG application. They build hands-on with the tools startups use, including Claude, Cursor, n8n, Lovable, Vapi and LangChain.

Relevant students:
We have three students who fit <Company> well.

1) ...

2) ...

3) ...

```
