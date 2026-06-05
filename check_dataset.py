"""
check_dataset.py
================
Quality-assurance script for dative_dataset.json (single combined file).

Checks:
  1. File loads without errors and has expected keys
  2. Sentence count matches metadata
  3. All required fields present and non-empty in every record
  4. No duplicate sentences
  5. Proportion checks for every categorical field
  6. Verb morphology consistency (singular subject -> 3sg verb form)
  7. Sentence surface string is reconstructable from its fields
  8. Vocabulary coverage (every lexicon item appears at least once)
  9. ID format and uniqueness
 10. Lexicon containment: every word token in every sentence comes
     from the declared lexicon — nothing extra

Usage:
    python check_dataset.py
    python check_dataset.py --file path/to/dative_dataset.json
"""

import json
import sys
import argparse
from collections import Counter
from pathlib import Path

# ── CLI ───────────────────────────────────────────────────────────────────────

parser = argparse.ArgumentParser()
parser.add_argument("--file", default="dative_dataset.json",
                    help="Path to the combined dataset JSON file")
args = parser.parse_args()

DATA_PATH = Path(args.file)

# ── HELPERS ───────────────────────────────────────────────────────────────────

PASS = "  ✓"
FAIL = "  ✗"
WARN = "  !"

results = []   # list of (label, passed: bool, detail: str)

def check(label, condition, detail=""):
    mark = PASS if condition else FAIL
    results.append((label, condition, detail))
    print(f"{mark}  {label}" + (f"  —  {detail}" if detail else ""))
    return condition

def warn(label, detail=""):
    results.append((label, None, detail))
    print(f"{WARN}  {label}" + (f"  —  {detail}" if detail else ""))

def section(title):
    print(f"\n{'━' * 68}")
    print(f"  {title}")
    print(f"{'━' * 68}")

def pct(n, total):
    return f"{n:,}  ({n/total*100:.1f}%)"


# ── LOAD ──────────────────────────────────────────────────────────────────────

section("LOADING FILE")

try:
    with open(DATA_PATH, encoding="utf-8") as f:
        data = json.load(f)
    print(f"  Loaded {DATA_PATH}  ({DATA_PATH.stat().st_size / 1e6:.1f} MB)")
except FileNotFoundError:
    print(f"{FAIL}  File not found: {DATA_PATH}")
    sys.exit(1)
except json.JSONDecodeError as e:
    print(f"{FAIL}  JSON parse error in {DATA_PATH}: {e}")
    sys.exit(1)

all_sents = data["sentences"]

# ── 1. STRUCTURE ──────────────────────────────────────────────────────────────

section("1. FILE STRUCTURE")

check("file has 'metadata' key",  "metadata"  in data)
check("file has 'sentences' key", "sentences" in data)

# ── 2. COUNTS ─────────────────────────────────────────────────────────────────

section("2. SENTENCE COUNT")

n_total   = len(all_sents)
meta_total = data["metadata"].get("total_sentences")

check("Sentence count matches metadata",
      n_total == meta_total,
      f"{n_total:,} sentences, metadata says {meta_total}")

print(f"\n  Total sentences: {n_total:,}")

# ── 3. REQUIRED FIELDS ────────────────────────────────────────────────────────

section("3. REQUIRED FIELDS IN EVERY RECORD")

REQUIRED = [
    "sentence_id", "sentence", "form", "subject", "subject_number",
    "verb", "verb_surface", "verb_class", "recipient",
    "recipient_type", "theme", "theme_length",
]

missing_fields = set()
empty_fields   = set()
for rec in all_sents:
    for field in REQUIRED:
        if field not in rec:
            missing_fields.add(field)
        elif not rec[field]:
            empty_fields.add(field)
check("All required fields present in every record",
      len(missing_fields) == 0,
      f"missing: {sorted(missing_fields)}" if missing_fields else "")
check("No empty field values",
      len(empty_fields) == 0,
      f"empty: {sorted(empty_fields)}" if empty_fields else "")

# ── 4. FIELD VALUE VALIDATION ─────────────────────────────────────────────────

section("4. FIELD VALUE VALIDATION  (allowed values per field)")

ALLOWED = {
    "form":           {"PO", "DO"},
    "subject_number": {"singular", "plural"},
    "verb_class":     {"alternating", "non_alternating"},
    "recipient_type": {"animate", "inanimate", "pronoun"},
    "theme_length":   {"short", "long"},
}

