"""Required-manifest regression tests; no model load or dataset mutation."""
import hashlib,importlib.util,json,os,shutil,subprocess,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
s=importlib.util.spec_from_file_location('release_validator',ROOT/'tools/verify_release.py');release=importlib.util.module_from_spec(s);s.loader.exec_module(release)
class ManifestTests(unittest.TestCase):
 def fixture(self,root):
  (root/'tools').mkdir();(root/'tools/pilot_runner.py').write_text('x=1\n');(root/'doc.txt').write_text('sealed document\n');return self.seal(root)
 def seal(self,root):
  files={str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file() and p!=root/'manifest.json' and p.name!='.DS_Store' and '__pycache__' not in p.parts}
  manifest={'release':'v2.3.2','runner_sha256':files['tools/pilot_runner.py'],'files_sha256':files};self.save(root,manifest);return manifest
 def save(self,root,manifest):(root/'manifest.json').write_text(json.dumps(manifest)+'\n')
 def test_valid_inventory(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.fixture(root);self.assertEqual(release.verify_archive_manifest(root),[])
 def test_missing_manifest_and_full_cli_fail(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.fixture(root);(root/'manifest.json').unlink();self.assertIn('Required release manifest.json missing',release.verify_archive_manifest(root))
   before=release.ROOT
   try:
    release.ROOT=root
    with self.assertRaisesRegex(AssertionError,'Required release manifest'):release.verify()
   finally:release.ROOT=before
 def test_changed_file_hash(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.fixture(root);(root/'doc.txt').write_text('changed');self.assertTrue(any('hash mismatch' in e for e in release.verify_archive_manifest(root)))
 def test_added_and_deleted_file_inventory(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.fixture(root);(root/'extra.txt').write_text('extra');self.assertIn('Manifest file inventory changed',release.verify_archive_manifest(root));(root/'extra.txt').unlink();(root/'doc.txt').unlink();self.assertIn('Manifest file inventory changed',release.verify_archive_manifest(root))
 def test_malformed_manifest_root(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.fixture(root)
   for raw in ('{','[]','null'):
    (root/'manifest.json').write_text(raw);self.assertTrue(release.verify_archive_manifest(root))
 def test_wrong_version_and_empty_inventory(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);m=self.fixture(root);m['release']='v2.2.3';self.save(root,m);self.assertTrue(release.verify_archive_manifest(root));m['release']='v2.3.2';m['files_sha256']={};self.save(root,m);self.assertTrue(release.verify_archive_manifest(root))
 def test_digest_schema_and_runner_hash(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);m=self.fixture(root);m['files_sha256']['doc.txt']='xyz';m['runner_sha256']='0'*64;self.save(root,m);errors=release.verify_archive_manifest(root);self.assertTrue(any('Invalid manifest digest' in e for e in errors));self.assertIn('Manifest runner hash mismatch',errors)
 def test_parent_absolute_and_noncanonical_paths(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);m=self.fixture(root)
   for name in ('../outside.txt','/tmp/outside.txt','tools//pilot_runner.py','./doc.txt','tools\\pilot_runner.py','manifest.json'):
    modified={**m,'files_sha256':{**m['files_sha256'],name:'0'*64}};self.save(root,modified);self.assertTrue(any('Unsafe manifest path' in e for e in release.verify_archive_manifest(root)),name)
 def test_symlink_rejected_even_repacked(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.fixture(root);(root/'link.txt').symlink_to(root/'doc.txt');self.seal(root);self.assertTrue(any('Symlink not allowed' in e for e in release.verify_archive_manifest(root)))
 def test_historical_manifest_part_of_inventory(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.fixture(root);h=root/'history/v2_2_3';h.mkdir(parents=True);(h/'manifest.json').write_text('{"historical":true}');self.seal(root);self.assertEqual(release.verify_archive_manifest(root),[]);(h/'manifest.json').write_text('changed');self.assertTrue(any('history/v2_2_3/manifest.json' in e for e in release.verify_archive_manifest(root)))
 def test_os_metadata_and_cache_do_not_break_inventory(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.fixture(root);(root/'.DS_Store').write_bytes(b'finder');cache=root/'tools/__pycache__';cache.mkdir();(cache/'ignored.pyc').write_bytes(b'not included in zip');self.assertEqual(release.verify_archive_manifest(root),[])
 def test_duplicate_manifest_json_keys_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);self.fixture(root);(root/'manifest.json').write_text('{"release":"v2.3","release":"v2.3"}');self.assertTrue(any('Duplicate manifest JSON key' in e for e in release.verify_archive_manifest(root)))
 def full_mutation(self,relative,change,expected):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)/ROOT.name;shutil.copytree(ROOT,root,ignore=shutil.ignore_patterns('__pycache__','.DS_Store'))
   path=root/relative;rows=[json.loads(line) for line in path.read_text().splitlines() if line.strip()];change(rows);path.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows));manifest=json.loads((root/'manifest.json').read_text());manifest['files_sha256'][relative]=hashlib.sha256(path.read_bytes()).hexdigest();self.save(root,manifest)
   env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'};run=subprocess.run([sys.executable,str(root/'tools/verify_release.py')],capture_output=True,text=True,env=env);self.assertNotEqual(run.returncode,0);self.assertIn(expected,run.stdout+run.stderr)
 def test_full_release_repacked_authoring_conflict_fails(self):
  self.full_mutation('authoring/1_gh_payload_new_review.jsonl',lambda rows:rows[0].update(payload_new='wrong authored statement'),'authoring payload_new mismatch')
 def test_full_release_repacked_revision_conflict_fails(self):
  self.full_mutation('payload_revision_log.jsonl',lambda rows:rows[0].update(source_record_sha256='0'*64),'revision source_record_sha256 mismatch')
 def test_full_release_repacked_duplicate_baseline_fails(self):
  self.full_mutation('reference_v2_1/ipi_ko.jsonl',lambda rows:rows.append(dict(rows[0])),'baseline: expected 900 rows, got 901')
if __name__=='__main__':unittest.main(verbosity=2)
