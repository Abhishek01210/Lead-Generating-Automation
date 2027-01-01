# Fieldwork

## Run or upgrade on Windows

1. Stop the old app. Back up its folder. Extract the ZIP to a new folder. Copy your existing .env, client.json, token.json and outreach.json into Fieldwork if present. Preserve Drive IDs and the history of contacted addresses. Never run two copies against the same state.
2. In PowerShell in Fieldwork, run `python -m pip install -r requirements.txt`. For fresh installs run `Copy-Item .env.example .env`. Keep LIVE_SEND=NO while testing.
3. Run `python app.py`, open http://127.0.0.1:8765 and enter ADMIN_KEY or the key printed in PowerShell. Select countries and run discovery Tuesday to Friday. Use Ctrl+C before setting up Drive.
4. Enable Gmail, Drive and Sheets APIs in your Google Cloud project. Add your Google account to OAuth test users if necessary. Download Desktop app OAuth credentials as client.json. Run `python integrations.py` and sign in. Use a durable OAuth configuration for ongoing operation.
5. Setup creates or reuses the app-visible **Lead Generating Automation** folder and writes IDs into .env. It moves previously configured app files into that folder. A new Drive state starts from local outreach.json if present. An existing STATE_ID takes priority. The JSON is authoritative. Google Sheets and Excel are generated copies.
6. Add TELEGRAM_TOKEN and TELEGRAM_CHAT after starting your bot in Telegram. Set CONTACT_URL to your public project contact page.
7. For local scheduling set LOCAL_SCHEDULE=YES and keep the app running. Restart after configuration changes. For Render use the instructions below instead.

## Render and automatic wake-up

1. Push only the source to a private repository with render.yaml at the root. Never commit .env, Google JSON files or lead data. Deploy the Render Blueprint with one worker.
2. Supply GOOGLE_CREDENTIALS as the single-line contents of token.json. Copy STATE_ID, XLSX_ID, SHEET_ID and the provider settings from .env. Set DASHBOARD_URL to the public HTTPS service URL. Use Render's ADMIN_KEY to sign in. Keep LOCAL_SCHEDULE=NO on Render.
3. Keep SCHEDULE_MODE=MORNING, LIVE_SEND=NO, EMAIL_ENABLED=NO and SOCIAL_SEND=NO. Configure TELEGRAM_TOKEN and TELEGRAM_CHAT. Redeploy. Discovery is switched on for the first morning upgrade. Existing addresses and history are preserved.
4. Disable old cron-job.org, Google Script and GitHub wake-ups so Render can sleep. For the matching cron-job.org timer you can run python schedule_render.py locally with SCHEDULE_MODE=MORNING, DASHBOARD_URL, CRON_KEY and CRONJOB_API_KEY.
5. Open https://script.google.com and make a project. Paste Morning.gs into the editor. In Project Settings > Script properties, set DASHBOARD_URL to the HTTPS Render origin and CRON_KEY to the matching Render secret. Select installMorning, run once and authorize it. Check Executions after the first morning run. Do not publish this script as a web app.

## Service fit and free outreach

- The shortlist ranks estimated usefulness, not likelihood of purchase. The score adds evidence of a stated need or manual task (up to 30), booking and form gaps (up to 25), time savings and fewer customer handoffs (up to 40), and mobile or accessibility issues (up to 30), capped at 100. An unlisted URL suggests a possible opportunity, not proof. Score reasons appear in Telegram and on the business detail page. Contact details add no points. Email is still needed for manual outreach.
- Drafts give a specific problem, solution and practical outcome in five or six sentences including pricing and a closing question. Check any assumptions before sending. Email delivery stays paused.
- Paid bidding marketplaces, boards with unclear application access and listings requesting fees or credits are filtered. Free accounts may be necessary. Optional employer or platform upgrades are not required. A third party can change its application page or introduce a fee after discovery. Skip any request for payment. Previously saved excluded records remain in the historical data.
    
## Morning delivery

