# Lead Generating Automation

Fieldwork is a Python application that finds businesses and freelance opportunities, audits websites, and sends a ranked shortlist to Telegram. Each business recommendation includes a suggested service, the reasons behind the score, and an email draft for manual outreach.

**Morning mode keeps outreach manual.** The application sends alerts to the operator. It does not email prospects, post social replies, or submit job applications in this mode.

## What arrives each morning

- **Up to five businesses** in separate Telegram messages with an email address, website or map link, audit findings, and a personalized pitch.
- **Up to two opportunities per platform** with a short summary and a direct link to the original listing.
- **An activity report** on the first scheduled check after 8 AM IST. This is a snapshot, so later results may arrive separately.

Each discovery run has 50 shared slots for new records, with at least 15 reserved for businesses. Eligible saved records can fill gaps. Availability, rate limits, and duplicate filtering affect the final count.

## How ranking works

A business earns points for evidence that a service could help its customers or staff. Contact information adds no points. An email address is required for the manual email shortlist.

| Evidence | Maximum points |
| --- | ---: |
| Stated need or manual task | 30 |
| Booking or form gaps | 25 |
| Potential time savings or fewer handoffs | 40 |
| Mobile or accessibility issues | 30 |

The total is capped at 100. The score estimates service usefulness. It does not predict a sale.

For example, if a clinic lists phone booking but the audit finds no booking form, the draft might suggest an AI receptionist to capture appointment requests after hours. A missing website link alone does not prove that a business has no website.

Drafts use five or six sentences to explain a problem, propose a solution, describe the expected benefit, and invite a response. The default starting price is **$50**, depending on scope. Review assumptions and pricing before sending.

## Run locally on Windows

Install Python 3.11 or 3.12 and Git. Run these commands in PowerShell.

```powershell
git clone https://github.com/Abhishek01210/Lead-Generating-Automation.git
Set-Location Lead-Generating-Automation
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe app.py
```

