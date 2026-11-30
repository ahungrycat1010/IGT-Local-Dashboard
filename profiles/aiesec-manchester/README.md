# AIESEC in Manchester: IGT outreach profile

Scoutkin, set up to find growing SMEs in Greater Manchester, Merseyside, West Yorkshire and Lancashire.
It reads each company's website, scores the fit for international talent, and writes your email with the
blanks filled in for that company: their name, what they focus on, the candidate fields they'd hire for,
and one specific line about their site. **Every email waits for your approval before it is sent.**

## Run it for real (on your own computer)

```bash
# 1. once: install
git clone <this repo> && cd <repo>
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .

# 2. your personal details (name, email, companies already contacted), kept off GitHub
cp profiles/aiesec-manchester/config.local.example.yaml profiles/aiesec-manchester/config.local.yaml
#    then fill it in. It is listed in .gitignore, so it never gets uploaded.

# 3. put the booklet in place
#    profiles/aiesec-manchester/assets/Filling-the-Gap-Booklet.pdf

# 4. secrets, in the terminal you run it from (never in a file you commit)
export ANTHROPIC_API_KEY=sk-ant-...                    # or run `ant auth login` once
export SCOUTKIN_SMTP_PASSWORD='your-app-password'      # Google: Account > Security > App passwords

# 5. check everything, including logging in to Claude, SMTP and IMAP
cd profiles/aiesec-manchester
scoutkin doctor --live

# 6. start
scoutkin run                                           # open http://127.0.0.1:8765, press Start loop
```

Then work from the dashboard:
- **Approvals**: read each draft, edit if you like, Approve or Reject. Nothing sends until you approve.
- **Prospects**: every company found, its fit score and why, and the full conversation.
- **Overview**: emails sent, replies and meetings against your goals.

Want a rehearsal first? Set `sending.dry_run: true` in `config.yaml`: approved emails are saved to
`data/outbox/` instead of being sent.

## What it will and won't do

- Searches the four areas in rotation using OpenStreetMap. Coverage of offices there is patchy, so add
  companies you find elsewhere (LinkedIn, Companies House, events) with `scoutkin import companies.csv`
  or the Add box on the Prospects page.
- Skips everyone on the do-not-contact list (`exclude_names` in your `config.local.yaml`). Add the
  companies you've already emailed there. Anyone who replies "no thanks" or asks to stop is never
  emailed again.
- Sends at most 20 emails a day, weekdays 9am to 5pm UK time, and one follow-up after 5 days with no reply
  (also waiting for your approval).
- Reads replies in your inbox, works out what the person meant, and drafts the next message towards a
  15-minute call.

## Your template

`templates/cold_email.txt`. The agent writes the parts in `{{double braces}}`; how it writes each one is
set by `email.slot_hints` in `config.yaml`. Everything else is your wording, word for word.

Changes from the version you sent: "I hope this message finds you well" is removed (it is on the
AI-phrase ban list, so every draft would have been blocked), the call request and booklet mention were
said twice and are now said once, the booklet is a real attachment, and two typos are fixed. To put the
opener back, delete `I hope this message finds you` from `banned_phrases.txt` and add the line to the template.
