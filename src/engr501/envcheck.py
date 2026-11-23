"""Check the Python environment: interpreter, pinned package versions and required PyTorch APIs.

Usage: check() from Python, or python -m engr501.envcheck [--requirements FILE] [--strict] [--no-torch]
Prints a JSON report. --strict exits 1 if a pinned package is missing or has another version,
or if the PyTorch functional checks fail. Reads requirement pins of the form name==version.
"""
import argparse
import importlib
import json
import platform
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def pins(path):
    result = {}
    for line in Path(path).read_text().splitlines():
        m = re.match(r'^\s*([A-Za-z0-9_.-]+)\s*==\s*([^\s;#]+)', line)
        if m:
            result[m.group(1).lower()] = m.group(2)
    return result


def torch_checks():
    import torch
    torch.use_deterministic_algorithms(True)
    torch.manual_seed(0)
    a = torch.sparse_coo_tensor(torch.tensor([[0, 1], [1, 0]]), torch.ones(2), (2, 2)).coalesce()
    x = torch.randn(2, 3, requires_grad=True)
    y = torch.sparse.mm(a, x).sum()
    y.backward()
    s = torch.full((2,), -torch.inf).scatter_reduce(0, torch.tensor([0, 0]), torch.tensor([1.0, 2.0]), 'amax')
    return dict(sparse_mm_backward=bool(torch.isfinite(x.grad).all()), scatter_reduce_amax=s.tolist() == [2.0, float('-inf')],
                cuda_required=False, threads=torch.get_num_threads())


def check(requirements=ROOT / 'requirements.txt', torch=True):
    """Return a report dict; report['ok'] is False if a pin or a PyTorch check fails."""
    args = argparse.Namespace(requirements=str(requirements), no_torch=not torch)
    report = dict(python=sys.version.split()[0], implementation=platform.python_implementation(),
                  platform=platform.platform(), machine=platform.machine(), requirements=args.requirements,
                  packages={}, problems=[])
    if not (3, 9) <= sys.version_info[:2] <= (3, 12):
        report['problems'].append(f'Python {report["python"]} outside the supported 3.9-3.12 range')
    for name, wanted in pins(args.requirements).items():
        module = {'pytorch': 'torch'}.get(name, name)
        try:
            version = importlib.import_module(module).__version__
        except ImportError:
            version = None
        report['packages'][name] = dict(required=wanted, installed=version)
        # torch wheels from the CPU index carry a +cpu local tag; the macOS wheel does not.
        if version is None or (version != wanted and version.split('+')[0] != wanted.split('+')[0]):
            report['problems'].append(f'{name}: required {wanted}, installed {version}')
    if not args.no_torch and 'torch' in report['packages']:
        try:
            report['torch_checks'] = torch_checks()
            if not all(v for k, v in report['torch_checks'].items() if k in ('sparse_mm_backward', 'scatter_reduce_amax')):
                report['problems'].append('PyTorch functional checks failed')
        except Exception as error:  # noqa: BLE001 - report any import/runtime failure
            report['problems'].append(f'PyTorch checks raised {error!r}')
    report['ok'] = not report['problems']
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--requirements', default=str(ROOT / 'requirements.txt'))
    parser.add_argument('--strict', action='store_true')
    parser.add_argument('--no-torch', action='store_true', help='skip PyTorch checks (results-only env)')
    args = parser.parse_args()
    report = check(args.requirements, not args.no_torch)
    print(json.dumps(report, indent=2))
    sys.exit(1 if args.strict and report['problems'] else 0)


if __name__ == '__main__':
    main()