Open [the dashboard](http://127.0.0.1:8765). Sign in with ADMIN_KEY or the temporary key printed in the terminal. Select target countries, save the settings, and run discovery on an active weekday. No city names or coordinates are required.

Local data starts in `outreach.json`. Stop the server with Ctrl+C before connecting Drive or migrating an existing database.

## Connect Google Drive

1. Create a [Google Cloud project](https://console.cloud.google.com/) and enable the Drive, Sheets, and Gmail APIs. The current OAuth flow requests Gmail read and send permissions even while email delivery is paused.
2. Configure the OAuth audience. Add your Google account as a test user if required. Create a **Desktop app** OAuth client and save its downloaded credentials as `client.json` beside `app.py`.
3. Run `.\.venv\Scripts\python.exe integrations.py` and authorize access in the browser.
4. Confirm that setup created `token.json` locally and wrote the Drive IDs to `.env`. Restart the app.

The default Drive folder is **Lead Generating Automation**. The application uses `Outreach state.json` as its database and generates the Google Sheet and Excel workbook from it. Make changes through the dashboard. Edits to exported copies may be overwritten.

Back up existing state before migration. An existing STATE_ID takes priority. Run only one application instance against the same database. Google OAuth testing credentials can expire after seven days, so check the publishing status before unattended deployment.

## Configure Telegram

1. Create a bot with [BotFather](https://t.me/BotFather) and send the new bot `/start`.
2. Set TELEGRAM_TOKEN to the bot token and TELEGRAM_CHAT to your private numeric chat ID. Your private ID can be reused across bots.
3. Restart the service after changing its environment.

## Deploy on Render

Use the included [render.yaml](render.yaml) Blueprint or create a Python Web Service with these settings.

| Setting | Value |
| --- | --- |
| Build command | `pip install -r requirements.txt` |
| Start command | `uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1 --no-access-log` |
| Health check | `/health` |
| Instance | Free, one instance |

Set the following in **Render → Environment**. The Blueprint generates ADMIN_KEY and CRON_KEY. For manual setup, generate two separate secrets with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.

| Variable | Value |
| --- | --- |
| ADMIN_KEY | Dashboard password |
| CRON_KEY | Separate scheduler secret |
| GOOGLE_CREDENTIALS | Entire single-line contents of token.json |
| STATE_ID, SHEET_ID, XLSX_ID, DRIVE_FOLDER_ID | Corresponding values from local .env |
| TELEGRAM_TOKEN, TELEGRAM_CHAT | Bot token and private chat ID |
| DASHBOARD_URL | Public HTTPS origin after deployment |

Keep these defaults for manual outreach.

```dotenv
SCHEDULE_MODE=MORNING
LOCAL_SCHEDULE=NO
LIVE_SEND=NO
EMAIL_ENABLED=NO
SOCIAL_SEND=NO
HN_ENABLED=YES
JOB_BOARDS=YES
```

Deploy, check that `/health` returns `{"ok":true}`, then sign in and confirm that your saved countries and leads appear. The health endpoint alone does not verify Google or Telegram access.

## Schedule the morning run

1. Create a project in [Google Apps Script](https://script.google.com/) and paste the contents of [Morning.gs](Morning.gs).
2. Under **Project Settings → Script Properties**, add DASHBOARD_URL and CRON_KEY using the same values as Render.
3. Run `installMorning` once, authorize it, and confirm that the `fieldworkMorning` trigger exists. Disable older external timers.

The script checks the clock every minute. On **Tuesday through Friday**, it contacts Render approximately every ten minutes from **7:45 AM to 8:45 AM IST**. At 8:25 AM the application prioritizes delivery over unfinished audits. The 8:45 AM request closes the wake-up window. Render can sleep after traffic stops. Trigger delays and cold starts can affect delivery times.

## Optional integrations

Configure these in local `.env` or Render Environment. See [.env.example](.env.example) for all supported variables.

| Integration | Configuration |
| --- | --- |
| Cloudflare Workers AI | CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN, CLOUDFLARE_MODEL |
| Proposal background | PROFILE_FACTS with verified experience and skills |
| PageSpeed Insights | PAGESPEED_KEY for mobile and desktop audits |
| Keenable | KEENABLE_CALLS with an optional KEENABLE_KEY for authenticated access |
| Parallel | PARALLEL_KEY and PARALLEL_CALLS |
| Hunter, Apollo, Foursquare | Each provider's _KEY and _CALLS variables |
| Employer boards | GREENHOUSE_BOARDS, LEVER_BOARDS, ASHBY_BOARDS as comma-separated employer slugs |
| RSS and Atom | BUYER_FEEDS with up to six HTTPS URLs separated by a vertical bar |

Cloudflare takes priority for AI drafts. Built-in templates cover unavailable or rejected AI output. Selected business details and profile facts may be sent to the configured AI provider.

Search budgets default to zero. A positive monthly limit enables a configured source. Parallel and Keenable share the search workload when both are enabled. Request counters do not guarantee a spending limit. Check provider pricing, credit expiry, and retry costs.

OpenStreetMap, Hacker News, and public job boards provide discovery without paid search credentials. Public search can surface Reddit posts, Facebook Groups, and agency opportunities. Private groups are outside its reach. Google Maps links are provided for reference. Known paid proposal routes are filtered, but verify the original listing before applying.

## Tests and troubleshooting

Run the offline test suite from the project root.

```powershell
.\.venv\Scripts\python.exe -m unittest -q
```

| Symptom | Check |
| --- | --- |
| Render fails at startup | Confirm ADMIN_KEY, STATE_ID, and GOOGLE_CREDENTIALS are set |
| Scheduler returns 401 or 403 | Compare CRON_KEY in Apps Script and Render |
| No morning alerts | Check Apps Script Executions, Render logs, Telegram credentials, and the IST weekday |
| Google returns invalid_grant | Reauthorize locally and replace GOOGLE_CREDENTIALS on Render |
| No results from a search provider | Check the monthly limit, API permissions, and dashboard Activity |

## Security

Keep `.env`, `client.json`, `token.json`, lead records, and exports out of Git. Review staged files before pushing. Rotate any exposed credentials immediately. Respect source terms, recipient preferences, and applicable privacy rules.