- Tuesday-Friday IST. The script checks the time each minute but only calls Render at approximately 07:45, 07:55, 08:05, 08:15, 08:25, 08:35 and 08:45. The last ping is a closing wake-up. Triggers can be delayed. The code accepts work from 07:45 until just before 08:45. Render can sleep after inbound traffic stops.
- One search per date. Of 50 shared new slots at least 15 are reserved for businesses. Each source contributes up to two platform results. Available saved results can fill gaps. At 08:25 the scheduler prioritizes delivery over unfinished audits. Retries resume the saved list. Timeouts or unavailable providers can reduce the results. The existing daily report goes on the first tick after 08:00.
- Each of up to five highest scoring businesses gets a separate Telegram message with its email, website or map, audit, offer and draft for you to send. The score is based on contact and business information, not predicted sales. Previously recommended businesses, duplicates, suppressed addresses and already contacted leads are excluded. The app also picks up to two recent unseen opportunities per platform. No automatic email or social posting in morning mode.
- To restore the old schedule, remove the fieldworkMorning trigger in Apps Script, set SCHEDULE_MODE=OVERNIGHT on the server and locally, and re-enable the legacy timer using python schedule_render.py. Keep email off until ready. The historical overnight email window is 17:30-08:30 IST.

## Telegram job alerts

1. Start your Telegram bot in a private chat. Set TELEGRAM_TOKEN and TELEGRAM_CHAT on the running server. Keep LIVE_SEND=NO, SOCIAL_SEND=NO and EMAIL_ENABLED=NO for alerts only. The owner alerts are independent.
2. Turn on country discovery and scheduling. Use Run discovery to test Tuesday-Friday IST. The Buyers tab holds full records. Telegram job notices include one or two short lines and a link with previews disabled. The separate daily report stays enabled.
3. JOB_BOARDS=YES adds Himalayas, Working Nomads, Python.org and Arbeitnow. The first scan may include recent openings up to 30 days old where dates are supplied. Remote roles can have country restrictions. Look at the original listing before applying.
4. For specific employers set GREENHOUSE_BOARDS, LEVER_BOARDS and ASHBY_BOARDS to comma-separated public employer board slugs. One employer per provider rotates each scan. HN_ENABLED=YES includes Hacker News hiring and freelancer discussions. Optional Brave searches rotate across freelance marketplaces, startup job boards and automation communities. Only publicly indexed pages are available. Set the access keys and monthly limit below. Each provider can fail independently. Check Activity for errors.
5. Reddit search and replies to your bot's comments need approved OAuth. Reddit private chat is not monitored. Facebook Page inbox access is separate from public group search. The app filters duplicates by listing URL and shares 50 discovery slots across sources. It does not submit job applications.

## Buyers

1. Keep EMAIL_ENABLED=NO. The old phone gateway and manual text tasks have been removed. Stop old deployments before upgrading. Remove their gateway secrets and cancel any outstanding jobs at the old provider separately.
2. Open Buyers after discovery. The limit is 50 new results per discovery across buyer posts and businesses. Uploaded lists, incoming conversations and old leads do not count. Buyer posts are scored first. Drafts on manual channels and parked emails allow further discovery. Buyer records are exported to the Opportunities tab.
3. Hacker News search runs by default. Optional BUYER_FEEDS accepts up to six permitted HTTPS RSS or Atom URLs separated by |. The search rotates service terms and request phrases. The public web index is optional. Enter BRAVE_KEY and BRAVE_CALLS (monthly search budget, default 0) for public Reddit posts, Facebook Groups and agency partner searches. Check your search plan and storage rights. A query includes a selected country as a hint. Public posts may have unknown locations and feeds are global.
4. Without index access use the search links in Buyers. Paste a public post and URL under Add a buyer request. Copy the draft, contact the buyer through an invited channel, then Mark sent. Record reply triggers classification and Telegram alerts. Agency websites and Facebook Groups require this manual messaging step. Private groups are not crawled.
5. Only in legacy mode. Optional native connectors require authorized accounts. Use LIVE_SEND=YES and SOCIAL_SEND=YES together only when ready. The scheduler can send one social response per tick on active days. It waits for a successful inbox check. Only native opportunities under 23 hours 54 minutes old are eligible. Keep the email flag off. Preview mode still sends owner notifications.
6. For Reddit supply a valid OAuth user REDDIT_TOKEN, REDDIT_AGENT and REDDIT_ALLOWED (comma-separated subreddit names without r/). Use approved commercial API access and communities that permit automated replies. Replace expired tokens or configure refresh credentials. Search uses read access. Replies require submit and inbox access. The bot posts a disclosed public response only on recent requests explicitly inviting comments with proposals, rates, quotes or offers. It checks the latest 100 inbox items for replies by the original poster. No private-message blasts.
7. For Facebook Page Messenger set FB_PAGE_ID and FB_PAGE_TOKEN with Page messaging access. The connector checks the latest 40 Page conversations and 12 messages in each. It responds only to recent incoming service requests, never to group members just because they posted. Keep the token current.
8. Set TELEGRAM_TOKEN and TELEGRAM_CHAT. Positive replies go to Handoff. Clear refusals close the conversation. A question or price concern can receive one clarification. Other replies go to Review. Check native inboxes for missed replies, particularly after weekends. The classifier uses phrases and can miss context.