for field, allowed in ALLOWED.items():
    bad = [r["sentence_id"] for r in all_sents
           if r.get(field) not in allowed]
    check(f"{field} only contains {allowed}",
          len(bad) == 0,
          f"{len(bad)} bad records" if bad else "")

# ── 5. DUPLICATE SENTENCES ────────────────────────────────────────────────────

section("5. DUPLICATE SENTENCES")

sentence_set = set(r["sentence"] for r in all_sents)
n_dupes      = n_total - len(sentence_set)

check("No duplicate sentences",
      n_dupes == 0,
      f"{n_dupes} duplicates" if n_dupes else "")

if n_dupes > 0:
    c = Counter(r["sentence"] for r in all_sents)
    print("    Most repeated:")
    for sent, cnt in c.most_common(5):
        print(f"      x{cnt}  \"{sent}\"")

# ── 6. DUPLICATE IDs ─────────────────────────────────────────────────────────

section("6. SENTENCE ID UNIQUENESS AND FORMAT")

import re

ids    = [r["sentence_id"] for r in all_sents]
id_set = set(ids)
check("No duplicate sentence_ids",
      len(id_set) == len(ids),
      f"{len(ids) - len(id_set)} duplicates" if len(id_set) != len(ids) else "")

bad_format = [i for i in ids if not re.fullmatch(r"sent_\d{5}", i)]
check("All IDs match 'sent_NNNNN' format",
      len(bad_format) == 0,
      f"{len(bad_format)} malformed" if bad_format else "")

# ── 7. PROPORTION CHECKS ─────────────────────────────────────────────────────

section("7. PROPORTION CHECKS")

TOLERANCE = 5.0

def check_proportion(sents, field, expected_counts, note="", among=None):
    if among:
        pop = [r for r in sents if all(r.get(k) == v for k, v in among.items())]
        pop_label = f" (among {among})"
    else:
        pop = sents
        pop_label = ""
    n   = len(pop)
    cnt = Counter(r[field] for r in pop)
    print(f"\n  field: {field}{pop_label}  (n={n:,})")
    for val, target_pct in sorted(expected_counts.items()):
        observed = cnt.get(val, 0)
        obs_pct  = observed / n * 100 if n else 0
        diff     = abs(obs_pct - target_pct)
        ok       = diff <= TOLERANCE
        mark     = PASS if ok else FAIL
        print(f"    {mark}  {val:<20} {observed:>7,}  "
              f"obs={obs_pct:.1f}%  target={target_pct:.0f}%  diff={diff:.1f}pp")
    if note:
        print(f"         Note: {note}")

print("\n  ── Form distribution ──")
check_proportion(all_sents, "form",
                 {"PO": 55, "DO": 45},
                 note="Overall ~55:45 because 10% non-alternating verbs are PO-only")
check_proportion(all_sents, "form",
                 {"PO": 50, "DO": 50},
                 note="Alternating verbs only (expected 50:50)",
                 among={"verb_class": "alternating"})

print("\n  ── Subject number ──")
check_proportion(all_sents, "subject_number", {"singular": 50, "plural": 50})

print("\n  ── Verb class ──")
check_proportion(all_sents, "verb_class",
                 {"alternating": 90, "non_alternating": 10})

print("\n  ── Recipient type ──")
check_proportion(all_sents, "recipient_type",
                 {"animate": 45, "inanimate": 45, "pronoun": 10})

print("\n  ── Theme length ──")
check_proportion(all_sents, "theme_length", {"short": 50, "long": 50})

# ── 8. CROSS-PROPORTIONS (form × subject_number etc.) ────────────────────────

section("8. CROSS-PROPORTIONS  (form × subject_number, among alternating verbs)")

print()
alt = [r for r in all_sents if r["verb_class"] == "alternating"]
n   = len(alt)
cross = Counter((r["form"], r["subject_number"]) for r in alt)
print(f"  Alternating verbs  (n={n:,})")
for key in [("PO","singular"),("PO","plural"),("DO","singular"),("DO","plural")]:
    cnt  = cross[key]
    ok   = abs(cnt/n*100 - 25) <= TOLERANCE
    mark = PASS if ok else FAIL
    print(f"    {mark}  {key[0]} × {key[1]:<10}  {cnt:>6,}  ({cnt/n*100:.1f}%  target 25%)")

