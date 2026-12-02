"""Run the full suite once, or only recorded failures, without external network calls."""
import argparse
import json
from pathlib import Path
import socket
import ipaddress
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
OUT = ROOT / '.local/validation/final_integration'
ORIGINAL_CONNECT = socket.socket.connect


def local_only_connect(sock, address):
    # Windows asyncio needs loopback sockets for its internal wake-up pipe.
    if isinstance(address, tuple) and ipaddress.ip_address(address[0]).is_loopback:
        return ORIGINAL_CONNECT(sock, address)
    raise AssertionError('External network disabled during regression')


def loadable_id(value):
    if value.startswith('setUpClass ('):
        return value[len('setUpClass ('):-1]
    return value.split(' (', 1)[0]


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--failed', action='store_true')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    loader = unittest.TestLoader()
    previous = json.loads((OUT / 'regression_result.json').read_text()) if args.failed else None
    suite = loader.loadTestsFromNames(sorted({loadable_id(value) for value in previous['failed_ids']})) if args.failed else loader.discover(str(ROOT / 'tests'))
    mode = ('retry' + str(len(list(OUT.glob('regression_retry*.log'))) + 1)) if args.failed else 'full'
    with (OUT / f'regression_{mode}.log').open('w', encoding='utf-8') as log:
        with patch.object(socket.socket, 'connect', local_only_connect):
            result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
    report = dict(mode=mode, run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
                  skipped=len(result.skipped), failed_ids=[test.id() for test, _ in result.failures + result.errors])
    (OUT / 'regression_result.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    (OUT / f'regression_{mode}.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))
    sys.exit(0 if result.wasSuccessful() else 1)
