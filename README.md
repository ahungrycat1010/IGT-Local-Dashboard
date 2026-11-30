# Scoutkin

An open source prospecting agent for people who sell to local businesses.

Scoutkin finds local businesses, reads their websites, and scores how relevant they are to what you sell. It writes each good fit a cold email from **your** template, with one line about something specific it read on their site. It reads every reply, works out what the person meant, and drafts the next message to move the conversation toward a meeting.

**Nothing goes out without you.** Every email, whether a first touch, a follow-up or a reply, waits in the dashboard for your approval by default.

```
discover ─▶ read site ─▶ score ─▶ draft ─▶ pre-send checks ─▶ YOUR APPROVAL ─▶ final check ─▶ send
                                                                                              │
         meeting booked ◀── draft reply ◀── work out what they meant ◀── read replies ◀────────┘
```

## What it does

| Stage | What happens |
|---|---|
| **Discover** | Searches OpenStreetMap (free, open data) for businesses in your area matching tags like `shop=hairdresser` or `amenity=dentist` that list a website. You can also import a CSV or add businesses by hand. |
| **Read** | Fetches the homepage plus a few useful pages (about, services, contact). Respects `robots.txt`. Picks up a contact email if one is published. |
| **Score** | Claude scores relevancy 0–100 against your offer, ideal customer and disqualifiers, and gives reasons and concerns. It also pulls one **specific detail** with an **exact quote** from the site. Scoutkin checks the quote really appears on the site, so the detail is real and not made up. |
| **Write** | Fills in your template. Data fields (`{{first_name}}`, `{{business_name}}` …) come from what it found. `{{personal_line}}` and any other placeholder you invent are written by the model, under strict style rules. |
| **Ban list** | A hard list of AI-sounding phrases (`banned_phrases.txt`), plus em dashes. If a draft uses one, the model rewrites it. If it still fails, the draft is blocked. |
| **Pre-send check** | 15+ checks run when a draft is created, again when you edit or approve it, and **once more right before sending**. Any failure blocks the email. |
| **Approve** | Edit, re-check, approve, redraft or reject each email in the dashboard. |
| **Send** | SMTP, within your send window and daily cap. **Dry run is on by default**, so emails are saved to `data/outbox/*.eml` until you switch it off. |
| **Replies** | Reads your inbox over IMAP and matches replies to prospects by email headers. It classifies what they meant (wants a meeting, proposes a time, question, objection, not now, referral, not interested, unsubscribe, out of office, bounce) and writes it as one plain sentence. |
| **Converse** | Drafts the next reply for that intent: offers times or your booking link, accepts a proposed time, answers questions without inventing facts, or backs off politely. Unsubscribes and "no thanks" go on the suppression list for good. Bounces are suppressed too. |
| **Follow up** | Optional follow-ups after N days with no reply, up to a maximum you set. These need your approval too, and any reply cancels them. |
| **Dashboard** | A local web page under a drifting WebGL cloud sky. Scoutkin waves hello in the middle, and three ladybugs fly around carrying the links to **Overview** (progress bars toward your goals for emails sent, replies and meetings, plus a pie chart of the three), **Prospects** and **Approvals**, all on one page. Overview also has a live activity feed and the pipeline. Goals are set in `dashboard.goals`. |

### The pre-send checks

Recipient address is valid · not on the suppression list · prospect still active · not already cold-emailed · **no banned phrases** · no unfilled `{{placeholders}}` or `[insert …]` · subject present, ≤ 60 characters and not shouting · word count in range · link limit · exclamation limit · **the specific detail is backed by a quote found on their site** · it mentions their business · opt-out line present · physical address in the footer. When sending, Scoutkin also checks the approval, the send window and the daily cap.

## View-only demo

`demo/` is a view-only build of the dashboard that runs entirely in the browser on sample data (made-up
companies, `.example` addresses): the sky, Scoutkin, the ladybugs and every page work, and actions are turned
off. Serve the folder with any static host (e.g. GitHub Pages, or `python -m http.server` inside `demo/`).
Rebuild it after changing the dashboard with `python scripts/build_demo.py`.

**Deploy the demo to Vercel:** import this repository at vercel.com (Add New → Project) and press Deploy.
`vercel.json` points Vercel at the `demo/` folder, with nothing to install or build. Every push to `main`
redeploys it. Only the demo goes on Vercel; the real agent needs an always-on machine and runs locally.

## Quick start

```bash
git clone <this repo> scoutkin && cd scoutkin
python -m venv .venv && source .venv/bin/activate
pip install -e .

mkdir ~/my-outreach && cd ~/my-outreach
scoutkin init                  # creates config.yaml, templates/, banned_phrases.txt

# Try it with no API key and nothing sent (Claude is simulated):
scoutkin --fake run            # open http://127.0.0.1:8765
```

Then set it up for real:

