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


@dataclass
class StartWindow:
    """A new launch, including a resumed preflight, needs its own uninterrupted safe window."""
    previous_peak: int
    since: float | None = None
    last: float | None = None

    def ready(self, reading, now):
        if self.last is not None and not 0 < now - self.last <= 2:
            self.since = None
        self.last = now
        if not reading.can_start(self.previous_peak):
            self.since = None
            return False
        if self.since is None:
            self.since = now
        return now - self.since >= 30


@dataclass
class PeakSample:
    """Track one workload from its pre-launch baseline. Never use a partial trace for tuning."""
    baseline: int
    started: float

    def __post_init__(self):
        self.peak = self.baseline
        self.last = self.started
        self.max_gap = 0.0
        self.valid = True
        self.samples = 0

    def record(self, reading, now):
        gap = now - self.last
        self.max_gap = max(self.max_gap, gap)
        self.last = now
        self.samples += 1
        if not 0 < gap <= 2 or not reading.can_continue:
            self.valid = False
        self.peak = max(self.peak, reading.used)
        return self.valid

    def report(self, *, completed):
        return dict(baseline_bytes=self.baseline, peak_bytes=self.peak,
                    increase_bytes=self.peak - self.baseline, samples=self.samples,
                    max_gap_seconds=self.max_gap, valid=bool(completed and self.valid and self.samples))


def budget(physical, pressure, available, host, vm, zen):
    if physical <= 0 or host <= 0 or vm < 0 or not 0 <= available <= physical or zen < 0:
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


def colima_memory(*, allow_stopped=False):
    profiles = [json.loads(line) for line in read('colima', 'list', '--json').splitlines()]
    vm, = [p for p in profiles if p['name'] == 'default']
    if allow_stopped and vm['status'] == 'Stopped' and vm.get('runtime') == 'docker':
        return 0
    if vm['status'] != 'Running' or vm['runtime'] != 'docker' or int(vm['memory']) <= 0:
        raise ValueError('cannot verify running Colima allocation')
    return int(vm['memory'])


def sample(vm):
    physical, pressure = map(int, read('sysctl', '-n', 'hw.memsize', 'kern.memorystatus_vm_pressure_level').split())
    host, zen = process_bytes(read('ps', '-axo', 'pid=,ppid=,rss=,comm='), os.getpid())
    return budget(physical, pressure, available_bytes(read('vm_stat')), host, vm, zen)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--allow-stopped', action='store_true', help='Remote or fixture runs only: count a verified stopped Colima VM as zero.')
    current = sample(colima_memory(allow_stopped=parser.parse_args().allow_stopped))
    print(json.dumps({**vars(current), 'can_start': current.can_start(), 'can_continue': current.can_continue}))
