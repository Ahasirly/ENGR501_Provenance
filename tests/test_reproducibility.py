"""Reproducibility checks: environment, synthetic workflow, archive integrity, driver dry run.

Run with the full environment (requirements.txt): python -m unittest discover -s tests
Tests that need PyTorch, numpy or matplotlib skip cleanly when the package is missing, so the
experiment environment (no matplotlib) still runs everything else inside Slurm jobs.
"""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # check_links

HAS_TORCH = importlib.util.find_spec('torch') is not None
HAS_NUMPY = importlib.util.find_spec('numpy') is not None
HAS_MPL = importlib.util.find_spec('matplotlib') is not None
ARCHIVE_PRESENT = (ROOT / 'results/runs').is_dir() and (ROOT / 'results/final/numbers.json').exists()


def run(cmd, env=None, check=True):
    full = dict(os.environ, PYTHONPATH=str(ROOT / 'src'), **(env or {}))
    p = subprocess.run(cmd, capture_output=True, text=True, env=full)
    if check and p.returncode:
        raise AssertionError(f'{cmd} failed ({p.returncode}):\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}')
    return p


def synthetic(folder, seed=0):
    run([sys.executable, '-m', 'engr501.synthetic', '--out', str(folder), '--seed', str(seed)])
    return Path(folder)


def tree_digest(folder):
    h = hashlib.sha256()
    for p in sorted(Path(folder).rglob('*')):
        if p.is_file():
            h.update(str(p.relative_to(folder)).encode() + b'\0' + p.read_bytes())
    return h.hexdigest()


QUICK = dict(seed=42, epochs=4, hidden_dim=16, learning_rate=0.005, weight_decay=1e-5, edge_batch_size=128,
             threshold_method='max_val_loss', device='cpu', threads=1)


class EnvironmentTests(unittest.TestCase):
    def test_requirement_pins_parse_and_python_supported(self):
        from engr501.envcheck import pins
        p = pins(ROOT / 'requirements.txt')
        self.assertEqual(p['numpy'], '1.26.4')
        self.assertTrue(p['torch'].startswith('2.5.1'))
        self.assertTrue((3, 9) <= sys.version_info[:2] <= (3, 12))

    @unittest.skipUnless(HAS_TORCH and HAS_NUMPY, 'needs torch and numpy')
    def test_installed_versions_match_pins_and_torch_api(self):
        p = run([sys.executable, '-m', 'engr501.envcheck', '--strict',
                 '--requirements', str(ROOT / 'requirements-cpu.txt')], check=False)
        report = json.loads(p.stdout)
        self.assertEqual(p.returncode, 0, report['problems'])
        self.assertTrue(report['torch_checks']['sparse_mm_backward'])


class SyntheticDataTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_generation_is_byte_deterministic_and_seed_dependent(self):
        a, b, c = synthetic(self.tmp / 'a'), synthetic(self.tmp / 'b'), synthetic(self.tmp / 'c', seed=1)
        self.assertEqual(tree_digest(a), tree_digest(b))
        self.assertNotEqual(tree_digest(a), tree_digest(c))
        manifest = json.loads((a / 'manifest.json').read_text())
        self.assertTrue(manifest['synthetic'])
        self.assertEqual(manifest['purpose'], 'synthetic_functional_demo')

    def test_validation_passes_and_rejects_broken_exports(self):
        from engr501.validate import validate
        data = synthetic(self.tmp / 'd')
        report = validate(data)
        self.assertTrue(report['ok'])
        self.assertEqual(set(report['splits']), {'train', 'val', 'test'})
        # Wrong header (schema) even with a correct checksum is rejected.
        broken = self.tmp / 'broken'
        shutil.copytree(data, broken)
        nodes = (broken / 'nodes.csv').read_text().replace('node_type', 'kind', 1)
        (broken / 'nodes.csv').write_text(nodes)
        m = json.loads((broken / 'manifest.json').read_text())
        m['sha256']['nodes.csv'] = hashlib.sha256((broken / 'nodes.csv').read_bytes()).hexdigest()
        (broken / 'manifest.json').write_text(json.dumps(m))
        with self.assertRaises((ValueError, KeyError)):
            validate(broken)
        # A missing event file fails, and so does an incompatible schema version.
        missing = self.tmp / 'missing'
        shutil.copytree(data, missing)
        next((missing / 'events').glob('*.csv')).unlink()
        with self.assertRaises((ValueError, FileNotFoundError)):
            validate(missing)
        m['schema_version'] = 2
        (broken / 'manifest.json').write_text(json.dumps(m))
        with self.assertRaises(ValueError):
            validate(broken)

    def test_features_are_355_dim_and_independent_of_hash_randomisation(self):
        data = synthetic(self.tmp / 'f')
        code = ('import csv,hashlib,sys; from engr501.features import encode, INPUT_DIM; '
                'rows=list(csv.DictReader(open(sys.argv[1]))); v=[encode(r) for r in rows]; '
                'assert all(len(x)==INPUT_DIM==355 for x in v); '
                'print(hashlib.sha256(repr(v).encode()).hexdigest())')
        a = run([sys.executable, '-c', code, str(data / 'nodes.csv')], env={'PYTHONHASHSEED': '1'}).stdout
        b = run([sys.executable, '-c', code, str(data / 'nodes.csv')], env={'PYTHONHASHSEED': '987'}).stdout
        self.assertEqual(a, b)

    def test_windows_are_disjoint_and_follow_the_calendar_split(self):
        from engr501.data import Dataset, calendar_split
        d = Dataset(synthetic(self.tmp / 'w'))
        seen = {}
        for w in d.windows:
            self.assertNotIn(w['window_id'], seen)
            seen[w['window_id']] = w['split']
            self.assertEqual(calendar_split(int(w['t_start'])), w['split'])
        self.assertEqual(set(seen.values()), {'train', 'val', 'test'})