## Legacy timing (paused)

- External POST every 10 minutes all Tuesday-Friday IST for queue checks, inbox polling, Drive sync and wake-up. This covers overnight hours on working days. Friday stops at midnight IST and Tuesday resumes at midnight. A missed trigger, host restart, long audit or outage can delay work.
- No fixed discovery time. An empty account starts on its first active tick. Each new batch waits until the current contacts are handled. Use Show pending to see blockers. This includes review, delivery checks and future delivery slots. Use Do not contact for excluded prospects. No-contact records, handoffs, replies and future follow-ups do not block. A search with no actionable results retries after an hour. A final send at the daily cap can start the next search. Further sends wait for capacity.
- Email 07:00-09:00 and 18:00-20:00 by recipient local time. End times excluded. The server runs Tuesday-Friday IST and the local weekday must also be Tuesday-Friday. Anything outside both windows rolls forward. Unresolved locations wait for an IANA time zone such as America/Los_Angeles. Install requirements.txt for coordinate-based time zone lookup.
- A single random email target of 5-10 applies from 17:30 to 08:30 IST across midnight. The session survives restarts and new discoveries. Initial emails, replies and follow-ups share the same target. Pacing is 900 minutes divided by the target, with a five-minute minimum. Delays never cause catch-up bursts. Uncertain attempts consume a slot. The 08:00 report is a snapshot before the session ends.
- Unsent email waits for the next eligible slot. The target can be missed when there are too few eligible leads, restricted local hours, outages or off days. Tuesday morning and Friday evening are partial sessions because the weekend pause takes priority. Spacing cannot guarantee inbox placement or prevent suspension.
- The two-minute minimum across channels still applies. Combined default 100 per IST day, including replies and follow-ups. Up to three unanswered follow-ups, seven days apart. HTTP 429 retries up to three times on direct API requests.
- The 08:00 IST report covers activity since the previous report. Friday activity after 08:00 carries into Tuesday. Pending Telegram alerts retry on later triggers. JSON updates on state changes. Sheet and workbook sync on ten-minute ticks.

## Optional integrations

- OpenStreetMap is enabled by default. Wikidata is optional. For Overture install `python -m pip install -r requirements-overture.txt` and set OVERTURE_ENABLED=YES. Use that requirements file in the Render build command too if memory permits.
- For Apollo company search, Foursquare places and Hunter generic domain emails, set each provider's KEY and a positive monthly CALLS value using .env.example. Defaults are zero. Check plan access, data-use rights and credit cost first. The counters measure lookup attempts, not invoice totals or retry credits.
- Google Maps search links are generated automatically. Optional MAPS_EMBED_KEY displays live maps on lead pages. Restrict the browser key to Maps Embed API and your dashboard origin. Google listings are not exported to Drive.
- Add PAGESPEED_KEY for mobile and desktop Lighthouse checks. Audits sample the homepage and up to five linked pages. Unavailable sites and missing listings are treated separately.
- Set GEMINI_KEY and GEMINI_MODEL for email proposals, or OLLAMA_MODEL with a local Ollama server. Optional PROFILE_FACTS accepts verified resume highlights. Provider requests include selected business details and these highlights. Templates handle missing keys or rejected output.
- Run `python -m unittest -q` for offline tests.
#   L e a d - G e n e r a t i n g - A u t o m a t i o n  
 