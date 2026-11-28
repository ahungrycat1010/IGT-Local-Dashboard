from scoutkin.banlist import BanList
from scoutkin.presend import evidence_on_site, run_checks, passed
from scoutkin.template import Template, unfilled


def test_banlist_matches_case_quotes_and_boundaries():
    bl = BanList(["I hope this email finds you well", "leverage", "re:!{2,}"])
    assert bl.find("i hope this email finds you WELL") == ["I hope this email finds you well"]
    assert bl.find("We leverage tools") == ["leverage"]
    assert bl.find("leveraged") == []          # word boundary
    assert bl.find("wow!!") == ["re:!{2,}"]
    assert "em dash (—)" in bl.find("one thing — another")


def test_banlist_normalizes_curly_quotes():
    bl = BanList(["in today's fast-paced"])
    assert bl.find("In today’s fast-paced world")


def test_template_slots_and_render():
    t = Template.parse("Subject: Hi {{business_name}}\n\nHi {{first_name}},\n{{personal_line}}\n{{why_us}}")
    assert t.ai_slots() == ["personal_line", "why_us"]
    s, b = t.render({"business_name": "Acme", "first_name": "Jo", "personal_line": "x"})
    assert s == "Hi Acme" and "{{why_us}}" in b
    assert unfilled(b) == ["why_us"]


def test_evidence_grounding():
    site = "We have been family run since 1998, by Marco & sons."
    assert evidence_on_site("family run since 1998, by Marco", site)
    assert not evidence_on_site("family owned since 1990", site)


def test_presend_blocks_bad_email(cfg, db):
    bl = BanList(["leverage"])
    pid = db.add_prospect(name="Acme", domain="acme.test", email="a@acme.test", site_text="We sell blue widgets every day.",
                          hook="blue widgets", hook_evidence="We sell blue widgets every day")
    p = db.prospect(pid)
    checks = run_checks(cfg, db, bl, kind="cold", to_addr="a@acme.test", subject="HELLO THERE!!",
                        body="We leverage {{thing}} for Acme.", prospect=p)
    bad = {c["name"] for c in checks if not c["ok"]}
    assert "No banned phrases" in bad
    assert "No unfilled placeholders" in bad
    assert "Subject not shouting" in bad
    assert "Opt-out line present" in bad
    assert not passed(checks)
    db.suppress("a@acme.test", "unsubscribe")
    checks = run_checks(cfg, db, bl, kind="reply", to_addr="a@acme.test", subject="Re: x", body="ok", prospect=p)
    assert not passed(checks)


def test_default_templates_pass_ban_list():
    from pathlib import Path
    d = Path(__file__).parents[1] / "scoutkin" / "defaults"
    bl = BanList.load(d / "banned_phrases.txt")
    for name in ("cold_email.txt", "followup_email.txt"):
        assert bl.find(Template.load(d / name).fixed_text()) == [], name
