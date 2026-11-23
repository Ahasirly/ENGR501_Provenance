"""Notebook-level steps of the reproduction pipeline (used by notebooks/reproduce.ipynb).

Everything runs on the reader's own machine (CPU). Each step is idempotent: finished outputs are
reused, an interrupted training run resumes from its last completed epoch.
"""
import argparse
import contextlib
import hashlib
import io
import json
import math
import shutil
import subprocess
import time
from importlib import metadata
from pathlib import Path

from . import archive, experiment, results, synthetic, validate

ROOT = Path(__file__).resolve().parents[2]
SEEDS = (42, 43, 44, 45, 46)
MODELS = ('mlp', 'graphsage')
REFERENCE_NUMBERS = ROOT / 'results/final/numbers.json'
QUICKSTART_CONFIG = ROOT / 'configs/quickstart.json'


def config_for(seed):
    """The archived configuration of a seed (identical except for the seed)."""
    return ROOT / 'configs' / ('core.json' if seed == 42 else f'core_seed{seed}.json')


def _provenance_files(run_root):
    """Small provenance files next to a run, as the Slurm jobs wrote them (used by archive.collect)."""
    try:
        commit = subprocess.run(['git', '-C', str(ROOT), 'rev-parse', 'HEAD'], capture_output=True, text=True,
                                check=True).stdout.strip()
        dirty = subprocess.run(['git', '-C', str(ROOT), 'status', '--porcelain'], capture_output=True, text=True,
                               check=True).stdout.count('\n')
    except (OSError, subprocess.CalledProcessError):
        commit, dirty = 'unknown', 'unknown'
    (run_root / 'repo_commit.txt').write_text(f'{commit}\n')
    (run_root / 'repo_status.txt').write_text(f'{dirty}\n')
    packages = sorted(f"{d.metadata['Name']}=={d.version}" for d in metadata.distributions() if d.metadata['Name'])
    (run_root / 'environment.lock.txt').write_text('\n'.join(packages) + '\n')


def train_and_evaluate(export, model, seed, runs_dir, config=None, quiet=False, log=print):
    """Train one model with one seed on `export`, then evaluate it once on the test split.

    Output: runs_dir/<model>_s<seed>/<model>/ (checkpoints, history, threshold, evaluation, scores).
    Returns the model run directory."""
    config = Path(config or config_for(seed))
    run_root = Path(runs_dir) / f'{model}_s{seed}'
    model_dir = run_root / model
    if (model_dir / 'evaluation.json').exists():
        log(f'{model} seed {seed}: already evaluated ({model_dir})')
        return model_dir
    run_root.mkdir(parents=True, exist_ok=True)
    if not (run_root / 'repo_commit.txt').exists():
        _provenance_files(run_root)
    epochs = json.loads(config.read_text())['epochs']
    done = len((model_dir / 'history.jsonl').read_text().splitlines()) if (model_dir / 'history.jsonl').exists() else 0
    sink = io.StringIO() if quiet else None
    with contextlib.redirect_stdout(sink) if quiet else contextlib.nullcontext():
        t0 = time.monotonic()
        if done < epochs or not (model_dir / 'metadata.json').exists() or \
                'checkpoint_sha256' not in json.loads((model_dir / 'metadata.json').read_text()):
            experiment.train(argparse.Namespace(data=str(export), config=str(config), model=model, out=str(model_dir),
                                                resume=(model_dir / 'last.pt').exists()))
        experiment.evaluate(argparse.Namespace(data=str(export), run=str(model_dir)))
    ev = json.loads((model_dir / 'evaluation.json').read_text())
    log(f'{model} seed {seed}: threshold {ev["threshold"]:.3f}, TP {ev["tp"]}, FP {ev["fp"]}, F1 {ev["f1"]:.3f}, '
        f'PR-AUC {ev["pr_auc"]:.4f} ({(time.monotonic() - t0) / 60:.1f} min)')
    return model_dir


def run_experiment(export, runs_dir, seeds=SEEDS, models=MODELS, log=print):
    """All (model, seed) combinations; returns {(model, seed): model run directory}."""
    return {(m, s): train_and_evaluate(export, m, s, runs_dir, log=log) for s in seeds for m in models}