1. Edit `config.yaml`: fill in `what_i_sell`, `ideal_customer`, `disqualifiers`, your `area` and `categories`, and your `physical_address` (it's legally required in the footer in most places).
2. Put your template in `templates/cold_email.txt` (format below). Run `scoutkin lint` to check your own wording against the ban list.
3. `export ANTHROPIC_API_KEY=sk-ant-...`
4. `scoutkin run`, open the dashboard and press **Run once** or **Start loop**.
5. Approve a few drafts while still in dry run, and read the `.eml` files in `data/outbox/`.
6. When you're happy, add SMTP/IMAP settings, `export SCOUTKIN_SMTP_PASSWORD=...` (for Gmail or Google Workspace, use an app password), and set `sending.dry_run: false`.

## Your template

```
Subject: Quick idea for {{business_name}}

Hi {{first_name}},

{{personal_line}}

I run {{sender_company}}. {{one_sentence_on_how_what_we_sell_helps_this_specific_business}}

Would you be open to a 15 minute call next week to see if it's a fit?

{{sender_name}}
```

- **Filled from data:** `first_name` (if the site names the owner; otherwise `fallback_name`, e.g. "there" or "{{business_name}} team"), `business_name`, `business_possessive` (Acme's / Barbers'), `website`, `city`, `category`, `sender_name`, `sender_title`, `sender_company`, `booking_link`, `physical_address`, `availability`.
- **Written by the model:** `personal_line` (the line about something specific on their site), plus **any other placeholder you make up**. Its name is the instruction, e.g. `{{one_short_question_about_how_they_handle_bookings}}`.
- Everything else is your exact wording and is never rewritten.
- The compliance footer (`email.footer`) is added automatically.

## Profiles

A profile is a ready-made working folder (config, templates, ban list) for one outreach campaign. Run Scoutkin
from inside it. `profiles/aiesec-manchester/` is set up for AIESEC in Manchester's Global Talent outreach to
SMEs in the North West and West Yorkshire: see its README for running it for real.

Useful settings for real campaigns:
- `discovery.areas`: several areas searched in rotation; `discovery.exclude_names` / `exclude_domains`: a
  do-not-contact list (e.g. companies you already emailed by hand).
- `email.attachments`: files attached to every first email (e.g. a brochure PDF). Cold emails are blocked
  until the file exists.
- `email.slot_hints`: how the agent should fill each blank in your template.
- `email.fallback_name`: the greeting when no contact name is found, e.g. `"{{business_name}} team"`.
- `email.require_address`: set `false` where a postal address isn't legally needed (e.g. UK B2B).

## Commands

```
scoutkin init             set up a working folder
scoutkin run              dashboard + loop (press Start, or set agent.autostart: true)
scoutkin tick             run one pass in the terminal
scoutkin import file.csv  add prospects (columns: name, website, email, phone, address, category, contact_name)
scoutkin lint             check your templates against the ban list
scoutkin doctor [--live]  readiness check before running for real (--live logs in to Claude, SMTP, IMAP)
scoutkin --fake <cmd>     simulate the model; no API calls
```

## Claude

Every thinking step in the loop runs on Claude through the official Anthropic SDK (`claude.model`, default `claude-opus-5-5`). `claude.effort` trades care for cost: `medium` is the default, and `low` is cheaper for high-volume scoring. Each prospect costs about 2–3 calls (score + write), and each reply about 2 (understand + draft). If Claude declines a request, `claude.fallbacks: true` has the API retry it on a fallback model automatically.

Credentials come from `ANTHROPIC_API_KEY`, or from an `ant auth login` profile.

## Safety defaults

- `sending.require_approval: true`. Turn it off only if you want emails that pass every check to go out on their own. The dashboard shows a warning banner while it's off.
- `sending.dry_run: true`. Nothing is sent until you switch it off.
- `sending.daily_cap: 20`, plus a weekday business-hours send window in your timezone.
- The dashboard binds to `127.0.0.1` only. It has no login, so don't expose it to a network.
- Secrets come from environment variables only and never appear in the dashboard.
- The crawler identifies itself (`ScoutkinBot`) and obeys `robots.txt`.

You are responsible for following the email laws where you and your recipients are (CAN-SPAM, GDPR/PECR, CASL …). Scoutkin adds an opt-out line and your address, and honours opt-outs for good, but it can't tell whether you're allowed to email someone.

## Project layout

```
scoutkin/
  agent.py         the loop and every stage
  discovery.py     OpenStreetMap search, CSV import
  crawler.py       website reader
  scorer.py        relevancy scoring + verified specific detail
  writer.py        template filling with ban-list rewrites
  banlist.py       hard ban list
  presend.py       pre-send checks
  conversation.py  reply understanding + next-message drafting
  mailer.py        SMTP / dry-run outbox / IMAP
  llm.py           Claude API wrapper (+ offline fake)
  dashboard/       FastAPI server + single-page UI
  defaults/        files copied by `scoutkin init`
tests/             pytest suite, including an end-to-end run against a local test site
```

Run the tests with `pip install -e .[dev] && pytest`.

## Credits

Smooth scrolling by [Lenis](https://github.com/darkroomengineering/lenis) 1.3.27 by darkroom.engineering (MIT),
vendored in `scoutkin/dashboard/static/vendor/` with its licence. The dashboard reveals its content as it scrolls
into view (fade and rise, in sequence, both scroll directions); both honour reduced-motion settings.

## License

MIT