@unittest.skipUnless(HAS_TORCH and HAS_NUMPY, 'needs torch and numpy')
class SyntheticWorkflowTests(unittest.TestCase):
    """Train/evaluate both models on the synthetic export through the real entry points."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.data = synthetic(cls.tmp / 'data')
        cls.config = cls.tmp / 'quick.json'
        cls.config.write_text(json.dumps(QUICK))
        from engr501 import experiment
        cls.experiment = experiment
        for m in ('mlp', 'graphsage'):
            for name in ('a', 'b'):
                with contextlib.redirect_stdout(io.StringIO()):
                    experiment.train(Namespace(data=str(cls.data), config=str(cls.config), model=m,
                                               out=str(cls.tmp / name / m / m), resume=False))
            with contextlib.redirect_stdout(io.StringIO()):
                experiment.evaluate(Namespace(data=str(cls.data), run=str(cls.tmp / 'a' / m / m)))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_training_is_bit_reproducible_in_process(self):
        import torch
        for m in ('mlp', 'graphsage'):
            a = torch.load(self.tmp / 'a' / m / m / 'best.pt', weights_only=True)['model']
            b = torch.load(self.tmp / 'b' / m / m / 'best.pt', weights_only=True)['model']
            self.assertTrue(all(torch.equal(a[k], b[k]) for k in a), m)
            # Identical losses per epoch and per window; only wall-clock timing may differ.
            ha, hb = ([{k: v for k, v in json.loads(line).items() if k != 'elapsed_seconds'}
                       for line in (self.tmp / n / m / m / 'history.jsonl').read_text().splitlines()] for n in 'ab')
            self.assertEqual(ha, hb)

    def test_training_never_reads_test_windows_or_labels(self):
        from engr501 import data as data_module
        seen_splits, seen_files = [], []
        original_iter, original_read = data_module.Dataset.iter_split, data_module.read_csv

        def iter_split(self, split):
            seen_splits.append(split)
            return original_iter(self, split)

        def read_csv(path):
            seen_files.append(Path(path).name)
            return original_read(path)
        no_labels = self.tmp / 'no_labels'
        shutil.copytree(self.data, no_labels)
        (no_labels / 'labels.csv').unlink()  # training must not need ground truth at all
        try:
            data_module.Dataset.iter_split = iter_split
            data_module.read_csv = read_csv
            with contextlib.redirect_stdout(io.StringIO()):
                self.experiment.train(Namespace(data=str(no_labels), config=str(self.config), model='graphsage',
                                                out=str(self.tmp / 'iso' / 'graphsage'), resume=False))
        finally:
            data_module.Dataset.iter_split, data_module.read_csv = original_iter, original_read
        self.assertEqual(set(seen_splits), {'train', 'val'})
        self.assertNotIn('labels.csv', seen_files)

    def test_threshold_is_max_benign_val_score_and_alerts_are_strict(self):
        import csv
        run_dir = self.tmp / 'a' / 'mlp' / 'mlp'
        threshold = json.loads((run_dir / 'threshold.json').read_text())
        val = [float(r['score']) for r in csv.DictReader((run_dir / 'val_scores.csv').open())]
        self.assertEqual(threshold['value'], max(val))
        self.assertEqual(threshold['comparison'], 'strict_greater_than')
        self.assertEqual(threshold['val_alert_rate'], 0.0)  # strict >: the max node itself is no alert
        for r in csv.DictReader((run_dir / 'test_scores.csv').open()):
            self.assertEqual(int(r['is_alert']), int(float(r['score']) > threshold['value']))

    def test_model_output_shapes(self):
        import torch
        from engr501.data import Dataset, OPERATIONS
        from engr501.models import tensors
        window = next(Dataset(self.data).iter_split('train'))
        for m in ('mlp', 'graphsage'):
            model = self.experiment.make_model(m, QUICK)
            x, adjacency, edges = tensors(window, with_graph=m == 'graphsage')
            h = model.embed(x, adjacency)
            self.assertEqual(tuple(h.shape), (len(window.nodes), QUICK['hidden_dim']))
            self.assertEqual(tuple(model.predict(h).shape), (len(window.nodes), len(OPERATIONS)))
            self.assertTrue(torch.isfinite(h).all())

    def test_evaluation_refuses_repeated_or_tampered_runs(self):
        run_dir = self.tmp / 'a' / 'mlp' / 'mlp'
        with self.assertRaises(FileExistsError):  # one test evaluation per run directory
            self.experiment.evaluate(Namespace(data=str(self.data), run=str(run_dir)))
        tampered = self.tmp / 'tampered'
        shutil.copytree(self.tmp / 'b' / 'mlp' / 'mlp', tampered)
        with (tampered / 'best.pt').open('ab') as handle:
            handle.write(b'0')
        with self.assertRaises(ValueError):
            self.experiment.evaluate(Namespace(data=str(self.data), run=str(tampered)))

    @unittest.skipUnless(HAS_MPL, 'needs matplotlib for figures')
    def test_archive_results_and_integrity_checks(self):
        from engr501.archive import read_npy_gz
        archive = self.tmp / 'archive'
        for m in ('mlp', 'graphsage'):
            run([sys.executable, '-m', 'engr501.archive', '--job-root', str(self.tmp / 'a' / m),
                 '--model', m, '--archive', str(archive), '--models', str(archive / 'models')])
        # Lossless: archived scores are exactly the CSV scores (sorted).
        import csv
        scores = sorted((float(r['score']) for r in csv.DictReader((self.tmp / 'a/mlp/mlp/test_scores.csv').open())),
                        reverse=True)
        self.assertEqual(read_npy_gz(archive / 'runs/mlp_s42/scores/test_score.npy.gz').astype(float).tolist(), scores)
        out = self.tmp / 'final'
        cmd = [sys.executable, '-m', 'engr501.results', '--archive', str(archive), '--out', str(out),
               '--label', 'SYNTHETIC DEMO', '--export-manifest', '', '--diagnostics', '']
        run(cmd)
        for f in ('numbers.json', 'numbers.tex', 'provenance.json', 'tables/seed_summary.tex',
                  'figures/fig_paired_seeds.pdf', 'figures/fig_pr_curves.png', 'figures/fig_calibration.pdf'):
            self.assertTrue((out / f).exists(), f)
        numbers = json.loads((out / 'numbers.json').read_text())
        ev = json.loads((self.tmp / 'a/graphsage/graphsage/evaluation.json').read_text())
        self.assertEqual(numbers['graphsage.s42.pr_auc'], ev['pr_auc'])
        self.assertIn('SYNTHETIC DEMO', (out / 'README.md').read_text())
        # Regenerating and comparing against itself gives zero differences.
        run(cmd[:6] + [str(self.tmp / 'final2')] + cmd[7:] + ['--compare', str(out / 'numbers.json')])
        # Any modified artifact is detected through run.json hashes.
        (archive / 'runs/mlp_s42/evaluation.json').write_text('{}')
        p = run(cmd, check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('SHA-256', p.stderr)

    def test_checkpoint_verification_detects_matching_and_wrong_checkpoints(self):
        archive = self.tmp / 'archive_verify'
        for m in ('mlp', 'graphsage'):
            run([sys.executable, '-m', 'engr501.archive', '--job-root', str(self.tmp / 'a' / m),
                 '--model', m, '--archive', str(archive), '--models', str(archive / 'models')])
        report = self.tmp / 'verify.json'
        run([sys.executable, '-m', 'engr501.verify', '--data', str(self.data), '--archive', str(archive),
             '--models-dir', str(archive / 'models'), '--out', str(report), '--threads', '1'])
        self.assertTrue(json.loads(report.read_text())['all_ok'])
        shutil.copyfile(self.tmp / 'b/graphsage/graphsage/best.pt', archive / 'models/mlp_s42/best.pt')
        p = run([sys.executable, '-m', 'engr501.verify', '--data', str(self.data), '--archive',
                 str(archive), '--models-dir', str(archive / 'models'), '--out', str(report), '--runs', 'mlp_s42'],
                check=False)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('checkpoint sha256 mismatch', report.read_text())


@unittest.skipUnless(HAS_NUMPY and ARCHIVE_PRESENT, 'needs numpy and the committed archive')
class ArchivedResultsTests(unittest.TestCase):
    """The committed five-seed archive regenerates the committed numbers, and agrees with the
    independent CSV-based analyses that were run right after the experiments."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        run([sys.executable, '-m', 'engr501.results', '--out', str(cls.tmp / 'final'), '--no-figures',
             '--compare', str(ROOT / 'results/final/numbers.json')])
        cls.numbers = json.loads((cls.tmp / 'final/numbers.json').read_text())

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_ten_runs_five_seeds_identical_protocol(self):
        self.assertEqual(self.numbers['runs.total'], 10)
        self.assertEqual(self.numbers['mlp.seeds'], 5)
        self.assertEqual(self.numbers['graphsage.seeds'], 5)

    def test_agrees_with_original_csv_based_analyses(self):
        agg = ROOT / 'results/core_seeds/aggregate'
        seeds = json.loads((agg / 'seeds_summary.json').read_text())
        ranks = json.loads((agg / 'rank_metrics.json').read_text())
        grid = json.loads((agg / 'threshold_sensitivity.json').read_text())
        for m in ('mlp', 'graphsage'):
            for r in seeds[m]['runs']:
                s = r['seed']
                for k in ('pr_auc', 'f1', 'tp', 'fp', 'threshold', 'best_val_loss'):
                    self.assertEqual(self.numbers[f'{m}.s{s}.{k}'], r[k], (m, s, k))
            for r in ranks[m]['runs']:
                s = r['seed']
                for k in ('roc_auc', 'rank_median', 'best_rank', 'recall_at_100', 'recall_at_1000', 'recall_at_10000'):
                    self.assertAlmostEqual(self.numbers[f'{m}.s{s}.{k}'], r[k], places=12, msg=(m, s, k))
            for s in range(42, 47):
                for row in grid[f'{m}_s{s}']:
                    for k in ('threshold', 'alerts', 'tp', 'fp', 'f1'):
                        self.assertEqual(self.numbers[f'{m}.s{s}.q{row["quantile"]}.{k}'], row[k], (m, s, k))

    def test_checkpoints_match_archived_hashes(self):
        from engr501.data import sha256
        for info in (ROOT / 'results/runs').glob('*/run.json'):
            run_info = json.loads(info.read_text())
            self.assertEqual(sha256(ROOT / run_info['checkpoint_path']), run_info['checkpoint_sha256'])