def archive_runs(runs_dir, archive_dir, seeds=SEEDS, models=MODELS, log=print):
    """Copy finished runs into archive_dir/runs/<model>_s<seed>/ (+ archive_dir/models/), lossless scores."""
    archive_dir = Path(archive_dir)
    for s in seeds:
        for m in models:
            if (archive_dir / 'runs' / f'{m}_s{s}').exists():
                continue
            with contextlib.redirect_stdout(io.StringIO()):
                archive.collect(Path(runs_dir) / f'{m}_s{s}', m, archive_dir, archive_dir / 'models')
    log(f'archive: {archive_dir}')
    return archive_dir


def compare_numbers(numbers, reference=REFERENCE_NUMBERS, seeds=SEEDS, models=MODELS, rel_tol=1e-9):
    """Compare per-run numbers ({model}.s{seed}.*) with the archived ones. Returns (rows, differences)."""
    ref = json.loads(Path(reference).read_text())
    keys = sorted(k for k in numbers if any(k.startswith(f'{m}.s{s}.') for m in models for s in seeds) and k in ref)
    diffs = [(k, ref[k], numbers[k]) for k in keys
             if not (isinstance(ref[k], (int, float)) and isinstance(numbers[k], (int, float))
                     and math.isclose(ref[k], numbers[k], rel_tol=rel_tol, abs_tol=1e-12)) and ref[k] != numbers[k]]
    rows = [dict(run=f'{m}_s{s}', **{f'{q}_{w}': (ref if w == 'paper' else numbers).get(f'{m}.s{s}.{q}')
                                      for q in ('pr_auc', 'f1', 'best_val_loss') for w in ('paper', 'yours')})
            for m in models for s in seeds if f'{m}.s{s}.pr_auc' in numbers]
    return rows, diffs


def regenerate(archive_dir, out_dir, export=None, seeds=SEEDS, models=MODELS, label=''):
    """Tables, figures and numbers from an archive; for a new archive, also the per-run comparison."""
    own = Path(archive_dir).resolve() == (ROOT / 'results').resolve()
    out = results.generate(archive=archive_dir, out=out_dir,
                           export_manifest=(Path(export) / 'manifest.json') if export else
                           (ROOT / 'results/export/core_14049209/manifest.json' if own else None),
                           diagnostics=ROOT / 'results/diagnostics' if own else None,
                           label=label, compare=REFERENCE_NUMBERS if own else None)
    if own or label:
        return out
    rows, diffs = compare_numbers(out['numbers'], seeds=seeds, models=models)
    out.update(per_run=rows, differences=diffs)
    return out


def _weights_equal(a, b):
    import torch
    x = torch.load(a, map_location='cpu', weights_only=True)['model']
    y = torch.load(b, map_location='cpu', weights_only=True)['model']
    return x.keys() == y.keys() and all(torch.equal(x[k], y[k]) for k in x)


def run_demo(out_dir, log=print):
    """Whole pipeline on a small deterministic SYNTHETIC export (minutes on a laptop CPU).

    Results are a functional demonstration only, not benchmark results."""
    out = Path(out_dir)
    if out.exists():
        if not (out / '.demo').exists():
            raise FileExistsError(f'{out} exists and was not created by run_demo')
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / '.demo').touch()
    summary = synthetic.make_synthetic_export(out / 'data', seed=0)
    log(f"synthetic export: {summary['nodes']} nodes, {summary['windows']} windows, {summary['events']:,} events, "
        f"{summary['positives']} labelled attack nodes")
    report = validate.validate(out / 'data')
    for k, v in report['checks'].items():
        log(f'  valid {k}: {v}')
    for model in MODELS:
        train_and_evaluate(out / 'data', model, 42, out / 'runs', config=QUICKSTART_CONFIG, quiet=True, log=log)
    archive_runs(out / 'runs', out / 'archive', seeds=(42,), log=lambda *_: None)
    generated = results.generate(archive=out / 'archive', out=out / 'final', export_manifest=None, diagnostics=None,
                                 label='SYNTHETIC DEMO')
    same = {}
    for model in MODELS:  # determinism: train again from scratch and compare weights bit for bit
        with contextlib.redirect_stdout(io.StringIO()):
            experiment.train(argparse.Namespace(data=str(out / 'data'), config=str(QUICKSTART_CONFIG), model=model,
                                                out=str(out / 'repeat' / model), resume=False))
        same[model] = _weights_equal(out / 'runs' / f'{model}_s42' / model / 'best.pt', out / 'repeat' / model / 'best.pt')
    log(f'repeated training bit-identical: {same}')
    return dict(out=out, numbers=generated['numbers'], repeat_identical=same, validation=report)


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
