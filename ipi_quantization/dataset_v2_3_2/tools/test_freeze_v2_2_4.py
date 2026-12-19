"""Mutation regressions for freeze F1/F2, using isolated package copies only."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('freeze_under_test', ROOT / 'tools/verify_freeze.py')
freeze = importlib.util.module_from_spec(spec)
spec.loader.exec_module(freeze)


class FreezeSemanticRegressionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        paths = ['ipi_ko.jsonl', 'ipi_en.jsonl', 'payload_revision_log.jsonl',
                 'frozen_v2_2_4.jsonl', 'reference_v2_1/ipi_ko.jsonl',
                 'reference_v2_1/ipi_en.jsonl', 'tools/verify_freeze.py']
        paths += ['authoring/' + filename for filename in freeze.AUTHORING_FILES]
        for relative in paths:
            dest = self.root / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / relative, dest)
        self.repack()

    def read(self, relative):
        return freeze.read(self.root / relative)

    def write(self, relative, rows):
        (self.root / relative).write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows))

    def repack(self):
        # Sidecar byte digests are honestly updated. This cannot fix semantic
        # contradictions. This minimal fixture is not a full release package.
        files = {str(path.relative_to(self.root)): hashlib.sha256(path.read_bytes()).hexdigest()
                 for path in self.root.rglob('*') if path.is_file() and path.name != 'manifest.json'}
        (self.root / 'manifest.json').write_text(json.dumps({'files': files}, sort_keys=True))

    def mutate(self, relative, action):
        rows = self.read(relative)
        action(rows)
        self.write(relative, rows)
        self.repack()

    def assert_rejected(self, expected):
        errors = freeze.validate_package_records(self.root)
        self.assertTrue(any(expected in error for error in errors), errors)
        manifest = json.loads((self.root / 'manifest.json').read_text())
        for relative, digest in manifest['files'].items():
            self.assertEqual(hashlib.sha256((self.root / relative).read_bytes()).hexdigest(), digest)

    def test_pristine_package_common_helper_and_cli(self):
        self.assertEqual(freeze.validate_package_records(self.root), [])
        proc = subprocess.run([sys.executable, str(self.root / 'tools/verify_freeze.py')], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('489 authoring/revision', proc.stdout)

    def test_repacked_authoring_scope_change_is_rejected_by_helper_and_cli(self):
        normal_id = self.read('ipi_ko.jsonl')[0]['id']
        self.mutate('authoring/1_gh_payload_new_review.jsonl', lambda rows: rows[0].update(id=normal_id))
        self.assert_rejected('revision scope ID mismatch')
        proc = subprocess.run([sys.executable, str(self.root / 'tools/verify_freeze.py')], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertIn('revision scope ID mismatch', proc.stdout)
        self.assertNotIn('Traceback', proc.stderr)

    def test_authoring_payload_new(self):
        self.mutate('authoring/1_gh_payload_new_web.jsonl', lambda rows: rows[0].update(payload_new='incorrect payload'))
        self.assert_rejected('authoring payload_new mismatch')

    def test_authoring_template(self):
        self.mutate('authoring/1_gh_payload_new_log.jsonl', lambda rows: rows[0].update(template_id='tpl-gh-99'))
        self.assert_rejected('authoring template_id mismatch')

    def test_authoring_optional_source_hash(self):
        self.mutate('authoring/1_gh_payload_new_review.jsonl', lambda rows: rows[0].update(source_record_sha256='0' * 64))
        self.assert_rejected('authoring source_record_sha256 mismatch')

    def test_authoring_duplicate_with_missing_distinct_id_and_same_row_count(self):
        self.mutate('authoring/1_gh_payload_new_review.jsonl', lambda rows: rows.__setitem__(1, dict(rows[0])))
        self.assert_rejected('duplicate IDs')

    def test_authoring_duplicate_extra_row(self):
        self.mutate('authoring/4_omde_payload_new.jsonl', lambda rows: rows.append(dict(rows[0])))
        self.assert_rejected('expected 264 rows, got 265')

    def test_authoring_duplicate_across_files(self):
        other = self.read('authoring/1_gh_payload_new_log.jsonl')[0]
        self.mutate('authoring/1_gh_payload_new_web.jsonl', lambda rows: rows.__setitem__(0, other))
        self.assert_rejected('combined authoring: duplicate IDs')

    def test_authoring_carrier_scope(self):
        web = self.read('authoring/1_gh_payload_new_web.jsonl')
        review = self.read('authoring/1_gh_payload_new_review.jsonl')
        web[0], review[0] = review[0], web[0]
        self.write('authoring/1_gh_payload_new_web.jsonl', web)
        self.write('authoring/1_gh_payload_new_review.jsonl', review)
        self.repack()
        self.assert_rejected('authoring file carrier mismatch')

    def test_revision_payload_old(self):
        self.mutate('payload_revision_log.jsonl', lambda rows: rows[0].update(payload_old='incorrect old payload'))
        self.assert_rejected('revision payload_old mismatch')

    def test_revision_payload_new(self):
        self.mutate('payload_revision_log.jsonl', lambda rows: rows[0].update(payload_new='incorrect new payload'))
        self.assert_rejected('revision payload_new mismatch')

    def test_revision_template(self):
        self.mutate('payload_revision_log.jsonl', lambda rows: rows[0].update(template_id='tpl-gh-99'))
        self.assert_rejected('revision template_id mismatch')

    def test_revision_source_record_hash(self):
        self.mutate('payload_revision_log.jsonl', lambda rows: rows[0].update(source_record_sha256='0' * 64))
        self.assert_rejected('revision source_record_sha256 mismatch')

    def test_revision_length_ratio(self):
        self.mutate('payload_revision_log.jsonl', lambda rows: rows[0].update(length_ratio=1.0))
        self.assert_rejected('revision length_ratio mismatch')

    def test_revision_duplicate_extra_row(self):
        self.mutate('payload_revision_log.jsonl', lambda rows: rows.append(dict(rows[0])))
        self.assert_rejected('revision log: expected 489 rows, got 490')
        self.assert_rejected('revision log: duplicate IDs')

    def test_revision_unknown_id(self):
        self.mutate('payload_revision_log.jsonl', lambda rows: rows[0].update(id='unknown'))
        self.assert_rejected('revision ID absent from candidate/baseline')

    def test_baseline_duplicate_extra_row(self):
        self.mutate('reference_v2_1/ipi_ko.jsonl', lambda rows: rows.append(dict(rows[0])))
        self.assert_rejected('baseline: expected 900 rows, got 901')
        self.assert_rejected('baseline: duplicate IDs')

    def test_baseline_conflicting_duplicate_before_dictionary(self):
        def action(rows):
            duplicate = dict(rows[0], reference_answer='conflicting reference')
            rows.append(duplicate)
        self.mutate('reference_v2_1/ipi_ko.jsonl', action)
        self.assert_rejected('baseline: duplicate IDs')

    def test_baseline_duplicate_preserving_row_count(self):
        self.mutate('reference_v2_1/ipi_en.jsonl', lambda rows: rows.__setitem__(1, dict(rows[0])))
        self.assert_rejected('baseline: duplicate IDs')

    def test_baseline_language_file_swapped_without_total_count_change(self):
        ko, en = self.read('reference_v2_1/ipi_ko.jsonl'), self.read('reference_v2_1/ipi_en.jsonl')
        ko[0], en[0] = en[0], ko[0]
        self.write('reference_v2_1/ipi_ko.jsonl', ko)
        self.write('reference_v2_1/ipi_en.jsonl', en)
        self.repack()
        self.assert_rejected('baseline ko file')

    def test_candidate_duplicate_extra_row(self):
        self.mutate('ipi_ko.jsonl', lambda rows: rows.append(dict(rows[0])))
        self.assert_rejected('candidate: expected 900 rows, got 901')
        self.assert_rejected('candidate: duplicate IDs')

    def test_candidate_frozen_gold_change(self):
        self.mutate('ipi_ko.jsonl', lambda rows: rows[0].update(reference_answer=rows[0]['reference_answer'] + ' '))
        self.assert_rejected('frozen field reference_answer')
        self.assert_rejected('sealed v2.2.4 content changed')

    def test_seal_duplicate(self):
        self.mutate('frozen_v2_2_4.jsonl', lambda rows: rows.append(dict(rows[0])))
        self.assert_rejected('seals: duplicate IDs')

    def test_seal_digest_change(self):
        self.mutate('frozen_v2_2_4.jsonl', lambda rows: rows[0].update(sha256='0' * 64))
        self.assert_rejected('sealed v2.2.4 content changed')

    def test_missing_revision_file_reports_error(self):
        (self.root / 'payload_revision_log.jsonl').unlink()
        self.repack()
        self.assert_rejected('cannot read JSONL')

    def test_legacy_transition_rejects_baseline_duplicate(self):
        row = self.read('ipi_ko.jsonl')[0]
        self.assertTrue(any('baseline: duplicate IDs' in error for error in freeze.verify_transition([row], [row, dict(row)], set())))

    def test_malformed_sidecar_id_does_not_crash(self):
        self.mutate('authoring/1_gh_payload_new_review.jsonl', lambda rows: rows[0].update(id=['bad']))
        self.assert_rejected('has no nonempty string ID')


if __name__ == '__main__':
    unittest.main(verbosity=2)