# ── 9. VERB MORPHOLOGY CONSISTENCY ───────────────────────────────────────────

section("9. VERB MORPHOLOGY CONSISTENCY")

errors = [r["sentence_id"] for r in all_sents
          if r["verb_surface"] not in r["sentence"]]
check("verb_surface appears in sentence string for all records",
      len(errors) == 0,
      f"{len(errors)} records where verb_surface not found in sentence" if errors else "")

sg_no_s = [r["sentence_id"] for r in all_sents
           if r["subject_number"] == "singular"
           and not r["verb_surface"].endswith("s")
           and r["verb_surface"] == r["verb"]]
if sg_no_s:
    warn(f"{len(sg_no_s)} singular records where verb_surface == verb (base) "
         f"and does not end in -s (possible missing morphology)",
         f"first few IDs: {sg_no_s[:5]}")
else:
    check("Singular subjects have inflected verb forms", True)

# ── 10. SURFACE STRING RECONSTRUCTION ────────────────────────────────────────

section("10. SURFACE STRING RECONSTRUCTION")

recon_errors = []
for r in all_sents:
    if r["form"] == "PO":
        expected = f"{r['subject']} {r['verb_surface']} {r['theme']} to {r['recipient']}."
    else:
        expected = f"{r['subject']} {r['verb_surface']} {r['recipient']} {r['theme']}."
    if r["sentence"] != expected:
        recon_errors.append((r["sentence_id"], r["sentence"], expected))

check("All sentences reconstructable from their fields",
      len(recon_errors) == 0,
      f"{len(recon_errors)} mismatches" if recon_errors else "")
if recon_errors:
    print("    First mismatch:")
    sid, actual, exp = recon_errors[0]
    print(f"      ID:       {sid}")
    print(f"      Actual:   {actual}")
    print(f"      Expected: {exp}")

# ── 11. VOCABULARY COVERAGE ───────────────────────────────────────────────────

section("11. VOCABULARY COVERAGE  (every lexicon item appears at least once)")

meta = data["metadata"]["lexicon"]

coverage_checks = [
    ("alternating_verbs",     "verb",      lambda r: r["verb_class"] == "alternating"),
    ("non_alternating_verbs", "verb",      lambda r: r["verb_class"] == "non_alternating"),
    ("subjects_singular",     "subject",   lambda r: r["subject_number"] == "singular"),
    ("subjects_plural",       "subject",   lambda r: r["subject_number"] == "plural"),
    ("animate_recipients",    "recipient", lambda r: r["recipient_type"] == "animate"),
    ("inanimate_recipients",  "recipient", lambda r: r["recipient_type"] == "inanimate"),
    ("themes_short",          "theme",     lambda r: r["theme_length"] == "short"),
    ("themes_long",           "theme",     lambda r: r["theme_length"] == "long"),
]

for lex_key, field, filt in coverage_checks:
    pool    = set(meta.get(lex_key, []))
    seen    = set(r[field] for r in all_sents if filt(r))
    missing = pool - seen
    check(f"All {lex_key} appear at least once",
          len(missing) == 0,
          f"missing: {sorted(missing)}" if missing else f"all {len(pool)} items seen")

pron_pool    = set(meta.get("pronoun_recipients", []))
pron_seen    = set(r["recipient"] for r in all_sents if r["recipient_type"] == "pronoun")
pron_missing = pron_pool - pron_seen
check("All pronoun_recipients appear at least once",
      len(pron_missing) == 0,
      f"missing: {sorted(pron_missing)}" if pron_missing else f"all {len(pron_pool)} seen")

# ── 12. FULL DISTRIBUTION TABLE ───────────────────────────────────────────────

section("12. FULL DISTRIBUTION TABLE  (counts and percentages)")

FIELDS = [
    ("form",           "Form"),
    ("subject_number", "Subject number"),
    ("verb_class",     "Verb class"),
    ("recipient_type", "Recipient type"),
    ("theme_length",   "Theme length"),
]

for field, label in FIELDS:
    print(f"\n  {label}:")
    header = f"    {'Value':<22}  {'Count':>10}  {'Pct':>7}"
    print(header)
    print("    " + "-" * (len(header) - 4))
    for val in sorted(set(r[field] for r in all_sents)):
        cnt = sum(1 for r in all_sents if r[field] == val)
        print(f"    {val:<22}  {cnt:>10,}  {cnt/n_total*100:>6.1f}%")

