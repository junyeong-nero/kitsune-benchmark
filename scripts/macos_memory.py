"""Read-only macOS headroom estimate for serial Colima benchmarks, not an OS quota."""
import json
import os
from pathlib import Path
import re
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class Budget:
    pressure: int
    used: int
    limit: int
    reserve: int
    vm: int
    zen: int
    available: int

    @property
    def can_continue(self):
        return self.pressure == 1 and self.used < self.limit

    def can_start(self, previous_peak=0):
        # Require space for another browser startup or the observed peak, whichever is larger.
        return self.can_continue and max(self.used + self.reserve, previous_peak) < self.limit


def budget(physical, pressure, available, host, vm, zen):
    if min(physical, vm, host) <= 0 or not 0 <= available <= physical or zen < 0:
        raise ValueError('invalid memory sample')
    used = host + vm
    # Keep the operator ceiling even on larger hosts. Reserve more when Zen is busy.
    ceiling = min(physical, 8_000_000_000)
    reserve = max(ceiling // 10, zen // 2)
    limit = max(0, min(ceiling, physical - zen - reserve, used + available - reserve))
    return Budget(pressure, used, limit, reserve, vm, zen, available)


def available_bytes(stats):
    page = re.search(r'page size of (\d+) bytes', stats)
    if not page:
        raise ValueError('unknown vm_stat format')
    pages = {k: int(n) for k, n in re.findall(r'^([^:\n]+):\s*(\d+)\.', stats, re.M)}
    # File-backed pages overlap inactive/speculative pages. Do not add both pools or count swap.
    reclaimable = min(pages['File-backed pages'], pages['Pages inactive'] + pages['Pages speculative'])
    return (pages['Pages free'] + reclaimable) * int(page[1])


def process_bytes(table, root):
    tasks = {}
    for line in table.splitlines():
        pid, parent, rss, exe = line.split(None, 3)
        tasks[int(pid)] = (int(parent), int(rss) * 1024, exe.lower())
    if root not in tasks:
        raise ValueError('launcher not found')
    owned = {root}
    while added := {pid for pid, (parent, _, _) in tasks.items() if parent in owned} - owned:
        owned.update(added)
    host = zen = 0
    for pid, (_, rss, exe) in tasks.items():
        name = Path(exe).name
        if pid in owned:
            host += rss
        elif '/zen.app/' in exe or name == 'zen':
            zen += rss
        elif name in {'pi', 'bun', 'node', 'python', 'uv', 'colima', 'limactl', 'firefox', 'web-ext'} or name.startswith('python3'):
            host += rss
    return host, zen


def read(*args):
    return subprocess.check_output(args, text=True, timeout=3, stderr=subprocess.DEVNULL).strip()


def colima_memory():
    profiles = [json.loads(line) for line in read('colima', 'list', '--json').splitlines()]
    vm, = [p for p in profiles if p['name'] == 'default' and p['status'] == 'Running' and p['runtime'] == 'docker']
    return int(vm['memory'])


def sample(vm):
    physical, pressure = map(int, read('sysctl', '-n', 'hw.memsize', 'kern.memorystatus_vm_pressure_level').split())
    host, zen = process_bytes(read('ps', '-axo', 'pid=,ppid=,rss=,comm='), os.getpid())
    return budget(physical, pressure, available_bytes(read('vm_stat')), host, vm, zen)


if __name__ == '__main__':
    current = sample(colima_memory())
    print(json.dumps({**vars(current), 'can_start': current.can_start(), 'can_continue': current.can_continue}))
