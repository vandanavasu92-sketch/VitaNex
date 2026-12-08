"""Consolidate local database experiments; API benchmarking is a separate stage."""
import argparse
import subprocess
import sys
from pathlib import Path
from datetime import datetime, timezone


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--confirm-local-synthetic', action='store_true', required=True)
    clone = p.add_mutually_exclusive_group(required=True)
    clone.add_argument('--prepare', action='store_true')
    clone.add_argument('--reuse-verified-clone', action='store_true')
    p.add_argument('--source', default='vitanex')
    p.add_argument('--runs', type=int, default=7)
    p.add_argument('--container', default='rutgers_postgresql')
    p.add_argument('--rls-config', default=str(Path(__file__).with_name('rls_config.example.json')))
    a = p.parse_args()
    root = Path('performance_results') / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    here = Path(__file__).parent

    def run(file, *args):
        subprocess.run([sys.executable, str(here / file), *args], check=True)

    common = ['--confirm-local-synthetic', '--container', a.container,
              '--runs', str(a.runs), '--output', str(root)]
    try:
        run('run_performance_tests.py', *common, '--source', a.source, '--exact-output',
            '--prepare' if a.prepare else '--reuse-verified-clone')
        for mode in ('write', 'mixed', 'concurrent'):
            run('benchmark_extra.py', mode, *common)
        run('benchmark_extra.py', 'rls', *common, '--config', a.rls_config)
    finally:
        if root.exists() and any(root.glob('*.csv')):
            run('generate_performance_report.py', str(root))
            print('Report (may contain partial results):', root / 'report.html')


if __name__ == '__main__':
    main()
