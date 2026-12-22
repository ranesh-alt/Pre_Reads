# Mesa Pre-Read Generator

Paste a PoC's LinkedIn link and get a pre-read in Mesa's 28-column format: Final Pre-Read, Summary and every research column.

## Use it
1. Double-click `start.bat`. A browser opens at http://localhost:8770.
2. Paste the LinkedIn link and pick the KAM, call date and call time. Click **Generate**. It takes 4-8 minutes.
3. The result page has:
   - **Copy row for Google Sheets**: click cell A of an empty row in the *Pre Reads* tab and press Ctrl+V. All 28 columns go into the right cells.
   - Copy buttons for the Final Pre-Read and the Summary, plus a Word download.
   - A yellow **Check before the call** box listing anything that couldn't be verified.

Command line instead: `.venv\Scripts\python pipeline.py <url> --kam VJ --date 2026-12-23 --time "5:00 PM"`

Every run writes `output\<date>_<company>_<name>.docx/.html/.json` and adds a row to `output\Pre-Reads (auto).xlsx`.

## How it works
| Step | Tool | Cost |
|---|---|---|
| Profile: roles, dates, education, honours | Apify `harvestapi/linkedin-profile-scraper` (no LinkedIn login) | $0.004 |
| Last 10 posts | Apify `harvestapi/linkedin-profile-posts` | up to $0.02 |
| **Company dossier** (once per company, reused for 30 days) | | |
| · Company LinkedIn page (HQ, size, industry) | Apify `harvestapi/linkedin-company` | $0.004 |
| · Founders / CEO profiles with education | Apify `harvestapi/linkedin-company-employees` (title filter + code filter) | about $0.09 |
| · IIM/ISB/IIT/XLRI/FMS/Mesa colleagues (optional) | Apify `harvestapi/linkedin-profile-search` | about $0.16 |
| · Funding, revenue, valuation, news **with evidence** | Claude Code on the Max plan + `research_guide.md` (source tiers; verbatim quote per fact) | no API bill |
| · **Fact check** | `verify.py` opens every source page and confirms each number and name appears next to the claim's wording; failures are dropped | free |
| Writing (no web access; only checked facts) | Claude Code + `writing_guide.md` | no API bill |
| Mesa alums, AI pitch, curriculum, BSL, students | `knowledge\` (Pre Reads tab + student roster) | free |

**Confidence badges:** Funding, Valuation and Revenue show **green** (2+ independent sources confirmed), **yellow** (1 source, or the page could not be opened) or **red** (nothing confirmed). Each pre-read ends with an **Evidence** table listing every fact, its source and whether it was confirmed (✓), unchecked (?) or dropped (✗).

Apify results are cached in `cache\` (profile 14 days, posts 7 days, company dossier 30 days). Re-running the same person, or another PoC at the same company, costs almost nothing. Tick **Refresh company research** to redo a company. The $5 a month Apify free plan covers roughly 15-20 new companies with the colleague search, or 40+ without it. The token is read from `C:\Users\Admin\secrets\apify_token.txt`.

## Budget (target: under $30/month in total)
- The Oracle server, Claude (Max plan), GitHub and DNS cost $0. Apify is the only running cost: about $0.02 per person, plus about $0.10 per new company (company page + founders) and about $0.16 more if the colleague search is ticked.
- `settings.json` sets `apify_monthly_budget_usd` (default **25**). Before every run the tool reads Apify's real usage:
  - at **80%** of the budget, the colleague search is switched off automatically;
  - at **100%**, new companies are blocked. PoCs at companies already researched still work, because they cost almost nothing.
- The home page shows "Apify this month: $X / $25", and each pre-read records its own Apify cost (`meta.apify_cost_usd`).
- At about 100 pre-reads a month, expect $19-25: the Apify Starter plan is $19, and the free plan's $5 only covers about 15-20 new companies.

## Keeping it accurate
- `knowledge\` is rebuilt from the latest *Pre Reads* tab export: `.venv\Scripts\python build_knowledge.py "<path to Pre Reads.csv>"`.
- **Students and BSL companies:** the tool only recommends students and BSL companies that appear in past pre-reads (46 students, 16 sectors). To add more, edit `knowledge\extra_students.json` and `knowledge\extra_bsl.json`. Those files are never overwritten.
- Claude is told never to invent facts. Anything it can't confirm is written as "Could not be verified" and listed under gaps. Code checks then confirm that every column is filled, the Summary has its 6 lines, the Final Pre-Read has all its sections, and every student named is in the knowledge base.
- `writing_guide.md` holds the house-style rules. Edit it to change how pre-reads are written.

## Files
`pipeline.py` (engine), `verify.py` (fact check), `research_guide.md`, `render.py` (page + Word design; `python render.py` re-renders all saved pre-reads), `server.py` (web page), `build_knowledge.py`, `writing_guide.md`, `knowledge\`, `cache\`, `output\`.
