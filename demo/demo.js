/* Scoutkin view-only demo.
 * Answers the dashboard's /api/* requests from the sample data below, so the real dashboard page runs with
 * no server. Every action that would change something is refused with a short notice.
 * All companies, people and addresses here are made up (".example" domains). */
(function () {
  const NOW = Date.now();
  const ago = min => new Date(NOW - min * 60000).toISOString();

  const CHECK_NAMES = [
    "Recipient address", "Not on suppression list", "Not already cold-emailed", "No banned phrases",
    "No unfilled placeholders", "Subject present", "Subject ≤ 60 chars", "Subject not shouting",
    "Length 60–240 words", "At most 1 link(s)", "At most 1 exclamation mark(s)",
    "Personal detail is grounded in their site", "Mentions their business by name or detail",
    "Opt-out line present", "Attachment found",
  ];
  const checks = (fails = {}, kind = "cold") => CHECK_NAMES
    .filter(n => kind === "cold" || !["Not already cold-emailed", "Personal detail is grounded in their site",
      "Mentions their business by name or detail", "Attachment found", "Length 60–240 words"].includes(n))
    .map(n => ({name: n, ok: !(n in fails), detail: fails[n] || ""}));

  const SIGN = "Best regards,\nAlex Morgan\nGlobal Talent Programme";
  const FOOT = '\n\n--\nIf this isn\'t relevant right now, just reply "no thanks" and I won\'t email again.';
  const cold = (greet, name, line, focus, fields) => `Dear ${greet},

I'm Alex, part of the Global Talent team in Manchester. We help organisations access vetted, work-ready international talent quickly and affordably, and we manage visa sponsorship end-to-end as a government-recognised sponsor.

${line} Given ${name}${/s$/i.test(name) ? "'" : "'s"} focus on ${focus}, I thought it would be worth flagging: we're currently seeing strong interest from candidates in ${fields}, and could have the right fit for you.

Would you be open to a quick 15-minute call this week to explore where we might help? I've attached our programme booklet, which explains how it works.

Looking forward to hearing from you.

${SIGN}${FOOT}`;

  // ---------------------------------------------------------------- prospects
  const P = [
    {id: 1, name: "Northgate Data Labs", city: "Manchester", status: "meeting_booked", score: 88, contact: "Hannah",
     summary: "A 40-person data engineering consultancy building analytics platforms for retailers.",
     hook: "They launched a graduate data academy this autumn.", ev: "Our new Data Academy takes its first cohort of graduate engineers this autumn",
     fit: ["hires graduate data engineers every year", "growing team, three open roles on the careers page"], concerns: [],
     meeting: "Thu 4 Dec, 2:00pm"},
    {id: 2, name: "Ironbridge Robotics", city: "Leeds", status: "replied", score: 84, contact: "Tom",
     summary: "Designs warehouse picking robots and the control software that runs them.",
     hook: "They are expanding their Leeds test facility.", ev: "we are doubling the size of our Leeds test facility to support new customer trials",
     fit: ["mechatronics and embedded roles are hard to fill", "expanding facility"], concerns: ["may need security clearance for some roles"]},
    {id: 3, name: "Mersey Photonics", city: "Liverpool", status: "drafted", score: 81, contact: "Priya",
     summary: "Makes integrated photonic sensors for industrial inspection.",
     hook: "They opened a second optical test lab in Liverpool.", ev: "Our second optical test lab opened in Liverpool this summer",
     fit: ["specialist optics skills are scarce locally", "recent lab expansion"], concerns: []},
    {id: 4, name: "Pennine Cloud Systems", city: "Huddersfield", status: "meeting_proposed", score: 79, contact: "Daniel",
     summary: "A managed cloud and DevOps provider for UK manufacturers.",
     hook: "They are recruiting for a new 24/7 support team.", ev: "We're building a 24/7 platform support team and are recruiting now",
     fit: ["actively recruiting", "cloud and DevOps skills shortage"], concerns: []},
    {id: 5, name: "Copperleaf Digital", city: "Preston", status: "contacted", score: 76, contact: "",
     summary: "A digital marketing agency for B2B technology brands.",
     hook: "They won a regional agency award for B2B campaigns.", ev: "Named B2B Agency of the Year at the regional digital awards",
     fit: ["agency growth", "content and analytics roles"], concerns: ["small team, may hire slowly"]},
    {id: 6, name: "Saltaire Health Tech", city: "Bradford", status: "drafted", score: 74, contact: "",
     summary: "Builds patient booking and triage software for GP practices.",
     hook: "Their triage tool is now used by over 200 practices.", ev: "now used by more than 200 GP practices across the North of England",
     fit: ["fast-growing product", "software and data roles"], concerns: []},
    {id: 7, name: "Ribble Valley Analytics", city: "Blackburn", status: "contacted", score: 71, contact: "Grace",
     summary: "Forecasting and pricing analytics for food manufacturers.",
     hook: "They released a demand forecasting tool for bakeries.", ev: "our demand forecasting tool built specifically for bakeries and food producers",
     fit: ["data science roles"], concerns: ["no careers page"]},
    {id: 8, name: "Ancoats Product Studio", city: "Manchester", status: "drafted", score: 69, contact: "Leon",
     summary: "A product design and app development studio.",
     hook: "They rebuilt a ticketing app for a Manchester venue.", ev: "we rebuilt the ticketing app for one of Manchester's busiest music venues",
     fit: ["app developers and designers"], concerns: ["mostly freelancers"]},
    {id: 9, name: "Wirral Marine Engineering", city: "Birkenhead", status: "needs_email", score: 66, contact: "",
     summary: "Repairs and refits propulsion systems for commercial vessels.",
     hook: "They added a hybrid propulsion refit service.", ev: "a new hybrid propulsion refit service for coastal ferries",
     fit: ["engineering skills shortage"], concerns: ["no public email address"]},
    {id: 10, name: "Calder Fintech", city: "Halifax", status: "meeting_booked", score: 82, contact: "Sofia",
     summary: "Payment reconciliation software for credit unions.",
     hook: "They are hiring their first graduate developers.", ev: "we are hiring our first cohort of graduate developers",
     fit: ["hiring graduates", "software roles"], concerns: [], meeting: "Mon 8 Dec, 10:30am"},
    {id: 11, name: "Lune Software Co", city: "Lancaster", status: "meeting_booked", score: 77, contact: "Ben",
     summary: "Builds scheduling software for universities.",
     hook: "They partner with the local university on research software.", ev: "working with the university's research software engineering group",
     fit: ["software engineering roles"], concerns: [], meeting: "Tue 9 Dec, 3:00pm"},
    {id: 12, name: "Kirkstall Print Supplies", city: "Leeds", status: "disqualified", score: 34, contact: "",
     summary: "A print and stationery shop.", hook: "", ev: "", fit: [], concerns: ["retail business with no skilled hiring needs"]},
    {id: 13, name: "Bootle Logistics Group", city: "Bootle", status: "disqualified", score: 41, contact: "",
     summary: "Part of a national logistics group.", hook: "", ev: "", fit: [], concerns: ["subsidiary of a large corporate"]},
    {id: 14, name: "Halton Robotics", city: "Runcorn", status: "unsubscribed", score: 72, contact: "Owen",
     summary: "Automation cells for food packaging lines.",
     hook: "They supply automation cells for packaging lines.", ev: "automation cells for food packaging lines",
     fit: ["engineering roles"], concerns: []},
    {id: 15, name: "Moss Side Coffee Roasters", city: "Manchester", status: "disqualified", score: 22, contact: "",
     summary: "A coffee roastery and café.", hook: "", ev: "", fit: [], concerns: ["hospitality, no fit with the offer"]},
    {id: 16, name: "Trafford Cyber Ltd", city: "Manchester", status: "new", score: null, contact: "",
     summary: "", hook: "", ev: "", fit: [], concerns: []},
  ].map(p => {
    const slug = p.name.toLowerCase().replace(/[^a-z0-9]+/g, "");
    return Object.assign(p, {
      website: `https://${slug}.example`,
      email: p.status === "needs_email" || p.status === "new" ? null : `${(p.contact || "hello").toLowerCase()}@${slug}.example`,
      category: "office",
    });
  });
  const byId = Object.fromEntries(P.map(p => [p.id, p]));

  // ---------------------------------------------------------------- messages
  let mid = 100;
  const msg = (pid, o) => Object.assign({id: ++mid, prospect_id: pid, from_addr: "alex@globaltalent.example",
    message_id: `<demo-${mid}@scoutkin.example>`, in_reply_to: null, intent: null, intent_info: null, checks: [],
    note: null, sent_at: null}, o);
  const T = {};
  const thread = (pid, list) => { T[pid] = list; };

  thread(1, [
    msg(1, {direction: "out", kind: "cold", status: "sent", to_addr: byId[1].email, created_at: ago(9000), sent_at: ago(8990),
      subject: "International talent for Northgate Data Labs",
      body: cold("Hannah", "Northgate Data Labs", "I saw that your Data Academy takes its first graduate cohort this autumn.",
        "analytics platforms for retailers", "data engineering and analytics")}),
    msg(1, {direction: "in", kind: "inbound", status: "received", from_addr: byId[1].email, created_at: ago(7200),
      subject: "Re: International talent for Northgate Data Labs", intent: "wants_meeting",
      intent_info: {meaning: "Interested and wants to talk about two data engineering roles."},
      body: "Hi Alex, timely. We have two data engineering roles we're struggling to fill. Happy to talk."}),
    msg(1, {direction: "out", kind: "reply", status: "sent", to_addr: byId[1].email, created_at: ago(7000), sent_at: ago(6900),
      subject: "Re: International talent for Northgate Data Labs",
      body: "Hi Hannah,\n\nGreat to hear. Would Thursday 4 December at 2pm work for a 15-minute call? I'll send an invite.\n\nAlex"}),
    msg(1, {direction: "in", kind: "inbound", status: "received", from_addr: byId[1].email, created_at: ago(6000),
      subject: "Re: International talent for Northgate Data Labs", intent: "meeting_confirmed",
      intent_info: {meaning: "Accepted Thursday 4 December at 2pm."}, body: "Thursday at 2 works. See you then."}),
  ]);
  thread(2, [
    msg(2, {direction: "out", kind: "cold", status: "sent", to_addr: byId[2].email, created_at: ago(4300), sent_at: ago(4290),
      subject: "International talent for Ironbridge Robotics",
      body: cold("Tom", "Ironbridge Robotics", "I read that you're doubling the size of your Leeds test facility.",
        "warehouse picking robots and their control software", "mechatronics, embedded software and robotics")}),
    msg(2, {direction: "in", kind: "inbound", status: "received", from_addr: byId[2].email, created_at: ago(95),
      subject: "Re: International talent for Ironbridge Robotics", intent: "question",
      intent_info: {meaning: "Wants to know how long visa sponsorship takes before agreeing to a call."},
      body: "Thanks Alex. How long does the visa side usually take? We'd need someone by March."}),
  ]);
  const pendingCold = msg(3, {direction: "out", kind: "cold", status: "pending_approval", to_addr: byId[3].email, created_at: ago(14),
    subject: "International talent for Mersey Photonics",
    body: cold("Priya", "Mersey Photonics", "I saw that your second optical test lab opened in Liverpool this summer.",
      "integrated photonic sensors for industrial inspection", "optical engineering and embedded software"),
    checks: checks()});
  thread(3, [pendingCold]);
  const pennineIn = msg(4, {direction: "in", kind: "inbound", status: "received", from_addr: byId[4].email, created_at: ago(40),
    subject: "Re: International talent for Pennine Cloud Systems", intent: "proposes_time",
    intent_info: {meaning: "Wants a call and suggested Wednesday at 11am.", proposed_time: "Wednesday at 11am"},
    body: "Hi Alex, this could help with our new support team. Could we do Wednesday at 11?"});
  const pendingReply = msg(4, {direction: "out", kind: "reply", status: "pending_approval", to_addr: byId[4].email, created_at: ago(39),
    subject: "Re: International talent for Pennine Cloud Systems", in_reply_to: pennineIn.message_id,
    body: "Hi Daniel,\n\nWednesday at 11am works for me. I'll send an invite for 15 minutes.\n\nAlex",
    checks: checks({}, "reply"), note: "books_meeting:Wednesday at 11am"});
  thread(4, [
    msg(4, {direction: "out", kind: "cold", status: "sent", to_addr: byId[4].email, created_at: ago(3000), sent_at: ago(2990),
      subject: "International talent for Pennine Cloud Systems",
      body: cold("Daniel", "Pennine Cloud Systems", "I noticed you're building a 24/7 platform support team.",
        "managed cloud and DevOps for UK manufacturers", "cloud engineering and DevOps")}),
    pennineIn, pendingReply,
  ]);
  const blockedBody = cold("Leon", "Ancoats Product Studio", "I saw you rebuilt the ticketing app for a Manchester venue.",
    "product design and app development", "mobile development and UX design")
    .replace("could have the right fit for you.", "could help you leverage new talent.");
  const blocked = msg(8, {direction: "out", kind: "cold", status: "blocked", to_addr: byId[8].email, created_at: ago(22),
    subject: "International talent for Ancoats Product Studio", body: blockedBody,
    checks: checks({"No banned phrases": "leverage"})});
  thread(8, [blocked]);
  const saltaire = msg(6, {direction: "out", kind: "cold", status: "approved", to_addr: byId[6].email, created_at: ago(30),
    subject: "International talent for Saltaire Health Tech",
    body: cold("Saltaire Health Tech team", "Saltaire Health Tech", "I read that your triage tool is now used by more than 200 GP practices.",
      "patient booking and triage software for GP practices", "software engineering and health data"),
    checks: checks()});
  thread(6, [saltaire]);
  thread(10, [msg(10, {direction: "out", kind: "cold", status: "sent", to_addr: byId[10].email, created_at: ago(11000), sent_at: ago(10990),
    subject: "International talent for Calder Fintech",
    body: cold("Sofia", "Calder Fintech", "I saw you're hiring your first cohort of graduate developers.",
      "payment reconciliation software for credit unions", "software development and QA")})]);
  thread(14, [
    msg(14, {direction: "out", kind: "cold", status: "sent", to_addr: byId[14].email, created_at: ago(5000), sent_at: ago(4990),
      subject: "International talent for Halton Robotics",
      body: cold("Owen", "Halton Robotics", "I read about your automation cells for food packaging lines.",
        "automation for food packaging lines", "robotics and controls engineering")}),
    msg(14, {direction: "in", kind: "inbound", status: "received", from_addr: byId[14].email, created_at: ago(4000),
      subject: "Re: International talent for Halton Robotics", intent: "unsubscribe",
      intent_info: {meaning: "Asked not to be contacted again."}, body: "Please take us off your list, thanks."}),
  ]);
  const queue = [pendingCold, pendingReply, blocked, saltaire];

  // ---------------------------------------------------------------- events
  let eid = 0;
  const EV = [];
  const ev = (minAgo, stage, message, pid = null, level = "info") =>
    EV.push({id: ++eid, ts: ago(minAgo), level, stage, prospect_id: pid, prospect: pid ? byId[pid].name : null, message});
  [
    [400, "discover", "Searching West Yorkshire, England"],
    [399, "discover", "Added 12 new businesses"],
    [300, "crawl", "Reading https://ancoatsproductstudio.example", 8],
    [298, "score", "Moss Side Coffee Roasters: 22/100 skipped. hospitality, no fit with the offer", 15],
    [297, "score", "Kirkstall Print Supplies: 34/100 skipped. retail business with no skilled hiring needs", 12],
    [120, "discover", "Found Trafford Cyber Ltd (traffordcyber.example)", 16],
    [95, "inbox", "Reply from Ironbridge Robotics: question. Wants to know how long visa sponsorship takes before agreeing to a call.", 2],
    [60, "send", "Sent cold email to Copperleaf Digital <hello@copperleafdigital.example>", 5],
    [40, "inbox", "Reply from Pennine Cloud Systems: proposes time. Wants a call and suggested Wednesday at 11am.", 4],
    [39, "draft", "Reply to Pennine Cloud Systems drafted and waiting for approval", 4],
    [30, "approve", "You approved the cold email to sofia@calderfintech.example", 10],
    [22, "draft", "Cold email for Ancoats Product Studio blocked by pre-send checks: No banned phrases (leverage). Edit it in Approvals.", 8, "warn"],
    [16, "score", "Mersey Photonics: 81/100 qualified. specialist optics skills are scarce locally; recent lab expansion", 3],
    [14, "draft", "Cold email for Mersey Photonics ready for your approval", 3],
    [9, "draft", "Wirral Marine Engineering: no email found. Add one in the dashboard to continue.", 9, "warn"],
    [5, "send", "1 approved email(s) waiting for the send window"],
  ].forEach(a => ev(...a));
  ev(1, "loop", "Loop running: next pass in 5 minutes");

  // a little live activity so the demo feels like the agent is working
  const LIVE = [
    ["crawl", "Reading https://traffordcyber.example", 16],
    ["crawl", "Trafford Cyber Ltd: read 4 page(s), found hello@traffordcyber.example", 16],
    ["score", "Trafford Cyber Ltd: 78/100 qualified. security engineers in short supply; new Manchester office", 16],
    ["draft", "Cold email for Trafford Cyber Ltd ready for your approval", 16],
    ["inbox", "No new replies"],
    ["send", "Daily cap check: 6 of 20 sent today"],
  ];
  const STAGES = ["discover", "crawl", "score", "draft", "inbox", "send", "idle"];
  let liveI = 0, stageI = 0;
  setInterval(() => {
    const [stage, message, pid] = LIVE[liveI++ % LIVE.length];
    EV.push({id: ++eid, ts: new Date().toISOString(), level: "info", stage, prospect_id: pid || null,
      prospect: pid ? byId[pid].name : null, message});
  }, 7000);
  setInterval(() => { stageI = (stageI + 1) % STAGES.length; }, 2500);

  // ---------------------------------------------------------------- state & config
  const counts = {};
  P.forEach(p => { counts[p.status] = (counts[p.status] || 0) + 1; });
  Object.assign(counts, {contacted: 24, disqualified: 17, excluded: 7, new: 6});
  const state = () => ({
    running: true, stage: STAGES[stageI], last_tick_at: ago(1), next_tick_at: new Date(NOW + 240000).toISOString(),
    counts, pending_approval: queue.filter(m => m.status !== "approved").length, replies: 9, sent_total: 38,
    sent_today: 6, daily_cap: 20, dry_run: false, require_approval: true, llm_provider: "claude",
    model: "claude-opus-5-5", llm_calls: 214, in_window: true, meetings_booked: 3,
    goals: {emails_sent: 100, replies: 20, meetings: 5},
    meetings: P.filter(p => p.status === "meeting_booked").map(p => ({id: p.id, name: p.name, meeting_time: p.meeting})),
  });
  const BANNED = ["I hope this email finds you well", "I hope this message finds you", "I came across your", "I wanted to reach out",
    "I'm reaching out", "quick question", "delve", "in today's fast-paced", "game-changer", "revolutionize", "cutting-edge",
    "unlock", "elevate", "empower", "leverage", "synergy", "seamless", "streamline", "robust", "holistic", "tapestry",
    "testament to", "furthermore", "moreover", "rest assured", "touch base", "circle back", "deep dive", "win-win",
    "don't hesitate", "at your earliest convenience", "act now", "limited time", "guaranteed", "em dash (—)"];
  const config = {
    business: {sender_name: "Alex Morgan", sender_company: "Global Talent Programme",
      what_i_sell: "Vetted, work-ready international talent for UK organisations, with visa sponsorship handled end-to-end.",
      ideal_customer: "Growing SMEs in Greater Manchester, Merseyside, West Yorkshire and Lancashire.",
      timezone: "Europe/London"},
    discovery: {areas: ["Greater Manchester, England", "Merseyside, England", "West Yorkshire, England", "Lancashire, England"],
      categories: ["office=it", "office=engineering", "office=consulting", "office=research"]},
    claude: {provider: "claude", model: "claude-opus-5-5", effort: "medium"},
    scoring: {min_score: 60},
    sending: {require_approval: true, daily_cap: 20, window: {days: ["mon", "tue", "wed", "thu", "fri"], start: "09:00", end: "17:00"}},
    note: "Sample settings for this demo. No real accounts are connected.",
    banned_phrases: BANNED,
    template: {subject: "International talent for {{business_name}}",
      body: "Dear {{first_name}},\n\nI'm Alex, part of the Global Talent team in Manchester. We help organisations access vetted, work-ready international talent quickly and affordably, and we manage visa sponsorship end-to-end as a government-recognised sponsor.\n\n{{personal_line}} Given {{business_possessive}} focus on {{company_focus}}, I thought it would be worth flagging: we're currently seeing strong interest from candidates in {{candidate_fields}}, and could have the right fit for you.\n\nWould you be open to a quick 15-minute call this week to explore where we might help? I've attached our programme booklet, which explains how it works.\n\nLooking forward to hearing from you.\n\n" + SIGN},
  };
  const suppression = [
    {email: "owen@haltonrobotics.example", reason: "unsubscribe", ts: ago(4000)},
    {email: "info@formerclient.example", reason: "bounce", ts: ago(20000)},
  ];

  // ---------------------------------------------------------------- the fake API
  const listRow = p => ({id: p.id, name: p.name, website: p.website, email: p.email, status: p.status, score: p.score,
    hook: p.hook, contact_name: p.contact, category: p.category, meeting_time: p.meeting || null, updated_at: ago(30), error: null});
  const detail = p => Object.assign(listRow(p), {
    summary: p.summary, hook_evidence: p.ev, followups_sent: 0, address: p.city,
    score_info: p.score == null ? null : {fit_reasons: p.fit, concerns: p.concerns},
    site_text: p.summary ? `[${p.name}] ${p.summary} ${p.ev ? p.ev + "." : ""} Based in ${p.city}.` : "",
    thread: T[p.id] || [], events: EV.filter(e => e.prospect_id === p.id).slice().reverse(),
  });
  const queueRows = () => queue.map(m => {
    const p = byId[m.prospect_id];
    const parent = m.in_reply_to && (T[m.prospect_id] || []).find(x => x.message_id === m.in_reply_to);
    return Object.assign({}, m, {prospect: p.name, score: p.score, hook: p.hook, hook_evidence: p.ev, website: p.website,
      summary: p.summary},
      parent ? {replying_to: {body: parent.body, intent: parent.intent, meaning: parent.intent_info.meaning}} : {});
  });

  function route(path) {
    const u = new URL(path, "http://demo.local");
    const p = u.pathname;
    if (p === "/api/state") return state();
    if (p === "/api/events") return EV.slice().reverse().slice(0, +(u.searchParams.get("limit") || 200));
    if (p === "/api/queue") return queueRows();
    if (p === "/api/prospects") {
      const s = u.searchParams.get("status");
      return P.filter(x => !s || x.status === s).sort((a, b) => (b.score ?? -1) - (a.score ?? -1)).map(listRow);
    }
    const m = p.match(/^\/api\/prospects\/(\d+)$/);
    if (m && byId[m[1]]) return detail(byId[m[1]]);
    if (p === "/api/config") return config;
    if (p === "/api/suppression") return suppression;
    return null;
  }

  // toast for refused actions
  const toast = document.createElement("div");
  toast.id = "demo-toast";
  toast.setAttribute("role", "status");
  toast.hidden = true;
  document.addEventListener("DOMContentLoaded", () => document.body.appendChild(toast));
  let toastTimer;
  function notice() {
    toast.textContent = "This is a view-only demo with sample data, so actions are turned off.";
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toast.hidden = true; }, 3200);
  }
  const json = (body, status = 200) => new Response(JSON.stringify(body), {status, headers: {"Content-Type": "application/json"}});
  const realFetch = window.fetch.bind(window);
  window.fetch = async (input, opts = {}) => {
    const url = typeof input === "string" ? input : input.url;
    if (!url.startsWith("/api/")) return realFetch(input, opts);
    if ((opts.method || "GET").toUpperCase() !== "GET") {
      notice();
      return json({detail: "View-only demo: actions are turned off."}, 403);
    }
    const body = route(url);
    return body == null ? json({detail: "Not found"}, 404) : json(body);
  };
  // refused actions reject their promise; that is expected here, so keep it out of the console
  window.addEventListener("unhandledrejection", e => {
    if (String(e.reason && e.reason.message).includes("View-only demo")) e.preventDefault();
  });
  window.alert = () => {};
})();
