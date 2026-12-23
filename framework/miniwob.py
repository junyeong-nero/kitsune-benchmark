"""One local, seeded MiniWoB++ episode. Only the harness receives the native reward."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import secrets
from threading import Event, Lock, Thread

REVISION = 'b128d8472480aa7df5152d87d3b4f0d5995eaa7d'
ARMS = ('kitsune', 'playwright', 'chrome-devtools', 'mozilla', 'aside', 'egolite')
BASIC = ('click-button', 'enter-text', 'choose-list', 'click-checkboxes', 'drag-box', 'use-slider')
VISUAL = ('click-color', 'click-shades', 'click-shape', 'count-shape', 'count-sides', 'identify-shape',
          'grid-coordinate', 'visual-addition', 'number-checkboxes', 'click-pie')
PRECISION = ('drag-circle', 'drag-single-shape', 'drag-items-grid', 'drag-items', 'drag-sort-numbers',
             'use-slider-2', 'use-spinner', 'resize-textarea', 'highlight-text-2', 'scroll-text-2')
DYNAMIC = ('button-delay', 'click-collapsible-2', 'click-tab-2-hard', 'click-menu', 'click-dialog-2',
           'enter-text-dynamic', 'read-table-2', 'choose-date', 'form-sequence-3', 'click-checkboxes-large')
EXTENDED = VISUAL + PRECISION + DYNAMIC
TASKS = BASIC + EXTENDED
INTENT = ('Follow the instruction shown on the page. The episode starts automatically. '
          'Complete it once only; do not reload, open another copy or restart the episode.')


def arguments(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--task', action='append', choices=TASKS)
    group.add_argument('--extended', action='store_true', help='run the 30-task interaction set instead of the basic six')
    group.add_argument('--all-tasks', action='store_true', help='run both basic and extended sets (36 tasks)')
    arms = parser.add_mutually_exclusive_group()
    arms.add_argument('--arm', action='append', choices=ARMS, help='repeatable, default: kitsune')
    arms.add_argument('--all-arms', action='store_true', help='all six arms, including both macOS app profiles')
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--episode-seconds', type=int, default=120)


def selected(args):
    if args.all_tasks:
        return TASKS
    return args.task or (EXTENDED if args.extended else BASIC)


def options(args, task):
    if not 0 <= args.seed < 2**32 or not 1 <= args.episode_seconds <= 3600:
        raise ValueError('seed must be uint32 and episode duration 1–3600 seconds')
    return dict(seed=args.seed, episode_seconds=args.episode_seconds, timeout=args.episode_seconds + 60)


def prepare(source, cell):
    return episode(source, cell['task'], cell['seed'], cell['episode_seconds'])


# Run after the original onload handler creates the START cover. Keep upstream genProblem,
# action handlers, countdown and scoring. Prevent another start after the first terminal action.
BOOT = '''<script>
window.addEventListener('load', () => {
  const end = core.endEpisode;
  core.startEpisode = () => {};
  core.endEpisode = (...args) => {
    end(...args);
    if (!WOB_DONE_GLOBAL || WOB_EPISODE_ID !== 1) return;
    core.endEpisode = () => {};
    navigator.sendBeacon('../REPORT', JSON.stringify([WOB_RAW_REWARD_GLOBAL, WOB_REWARD_GLOBAL,
                                                   WOB_REWARD_REASON === 'timed out']));
  };
  Math.seedrandom(SEED);
  core.EPISODE_MAX_TIME = DURATION;
  core.startEpisodeReal();
  navigator.sendBeacon('../REPORT', '"started"');
});
</script>'''


@contextmanager
def episode(checkout, task, seed, seconds):
    if task not in TASKS or not 0 <= seed < 2**32 or not 1 <= seconds <= 3600:
        raise ValueError('invalid MiniWoB++ task, seed or duration')
    root = checkout / 'miniwob/html'
    route = f'/miniwob/{task}.html'
    html = (root / route[1:]).read_text(encoding='utf-8')
    report = secrets.token_urlsafe(24)
    boot = BOOT.replace('REPORT', report).replace('SEED', str(seed)).replace('DURATION', str(seconds * 1000))
    if '</body>' not in html:
        raise ValueError('missing MiniWoB++ body')
    page = html.replace('</body>', boot + '</body>').encode()
    started, done, opened = Event(), Event(), Event()
    result, lock = {}, Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == route:
                with lock:
                    if opened.is_set():
                        return self.send_error(410)
                    opened.set()
                data = page
            else:
                asset = (root / self.path.lstrip('/')).resolve()
                if not any(asset.is_relative_to((root / sub).resolve()) for sub in ('core', 'common')) or not asset.is_file():
                    return self.send_error(404)
                data = asset.read_bytes()
            self.send_response(200)
            mime = mimetypes.guess_type(self.path)[0] or 'application/octet-stream'
            self.send_header('Content-Type', mime + '; charset=utf-8' if mime.startswith('text/') else mime)
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            if self.path != '/' + report or not opened.is_set():
                return self.send_error(404)
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 128:
                    raise ValueError
                payload = json.loads(self.rfile.read(size))
                if payload == 'started':
                    started.set()
                else:
                    raw, reward, expired = payload
                    if type(expired) is not bool or not all(type(x) in (int, float) and -1 <= x <= 1 for x in (raw, reward)):
                        raise ValueError
                    with lock:
                        if not done.is_set():
                            result.update(raw_reward=raw, reward=reward, episode_timeout=expired)
                            done.set()
            except (ValueError, TypeError):
                return self.send_error(400)
            self.send_response(204)
            self.end_headers()

    def grade(_answer):
        if done.wait(1):
            return dict(result, score=float(result['raw_reward'] == 1 and not result['episode_timeout']))
        if opened.is_set() and not started.is_set():
            raise RuntimeError('MiniWoB++ page did not initialize')
        return dict(score=0.0, episode='unfinished' if started.is_set() else 'not_opened')

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}{route}', INTENT, grade
        finally:
            server.shutdown()
            thread.join()
