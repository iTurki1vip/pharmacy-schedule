# Job Hunter: Riyadh

An automated pipeline that finds jobs in Riyadh matching your goals, checks they are real and still open, tailors your CV to each one **without inventing anything**, and applies, or prepares the application for you to submit where automation isn't allowed.

```
 discover ──► verify ──► match ──► tailor ──► apply
 (sources)   (link alive,  (AI fit vs   (CV + letter,   (form filler / e-mail /
              open, not     your goals   fact-checked)   ready-made packet)
              a scam)       + profile)
```

Everything is kept in `data/jobs.db`. You can run each stage any number of times: it only picks up jobs that are waiting for it. `output/dashboard.html` shows every job, its status, its fit score, its files and the reason for every decision.

## The two rules it is built around

1. **One source of truth.** All your personal data, licences and screening answers live in `config/profile.yaml`. Forms are filled from that file by fixed rules; the AI never fills a form field. If a form asks something your profile doesn't answer, the tool does not guess. It stops, lists the question in `output/questions_to_answer.txt`, and once you add the answer under `answers:` every later form gets the same answer. Salary is never filled unless you write it in.
2. **No made-up CV content.** The AI may only *choose* one of your own summaries, *select and reorder* your bullets, *lightly reword* a bullet, and *pick* skills from your own list. A checker (`jobhunter/factguard.py`) compares every reworded line with your original and rejects it if it adds a number, a name, a tool or new content. In that case your original wording is used. Employer names, titles, dates and licences are copied by code, never by the AI. Cover-letter paragraphs that mention anything outside your profile or the job ad are dropped. Each job folder gets a `tailoring_report.json` listing what was rejected and which job requirements your profile doesn't show.

## How each job gets applied to

| Where the job is | What happens |
|---|---|
| Employer form on Greenhouse, Lever, SmartRecruiters, Ashby, Workable, or a simple company form | Filled automatically in a real browser. In `review` mode you see it and confirm; in `auto` mode it submits only if every required question was answered from your profile and there is no CAPTCHA. |
| Posting says "send your CV to hr@…" | E-mail from your own mailbox with the tailored CV and cover letter (`--email`, SMTP in `.env`). |
| LinkedIn, Bayt, Indeed, Jadarat, GulfTalent, Workday, SuccessFactors, Taleo | **Prepared, not submitted.** Those sites forbid automated applying or need your personal login, and automating them risks getting your account banned. The job folder holds the tailored CV, the cover letter and `HOW_TO_APPLY.txt` with the link and every value to copy and paste. In practice that's about a minute per job. |

CAPTCHAs are never bypassed. In review mode you solve them yourself; in auto mode the job moves to the "submit yourself" list.

## Setup (once)

```bash
cd job-hunter
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium

cp config/profile.example.yaml config/profile.yaml       # fill in: your data + master CV
cp config/search.example.yaml  config/search.yaml        # fill in: goals, queries, employers
cp .env.example .env                                     # fill in: keys
python -m jobhunter check
```

Keys in `.env`:
- `ANTHROPIC_API_KEY`: for the fit check and tailoring (get one at console.anthropic.com).
- `RAPIDAPI_KEY`: for the JSearch aggregator, the widest coverage (LinkedIn, Bayt, Indeed, GulfTalent, company sites via Google for Jobs). It has a free tier.
- Optional: `SERPAPI_KEY` (an alternative aggregator) and `SMTP_*` (for e-mail applications; use an app password).

`config/profile.yaml`, `config/search.yaml`, `.env`, `data/` and `output/` are git-ignored. **This repository is public, so never commit them.**

## Daily use

```bash
python -m jobhunter run                  # find, verify, score, tailor → open output/dashboard.html
python -m jobhunter apply                # review mode: browser fills, you press s / d / k / q
python -m jobhunter apply --mode auto    # submit by itself where it safely can
python -m jobhunter apply --mode dry-run # fill + screenshot only, to test
python -m jobhunter mark <job_id> applied   # after you submitted a "manual" one yourself
```

Keep it updating on its own:

```bash
python -m jobhunter watch --every-hours 6                       # find + prepare, every 6 h
python -m jobhunter watch --every-hours 6 --apply --mode auto   # also auto-apply where safe
```

Or schedule `python -m jobhunter run` with cron (Linux/macOS) or Task Scheduler (Windows).

Safety limits: `max_applications_per_day` (default 25), never applying twice to the same company and title, re-checking the link right before applying, and a screenshot before and after every submission, saved in the job folder.

## Tests

```bash
pip install pytest && python -m pytest -q
```

The tests cover the fact-checker, the field mapping, the scam and age filters, de-duplication, tailoring with a fake AI, the full pipeline, and a real browser filling a mock application form.