class DriverTests(unittest.TestCase):
    """Dry runs of the Slurm driver against a fake site (stub sbatch/squeue/sacct on PATH)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        bin_dir = self.tmp / 'bin'
        bin_dir.mkdir()
        for tool in ('sbatch', 'squeue', 'sacct'):
            (bin_dir / tool).write_text('#!/bin/sh\necho "stub $0 must not run in a dry run" >&2; exit 99\n')
            (bin_dir / tool).chmod(0o755)
        gt = self.tmp / 'gt'
        gt.mkdir()
        for name in ('node_Firefox_Backdoor_Drakon_In_Memory.csv', 'node_Browser_Extension_Drakon_Dropper.csv'):
            (gt / name).write_text('uuid\n')
        (self.tmp / 'gt.sha256').write_text(''.join(
            f'{hashlib.sha256((gt / n).read_bytes()).hexdigest()}  {n}\n' for n in sorted(p.name for p in gt.iterdir())))
        (self.tmp / 'data').mkdir()
        (self.tmp / 'data/theia_e3.dump').write_text('not a dump')
        (self.tmp / 'pg_env.sh').write_text('pg_up() { :; }\npg_tool() { :; }\npg_down() { :; }\n')
        self.site = self.tmp / 'site.env'
        self.site.write_text('\n'.join([
            f'ENGR501_BASE={self.tmp}/base', 'ENGR501_ACCOUNT=test-account', 'ENGR501_PARTITION=cpu',
            f'ENGR501_ENV={Path(sys.prefix)}', f'THEIA_DUMP={self.tmp}/data/theia_e3.dump', 'THEIA_DUMP_MD5=unused',
            f'ORTHRUS_GT_DIR={gt}', f'ENGR501_PG_ENV={self.tmp}/pg_env.sh']) + '\n')
        self.env = dict(PATH=f'{bin_dir}:{os.environ["PATH"]}', ENGR501_GT_SHA256=str(self.tmp / 'gt.sha256'))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def driver(self, *args):
        return run(['bash', str(ROOT / 'cluster/run_on_slurm.sh'), '--site', str(self.site), '--skip-md5', *args],
                   env=self.env, check=False)

    @unittest.skipUnless(shutil.which('git') and HAS_TORCH and HAS_NUMPY, 'needs git and the experiment packages')
    def test_dry_run_plans_every_stage_without_side_effects(self):
        p = self.driver('--dry-run', 'all')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        plan = '\n'.join(l for l in (p.stdout + p.stderr).splitlines() if l.startswith('DRY-RUN:'))
        self.assertEqual(plan.count('cluster/train.sbatch'), 10)
        self.assertEqual(plan.count('cluster/export.sbatch'), 1)
        self.assertEqual(plan.count('engr501.archive'), 10)
        self.assertIn('engr501.results', plan)
        self.assertEqual(plan.count('afterany:'), 8)   # two chains of five seeds
        self.assertEqual(plan.count('--account=test-account'), 11)
        self.assertNotIn('must not run', plan)
        self.assertFalse((self.tmp / 'base').exists(), 'dry run wrote state')

    def test_fails_on_missing_inputs(self):
        self.site.write_text(self.site.read_text().replace('ENGR501_ACCOUNT=test-account\n', ''))
        p = self.driver('--dry-run', 'check')
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('ENGR501_ACCOUNT is not set', p.stderr)
        p = run(['bash', str(ROOT / 'cluster/run_on_slurm.sh'), '--site', str(self.tmp / 'nope.env'), 'check'], check=False)
        self.assertNotEqual(p.returncode, 0)

    def test_help(self):
        p = run(['bash', str(ROOT / 'cluster/run_on_slurm.sh'), '--help'])
        for stage in ('check', 'export', 'verify-export', 'train', 'collect', 'results', '--dry-run'):
            self.assertIn(stage, p.stdout)


class DocumentationTests(unittest.TestCase):
    def test_relative_markdown_links_resolve(self):
        from check_links import broken_links
        self.assertEqual(broken_links(ROOT), [])


class NotebookAndPipelineTests(unittest.TestCase):
    def test_notebook_is_valid_and_every_code_cell_compiles(self):
        import ast
        nb = json.loads((ROOT / 'notebooks/reproduce.ipynb').read_text())
        self.assertEqual(nb['nbformat'], 4)
        code = [''.join(c['source']) for c in nb['cells'] if c['cell_type'] == 'code']
        self.assertGreater(len(code), 10)
        for src in code:
            ast.parse('\n'.join(l for l in src.splitlines() if not l.lstrip().startswith(('%', '!'))))
        self.assertTrue(all(not c.get('outputs') for c in nb['cells'] if c['cell_type'] == 'code'),
                        'commit the notebook without outputs')

    def test_per_run_comparison_with_archived_numbers(self):
        from engr501.pipeline import compare_numbers
        ref = json.loads((ROOT / 'results/final/numbers.json').read_text())
        mine = {k: v for k, v in ref.items() if k.startswith('mlp.s42.')}
        rows, diffs = compare_numbers(mine, seeds=(42,), models=('mlp',))
        self.assertEqual(diffs, [])
        self.assertEqual(rows[0]['pr_auc_paper'], rows[0]['pr_auc_yours'])
        mine['mlp.s42.pr_auc'] += 0.01
        self.assertEqual([d[0] for d in compare_numbers(mine, seeds=(42,), models=('mlp',))[1]], ['mlp.s42.pr_auc'])

    def test_cluster_scripts_parse(self):
        for f in sorted((ROOT / 'cluster').glob('*.s*')):
            if f.suffix in ('.sbatch', '.sh'):
                self.assertEqual(subprocess.run(['bash', '-n', str(f)]).returncode, 0, f)


if __name__ == '__main__':
    unittest.main()
