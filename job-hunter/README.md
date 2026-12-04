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
- `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DRIVE_WEBAPP_URL`, `DRIVE_WEBAPP_SECRET`: see *Records of every application* below.
- Optional: `SERPAPI_KEY` (an alternative aggregator) and `SMTP_*` (for e-mail applications; use an app password).

`config/profile.yaml`, `config/search.yaml`, `.env`, `data/` and `output/` are git-ignored. **This repository is public, so never commit them.**

## Daily use

```bash
python -m jobhunter run                  # find, verify, score, tailor → open output/dashboard.html
python -m jobhunter apply                # review mode: browser fills, you press s / d / k / q
python -m jobhunter apply --mode auto    # submit by itself where it safely can
python -m jobhunter apply --mode dry-run # fill + screenshot only, to test
python -m jobhunter mark <job_id> applied   # after you submitted a "manual" one yourself (also saved to Drive)
```

Keep it updating on its own:

```bash
python -m jobhunter watch --every-hours 6                       # find + prepare, every 6 h
python -m jobhunter watch --every-hours 6 --apply --mode auto   # also auto-apply where safe
```

Or schedule `python -m jobhunter run` with cron (Linux/macOS) or Task Scheduler (Windows).

Safety limits: `max_applications_per_day` (default 25), never applying twice to the same company and title, re-checking the link right before applying, and a screenshot before and after every submission, saved in the job folder.

## Records of every application (Google Drive + Telegram)

After every application, whether the tool submitted it, you submitted it in the browser it filled, it went by e-mail, or you tapped **/applied** in Telegram, the tool:

1. Creates a folder in your Google Drive: `Job Applications/2026-12-04 - Company - Position/` containing
   - **CV sent**: the exact file that was submitted
   - **Cover letter sent** (if one was used)
   - **Job posting.txt**: the full ad text, which you still have after the company takes the ad down
   - **Application summary.txt**: date, link, method, every answer typed into the form, and the job requirements your CV doesn't show (so you can prepare for those interview questions)
   - **Confirmation screenshot.png** (online forms)
2. Adds a row to the Google Sheet `Job Applications/Applications Log`. Rows are added, never rewritten, so your own notes in the *Interview?* and *Notes* columns are kept.
3. Sends you a Telegram message: company, position, date and the Drive folder link.

**Jobs you have to submit yourself** (LinkedIn, Bayt, Workday, forms with a CAPTCHA…) go into `Job Applications/To apply yourself/`, with the CV, cover letter and a sheet of answers to copy. You also get a Telegram message with the link and two one-tap commands:
- `/applied_<id>`: once you've applied; the job is recorded exactly like the others and removed from the to-do folder
- `/skip_<id>`: not interested

Other bot commands: `/status` and `/help`. The bot only obeys your own chat.

If an upload fails, the job is still marked applied and the next run (or `python -m jobhunter sync`) uploads it.

### Setup: Telegram (5 minutes)
1. In Telegram, open **@BotFather**, send `/newbot` and pick a name. It gives you a token, which is your `TELEGRAM_BOT_TOKEN`.
2. Open your new bot and send it any message (for example `hi`).
3. Run `python -m jobhunter telegram-chat-id` (with the token in `.env`). The number it prints is your `TELEGRAM_CHAT_ID`.
4. Run `python -m jobhunter test-notify`. The test message should arrive on your phone.

### Setup: Google Drive (5 minutes, no developer console)
1. Open **script.google.com** while signed in to your Google account, then click **New project**.
2. Delete the sample code and paste everything from `google_apps_script/Code.gs`.
3. On the `const SECRET = ...` line, replace `CHANGE-ME-...` with a long random phrase you make up. That phrase is your `DRIVE_WEBAPP_SECRET`.
4. Click **Deploy → New deployment → ⚙ → Web app**. Set *Execute as*: **Me**, and *Who has access*: **Anyone**. Click **Deploy**, then **Authorize access** and allow it. Google warns that the app is unverified, because it's your own script: choose *Advanced → Go to project*.
5. Copy the **Web app URL**. That's your `DRIVE_WEBAPP_URL`.
6. Run `python -m jobhunter drive-test`.

"Anyone" only means the URL can receive requests. Without your secret phrase, every request is refused, and the script only works inside its own `Job Applications` folder.

## Running in the cloud (your computer can be off)

`.github/workflows/job-hunter.yml` runs one full cycle 4 times a day in GitHub Actions:
1. read your Telegram commands
2. find, check, score and tailor
3. apply automatically where it safely can
4. send everything else to *To apply yourself*
5. save progress back to the repository

The workflow refuses to run in a public repository. Use it only in a **private** one, because it stores your CVs and job database there.

Setup:
1. In the private repository, commit your filled-in `config/profile.yaml` and `config/search.yaml`. They're git-ignored by default, so use `git add -f config/profile.yaml config/search.yaml`. You can also edit them later on github.com, even from your phone.
2. Go to **Settings → Secrets and variables → Actions → New repository secret** and add:
   `ANTHROPIC_API_KEY`, `RAPIDAPI_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `DRIVE_WEBAPP_URL`, `DRIVE_WEBAPP_SECRET`
   (optional: `SERPAPI_KEY`, and `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` for e-mail applications).
3. Open the **Actions** tab, select **Job hunter**, and click **Run workflow** to try it straight away. After that it runs by itself.

Costs: the GitHub Actions free plan for private repositories includes 2,000 minutes a month, and each run takes roughly 5–10 minutes (600–1,200 a month at 4 runs a day). Claude costs a few cents per job scored and tailored. The JSearch free tier is limited, so check its plan against the number of queries you set.

## Tests

```bash
pip install pytest && python -m pytest -q
```

The tests cover the fact-checker, the field mapping, the scam and age filters, de-duplication, tailoring with a fake AI, the full pipeline, and a real browser filling a mock application form.
