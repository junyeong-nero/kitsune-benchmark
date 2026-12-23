"""Compare MiniWoB++ seed-2 positive and negative controls with the page's first native reward."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from framework import miniwob
from pilot import checkout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--task', choices=miniwob.EXTENDED, action='append')
    args = parser.parse_args()
    checkout(args.source, miniwob.REVISION)
    with subprocess.Popen(['node', str(ROOT / 'tests/miniwob_controls.cjs')], text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as browser:
        for task in args.task or miniwob.EXTENDED:
            for correct in (True, False):
                with miniwob.episode(args.source, task, 2, 120) as (url, _, grade):
                    print(json.dumps([url, task, correct]), file=browser.stdin, flush=True)
                    line = browser.stdout.readline()
                    if not line:
                        raise RuntimeError(f'{task}: control browser exited early')
                    native = json.loads(line)
                    result = grade('')
                    if (native != [result.get('raw_reward'), result.get('reward'), 1]
                            or result['score'] != int(correct) or result.get('episode_timeout')):
                        raise AssertionError(f'{task}: expected pass={correct}, native={native}, got {result}')
            print(f'{task}: positive and negative controls OK', flush=True)
        browser.stdin.close()
        if browser.wait(timeout=15):
            raise RuntimeError('control browser exited abnormally')


if __name__ == '__main__':
    main()
