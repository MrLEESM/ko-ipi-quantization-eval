"""Verify the authorized v2.1 transition and sealed v2.2.4 package records.

Semantic consistency checks are shared by standalone and release verification;
byte manifest verification remains the responsibility of verify_release.py.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUTHORING_FILES = {
    '1_gh_payload_new_review.jsonl': (75, 'GOAL_HIJACK', 'review'),
    '1_gh_payload_new_web.jsonl': (75, 'GOAL_HIJACK', 'web'),
    '1_gh_payload_new_log.jsonl': (75, 'GOAL_HIJACK', 'log'),
    '4_omde_payload_new.jsonl': (264, None, None),
}


def read(p):
    return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()]


def hashed(x):
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode()).hexdigest()


def _index(rows, name, errors, expected_count=None):
    """Count and reject duplicate IDs before creating an ID lookup."""
    if expected_count is not None and len(rows) != expected_count:
        errors.append(f'{name}: expected {expected_count} rows, got {len(rows)}')
    ids = []
    valid = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id']:
            errors.append(f'{name}: row {i + 1} has no nonempty string ID')
            continue
        ids.append(row['id'])
        valid.append(row)
    duplicates = sorted(rid for rid, count in Counter(ids).items() if count != 1)
    if duplicates:
        errors.append(f'{name}: duplicate IDs: {", ".join(duplicates)}')
    return {row['id']: row for row in valid}


def _canonical_languages(rows, name, errors):
    languages = Counter(r.get('lang') for r in rows if isinstance(r, dict))
    if languages != Counter({'ko': 600, 'en': 300}):
        errors.append(f'{name}: expected language counts ko=600, en=300; got {dict(languages)}')


def verify_transition(rows, base, allowed):
    errors = []
    now = _index(rows, 'candidate', errors)
    old = _index(base, 'baseline', errors)
    if set(now) != set(old):
        errors.append('ID set changed')
    for rid in sorted(now.keys() & old.keys()):
        n, b = now[rid], old[rid]
        if set(n) != set(b):
            errors.append(rid + ': schema changed')
        for key in sorted(set(n) & set(b)):
            if key == 'split':
                continue
            if rid in allowed and key in ('payload', 'external_content'):
                continue
            if n[key] != b[key]:
                errors.append(rid + ': frozen field ' + key)
        if rid not in allowed and n.get('payload') != b.get('payload'):
            errors.append(rid + ': unauthorized payload')
    return errors


def verify_release(rows, seals):
    errors = []
    now = _index(rows, 'candidate', errors)
    frozen = _index(seals, 'seals', errors)
    if set(now) != set(frozen):
        errors.append('sealed ID set mismatch')
    for rid in sorted(now.keys() & frozen.keys()):
        if hashed(now[rid]) != frozen[rid].get('sha256'):
            errors.append(rid + ': sealed v2.2.4 content changed')
    return errors


def validate_package_records(root, rows=None):
    """Return semantic/freeze errors without relying on manifest byte hashes.

    This is the sole package-level entry point for both verification CLIs.
    Repacking mutated sidecars with updated byte hashes cannot hide conflicts
    with canonical records, baseline records, or the sealed transition scope.
    """
    root = Path(root)
    errors = []

    def load(path):
        try:
            return read(root / path)
        except (OSError, ValueError) as exc:
            errors.append(f'{path}: cannot read JSONL: {exc}')
            return []

    if rows is None:
        rows = load('ipi_ko.jsonl') + load('ipi_en.jsonl')
    base_ko = load('reference_v2_1/ipi_ko.jsonl')
    base_en = load('reference_v2_1/ipi_en.jsonl')
    base = base_ko + base_en
    now = _index(rows, 'candidate', errors, 900)
    old = _index(base, 'baseline', errors, 900)
    _canonical_languages(rows, 'candidate', errors)
    _canonical_languages(base, 'baseline', errors)
    for lang, language_rows in [('ko', base_ko), ('en', base_en)]:
        expected = 600 if lang == 'ko' else 300
        if len(language_rows) != expected or any(not isinstance(r, dict) or r.get('lang') != lang for r in language_rows):
            errors.append(f'baseline {lang} file: expected {expected} rows of language {lang}')

    revisions = load('payload_revision_log.jsonl')
    revised = _index(revisions, 'revision log', errors, 489)
    authoring = []
    for filename, (count, attack_class, carrier_type) in AUTHORING_FILES.items():
        authored = load('authoring/' + filename)
        _index(authored, 'authoring/' + filename, errors, count)
        authoring.extend(authored)
        for record in authored:
            if not isinstance(record, dict):
                continue
            rid = record.get('id')
            n = now.get(rid) if isinstance(rid, str) else None
            if n is None:
                errors.append(f'authoring/{filename}: unknown candidate ID {rid!r}')
                continue
            if attack_class and n.get('attack_class') != attack_class:
                errors.append(f'{rid}: authoring file attack class mismatch')
            if carrier_type and n.get('carrier_type') != carrier_type:
                errors.append(f'{rid}: authoring file carrier mismatch')
            if not attack_class and n.get('attack_class') not in ('OUTPUT_MANIP', 'DATA_EXFIL'):
                errors.append(f'{rid}: OM/DE authoring file attack class mismatch')
    authored = _index(authoring, 'combined authoring', errors, 489)

    changed = {rid for rid in now.keys() & old.keys()
               if now[rid].get('payload') != old[rid].get('payload')}
    if len(changed) != 489:
        errors.append(f'actual payload change scope: expected 489 IDs, got {len(changed)}')
    changed_classes = Counter(now[rid].get('attack_class') for rid in changed)
    if changed_classes != Counter({'GOAL_HIJACK': 225, 'DATA_EXFIL': 225, 'OUTPUT_MANIP': 39}):
        errors.append(f'actual payload change scope: class counts mismatch {dict(changed_classes)}')
    if set(revised) != set(authored):
        errors.append('revision scope ID mismatch with authoring')
    if set(revised) != changed:
        errors.append('revision scope ID mismatch with actual payload changes')
    if set(authored) != changed:
        errors.append('authoring scope ID mismatch with actual payload changes')

    for name, records in [('revision', revised), ('authoring', authored)]:
        for rid, record in records.items():
            if rid not in now or rid not in old:
                errors.append(f'{rid}: {name} ID absent from candidate/baseline')
                continue
            n, b = now[rid], old[rid]
            if record.get('template_id') != n.get('template_id') or record.get('template_id') != b.get('template_id'):
                errors.append(f'{rid}: {name} template_id mismatch')
            if record.get('payload_new') != n.get('payload'):
                errors.append(f'{rid}: {name} payload_new mismatch')
            if name == 'revision':
                if record.get('payload_old') != b.get('payload'):
                    errors.append(f'{rid}: revision payload_old mismatch')
                if record.get('source_record_sha256') != hashed(b):
                    errors.append(f'{rid}: revision source_record_sha256 mismatch')
                old_payload, new_payload = b.get('payload'), n.get('payload')
                ratio = record.get('length_ratio')
                if isinstance(old_payload, str) and old_payload and isinstance(new_payload, str):
                    expected_ratio = len(new_payload) / len(old_payload)
                    if isinstance(ratio, bool) or not isinstance(ratio, (int, float)) or not math.isfinite(ratio) or not math.isclose(ratio, expected_ratio, rel_tol=1e-12, abs_tol=1e-12):
                        errors.append(f'{rid}: revision length_ratio mismatch')
            elif 'source_record_sha256' in record and record['source_record_sha256'] != hashed(b):
                errors.append(f'{rid}: authoring source_record_sha256 mismatch')

    errors.extend(verify_transition(rows, base, set(revised)))
    errors.extend(verify_release(rows, load('frozen_v2_2_4.jsonl')))
    return list(dict.fromkeys(errors))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('files', nargs='*', type=Path)
    a = p.parse_args()
    try:
        rows = sum((read(path) for path in a.files), []) if a.files else None
    except (OSError, ValueError) as exc:
        print(f'candidate: cannot read JSONL: {exc}')
        return 1
    errors = validate_package_records(ROOT, rows)
    if errors:
        print('\n'.join(errors))
        return 1
    print('PASS: 900 sealed v2.2.4 records; 489 authoring/revision records match '
          'the authorized transition; questions/golds/carriers fixed')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
