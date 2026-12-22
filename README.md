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
| Colleagues from IIM/ISB/IIT/XLRI/FMS/Mesa | Apify `harvestapi/linkedin-profile-search` (optional) | about $0.16 |
| Company research and writing | Claude Code (`claude -p`) on the claude.ai Max plan, with web search | no API bill; uses Max usage |
| Mesa alums, AI pitch, curriculum, BSL, students | `knowledge\` (built from the hand-written Pre Reads tab) | free |

Apify results are cached in `cache\` (profile 14 days, posts 7 days, colleagues 30 days), so re-running the same person costs nothing. The Apify free plan gives $5 a month, which is about 25-30 pre-reads with the colleague search, or 150+ without it. The token is read from `C:\Users\Admin\secrets\apify_token.txt`.

## Keeping it accurate
- `knowledge\` is rebuilt from the latest *Pre Reads* tab export: `.venv\Scripts\python build_knowledge.py "<path to Pre Reads.csv>"`.
- **Students and BSL companies:** the tool only recommends students and BSL companies that appear in past pre-reads (46 students, 16 sectors). To add more, edit `knowledge\extra_students.json` and `knowledge\extra_bsl.json`. Those files are never overwritten.
- Claude is told never to invent facts. Anything it can't confirm is written as "Could not be verified" and listed under gaps. Code checks then confirm that every column is filled, the Summary has its 6 lines, the Final Pre-Read has all its sections, and every student named is in the knowledge base.
- `writing_guide.md` holds the house-style rules. Edit it to change how pre-reads are written.

## Files
`pipeline.py` (engine), `render.py` (page + Word design; `python render.py` re-renders all saved pre-reads), `server.py` (web page), `build_knowledge.py`, `writing_guide.md`, `knowledge\`, `cache\`, `output\`.
