"""Self-check for sanitize.py. Run: python tests/test_sanitize.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sanitize import build_rules, lower_vocab, person_label, sanitize_name, sanitize_text  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    names, org = Path(tmp) / "names.txt", Path(tmp) / "org.csv"
    names.write_text("# people\nJane Doerr\nJane\nMax\nAna Ruiz-Soto\nChristopher Vale\nZorina Rowe\nMark Twain\nLong Nguyen\nIntune Enrollment\nCasper Reyes\nLong Beach\nAcme Eats\n", encoding="utf-8")
    org.write_text("real,label\nAcme Eats,Company A\nAcme,Company A\nAcme Harbor,Venue 1\nAESB,V1SB\n", encoding="utf-8")
    rules = build_rules(names, org, frozenset({"mark", "will", "max"}), frozenset({"Casper"}), ("AC", "ZZ"))

text = (
    "Jane Doerr (jane.doerr@acme-eats.com, 619-555-0142) at Acme Eats called. "
    "Jane said jdoerr and Max reset LAPTOP-7F3KQ2 at 10.0.4.22, MAC 3C:52:82:1A:9F:00. "
    "Key ID 6a1b2c3d-1111-2222-3333-444455556666, recovery 111111-222222-333333-444444-555555-666666-777777-888888. "
    "Service Tag: 5CD1234XYZ. See https://acme.sharepoint.com/sites/IT and https://learn.microsoft.com/x. "
    "We will check it. Error 0x80090030 stays. Ana Ruiz-Soto and Ana Ruiz Soto both called. "
    "Temp password: Welcome2026! and the api key is sk-ant-api03-AbCdEf1234567890xyzQRS. "
    "Client secret = 8Q~xYz. Graph token eyJhbGciOiJIUzI1.eyJzdWIiOiIxMjM0.SflKxwRJSMeKKF2QT4fw done. "
    "| Device name | CHRISTOPHER |  Computer name: FRONTDESK9. MAX SPEED and WILL NOT stay. "
    "Laptop AC2025004 and ZZ20251 reimaged; Devices > ZZ2026Odalys rotated; KB5034441 stays. "
    "The user (Zorina) forwarded it; Mark the ticket done. Manager PC (AESB-MGR) on Acme_Harbor_IoT, subnet 172.16.9.x. "
    "| Service Tag | Q7XKZP2 | Intune record LT-Q7XKZP2-SF deleted. "
    "Log at C:\\Users\\zorina\\AppData showed ZORINA-PC; user zorina logged in; we will mark it. Long Beach store; Intune policy; Casper backup; Long Nguyen called. DLs AcmeEatsHR and acmeeats1 plus acme02; site acmeeats and list AcmeEats_x002d_Docs; Luminous stays."
)
clean, counts = sanitize_text(text, rules)
label = person_label("Jane Doerr")

for leaked in ["Doerr", "doerr", "Acme", "619-555", "10.0.4.22", "3C:52", "6a1b2c3d", "111111-", "5CD1234XYZ",
               "LAPTOP-7F3KQ2", "sharepoint", "Max ", "Ruiz", "Soto", "Welcome2026", "sk-ant", "8Q~", "eyJ"]:
    assert leaked not in clean, f"leaked {leaked!r}: {clean}"
assert clean.count(label) == 3, clean  # full name, single first name, and jdoerr username all map to one label
assert "will check" in clean and "0x80090030" in clean and "learn.microsoft.com" in clean, clean
assert "CHRISTOPHER" not in clean and "FRONTDESK9" not in clean, clean
assert "MAX SPEED" in clean and "WILL NOT" in clean, clean  # short all-caps words survive
for leaked in ["Zorina", "ZORINA", "zorina", "AESB", "Acme_Harbor", "Harbor", "172.16.9", "Q7XKZP2", "AcmeEats", "acmeeats", "acme02"]:
    assert leaked not in clean, f"leaked {leaked!r}: {clean}"
assert "Long Beach store" in clean and "Intune policy" in clean and "Casper backup" in clean, clean
assert "Nguyen" not in clean, clean  # full name still masked even though "Long" alone is not
assert "Mark the ticket" in clean and "Luminous" in clean and "CompanyAHR" in clean and "CompanyA02" in clean, clean  # first name that is also a normal word stays
assert "AC2025004" not in clean and "ZZ20251" not in clean and "Odalys" not in clean and "KB5034441" in clean, clean

stem, _ = sanitize_name("8-18-2026-AC2025004_TPM_Pluton_Sign-In_Lockout_Resolution", rules, underscores=True)
assert stem == "8-18-2026-[ASSET]_TPM_Pluton_Sign-In_Lockout_Resolution", stem

stem, _ = sanitize_name("10-05-2026-Lenovo_82LU_Charging_Issue_CHRISTOPHER", rules, underscores=True)
assert "CHRISTOPHER" not in stem and stem.endswith(person_label("Christopher Vale")), stem

folder, _ = sanitize_name("YieldMaster_Handoff_Package_v2_2026-07-10_Final", rules, underscores=False)
assert folder == "YieldMaster_Handoff_Package_v2_2026-07-10_Final", folder  # not mistaken for a secret
assert counts["userpath"] == 1 and counts["email"] == 1 and counts["ip"] == 2 and counts["serial"] == 2, counts

stem, _ = sanitize_name("10-02-2026-Jane_Doerr_TPM_SignIn", rules, underscores=True)
assert stem == f"10-02-2026-{label}_TPM_SignIn", stem

# A name lowercase in one doc is still a name; a word lowercase in 3+ docs is ordinary text.
v = lower_vocab(["path c:/users/zorina", "we will go", "it will work", "you will see"], min_docs=3)
assert "will" in v and "zorina" not in v, v
# Lowercase in 3+ docs but mostly capitalized = still a name.
v = lower_vocab(["zorina Zorina ZORINA", "zorina Zorina", "zorina Zorina", "will Will", "we will", "you will"],
                min_docs=3, majority=True)
assert "will" in v and "zorina" not in v, v

print("sanitize self-check passed")
print(clean)