# ── 13. UNIQUE VOCAB ITEMS ACTUALLY USED ─────────────────────────────────────

section("13. UNIQUE VOCABULARY ITEMS USED")

print(f"\n  Unique sentence strings:  {len(set(r['sentence'] for r in all_sents)):,}")
print(f"  Unique verbs (base):      {len(set(r['verb']         for r in all_sents)):,}")
print(f"  Unique verb surfaces:     {len(set(r['verb_surface'] for r in all_sents)):,}")
print(f"  Unique subjects:          {len(set(r['subject']      for r in all_sents)):,}")
print(f"  Unique recipients:        {len(set(r['recipient']    for r in all_sents)):,}")
print(f"  Unique themes:            {len(set(r['theme']        for r in all_sents)):,}")

verb_counts = Counter(r["verb"] for r in all_sents)
print(f"\n  Top 10 most frequent verbs:")
for verb, cnt in verb_counts.most_common(10):
    print(f"    {verb:<20}  {cnt:,}")
print(f"\n  10 least frequent verbs:")
for verb, cnt in verb_counts.most_common()[:-11:-1]:
    print(f"    {verb:<20}  {cnt:,}")

# ── SUMMARY ───────────────────────────────────────────────────────────────────

section("14. LEXICON CONTAINMENT  (every word token in every sentence comes from the lexicon)")

# Build the full set of allowed word tokens from the lexicon
meta = data["metadata"]["lexicon"]

allowed_tokens = set()

# Add every word from every lexicon phrase
for lex_key in ["alternating_verbs", "non_alternating_verbs",
                 "subjects_singular", "subjects_plural",
                 "animate_recipients", "inanimate_recipients",
                 "pronoun_recipients", "themes_short", "themes_long"]:
    for phrase in meta.get(lex_key, []):
        for word in phrase.split():
            allowed_tokens.add(word.lower())

# Add structural words that appear in sentences but not in noun phrases
allowed_tokens.update(["to", "the"])   # "to" in PO form; "the" is in all NPs already

# Add inflected verb surfaces (they may not be in the base-form lexicon list)
# by collecting all verb_surface values from the metadata-declared alternating verbs
# We check these dynamically from the records themselves
verb_surfaces_in_records = set(r["verb_surface"] for r in all_sents)
allowed_tokens.update(v.lower() for v in verb_surfaces_in_records)

# Also add any multi-word tokens (underscore-joined e.g. pay_back, hand_over)
for lex_key in ["alternating_verbs", "non_alternating_verbs"]:
    for phrase in meta.get(lex_key, []):
        allowed_tokens.add(phrase.lower())

print(f"\n  Allowed token vocabulary size: {len(allowed_tokens):,} tokens")

containment_errors = []
for r in all_sents:
    # Tokenise: split on spaces, strip trailing period
    raw_tokens = r["sentence"].rstrip(".").split()
    for tok in raw_tokens:
        t = tok.lower()
        if t not in allowed_tokens:
            containment_errors.append((r["sentence_id"], tok, r["sentence"]))

check("All word tokens in every sentence are from the declared lexicon",
      len(containment_errors) == 0,
      f"{len(containment_errors)} out-of-lexicon tokens found" if containment_errors else "")

if containment_errors:
    # Group by token to show the most common offenders
    tok_counts = Counter(tok for _, tok, _ in containment_errors)
    print(f"\n  Top out-of-lexicon tokens:")
    for tok, cnt in tok_counts.most_common(10):
        example_sent = next(s for sid, t, s in containment_errors if t == tok)
        print(f"    x{cnt:4d}  '{tok}'  — e.g. {example_sent[:80]}")


section("SUMMARY")

passed  = sum(1 for _, ok, _ in results if ok is True)
failed  = sum(1 for _, ok, _ in results if ok is False)
warned  = sum(1 for _, ok, _ in results if ok is None)
total   = passed + failed

print(f"\n  {passed}/{total} checks passed")
if warned:
    print(f"  {warned} warnings (review manually)")
if failed == 0:
    print(f"\n  All checks passed. Dataset looks clean.")
else:
    print(f"\n  {failed} check(s) FAILED — review output above.")
    print(f"\n  Failed checks:")
    for label, ok, detail in results:
        if ok is False:
            print(f"    {FAIL}  {label}  {detail}")
