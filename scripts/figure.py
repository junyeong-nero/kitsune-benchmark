"""Render a WebArena-Pro summary figure (SVG) from reports' metrics CSVs (summary.py --csv).

Restored from the generator of docs/assets/2026-11-19-four-way.svg and 2026-11-20-webarena-pro-four-way.svg (removed
in 494b049). docs/assets/2026-12-03-webarena-pro-four-arm-claude.svg came from this script at bb453a1. A figure shows
groups of rows, each from one report's CSV and one harness, restricted to the tasks of the first group's CSV. Every
position comes from the grid constants below, so columns, rows and bars stay aligned. FIGURES holds each figure's
groups, text and axis ranges. A figure may leave cells out: `excluded` drops (arm, task) cells that were not graded,
and `cost_exclude` keeps tasks out of the input and call means of every arm (a timeout has no usage receipt).
Rows with `usage_source` partial_stream (summed from a stream without a result event) stay out of those means too.

Usage: python3 scripts/figure.py docs/assets/<figure>.svg --figure <figure>
"""
import argparse
from collections import defaultdict
import csv
from pathlib import Path
import re

ICONS = Path(__file__).resolve().parents[1] / 'figure-icons'
RESULTS = Path(__file__).resolve().parents[1] / 'docs/results'
W = 1200
LEFT, RIGHT = 48, 1152

# Columns: [start, end] in x.
COL_TOOL = (48, 300)
COL_PASS = (324, 496)
COL_INPUT = (520, 866)
COL_CALLS = (890, RIGHT)
INPUT_SCALE, CALLS_SCALE = 290, 200        # px of a figure's input_max tokens and calls_max calls

ROW_TOP, ROW_H, GROUP_H = 300, 76, 40    # GROUP_H: the label band above each group's rows
BAR_H = 20

ARMS = {  # key: name, mode, color
    'kitsune': ('Kitsune', 'Python scripts · extension', 'url(#fox)'),
    'chrome-devtools': ('Chrome DevTools', '37 tools · Chrome CDP', '#d4b5e6'),
    'playwright': ('Playwright MCP', '25 tools · Playwright', '#e7d9bd'),
    'mozilla': ('mozilla/firefox-mcp', '37 tools · WebDriver BiDi', '#86b9a8'),
    'aside': ('Aside', 'JavaScript via CLI · Aside app', '#c6dcb0'),
    'egolite': ('EgoLite', 'JavaScript via CLI · EgoLite app', '#9cc3d0'),
}
ARM_PAD = 4 / 48   # arm icons leave 4/48 of their box empty on each side; offset so the drawing aligns to the grid
INK, CREAM, MUTED, LINE, ALERT, ORANGE = '#09272a', '#fff0d6', '#a5bdb0', '#2f5149', '#ef7a6a', '#ffbb73'

FIGURES = {
    '2026-12-03-webarena-pro-grouped': {
        'title': 'WebArena-Pro, 13 tasks: Kitsune, Playwright MCP and mozilla/firefox-mcp (2026-12-03); '
                 'Aside and EgoLite (2026-11-20)',
        'groups': [  # (CSV in docs/results, harness, arms, bold label, label)
            ('2026-12-03-webarena-pro-four-arm-claude.csv', 'claude', ['kitsune', 'playwright', 'mozilla'],
             'MCP SERVERS', '2026-12-03 run · 13 tasks · headless Firefox'),
            ('2026-11-20-webarena-pro-four-way.csv', 'claude', ['aside', 'egolite'],
             'AGENTIC BROWSERS', '2026-11-20 run, a different day · the same 13 tasks out of its 26 · Kitsune above is not from this run'),
        ],
        'tag': 'KITSUNE BENCHMARK / WEBARENA-PRO',
        'headline': 'One task apart on success. Up to 4.8× on input.',
        'subtitle': '13 WebArena-Pro tasks · MCP servers on 2026-12-03, agentic browsers on 2026-11-20 · graded by backend state and answers',
        'legend': 'Claude Code · claude-opus-5-5 · subscription',
        'input': (500_000, 100_000), 'calls': (40, 10),
        'finding': ('Pass rate did not separate the tools:', ' every miss was wap-077, where every tool found the same Delta flight.',
                    'Playwright MCP passed it by naming the flight number; Kitsune, mozilla, Aside and EgoLite left it out.'),
        'notes': ['Means per attempt; input includes cache. Both runs count calls and input the same way: a call is one Claude Code tool call,',
                  'that is one MCP call or one Aside/EgoLite CLI command running a JavaScript snippet. A Kitsune script or a CLI command can batch actions.',
                  'One repeat per task. Kitsune main 571ca21 (0.9.0 code). Aside and EgoLite ran in their own apps on existing profiles.',
                  'Kitsune 4e6d6fb also ran these 13 tasks on 2026-11-20: 13/13, with 100k input and 8.2 calls per attempt.',
                  'The 13 come from earlier runs: 12 tasks every arm there always passed, plus wap-077. They compare cost, not success. No LLM judge: not comparable to the paper.'],
    },
    '2026-12-04-webarena-pro-grouped': {
        'title': 'WebArena-Pro, 20 tasks on 18 sites: Kitsune, Playwright MCP, mozilla/firefox-mcp, Aside and EgoLite (2026-12-04)',
        'groups': [
            ('2026-12-04-webarena-pro-six-arm-claude.csv', 'claude', ['kitsune', 'playwright', 'mozilla'],
             'MCP SERVERS', 'headless Firefox, a new profile per attempt'),
            ('2026-12-04-webarena-pro-six-arm-claude.csv', 'claude', ['aside', 'egolite'],
             'AGENTIC BROWSERS', 'the same run · their own apps on an existing profile'),
        ],
        'excluded': {('aside', 'wap-227')}, 'cost_exclude': {'wap-247'},
        'tag': 'KITSUNE BENCHMARK / WEBARENA-PRO',
        'headline': '9 to 12 of 20 passed. Up to 6.8× on input.',
        'subtitle': '20 WebArena-Pro tasks on 18 sites · one run, 2026-12-04 · graded by backend state and answers',
        'legend': 'Claude Code · claude-opus-5-5 · subscription',
        'input': (1_500_000, 500_000), 'calls': (80, 20),
        'finding': ('Pass rate did not rank the tools:', ' 17 of the 20 tasks gave the same result on every tool.',
                    'One task separated them, drawing on Penpot\'s canvas: mozilla and EgoLite passed it, and Kitsune scored 0 (its pointer events are synthetic).'),
        'notes': ['Means per attempt; input includes cache. A call is one Claude Code tool call: one MCP call or one Aside/EgoLite CLI command running a',
                  'JavaScript snippet. A Kitsune script or a CLI command can batch actions. One repeat per task. Kitsune 1104bad (0.9.0).',
                  'Input and calls leave out wap-247 for every tool: four tools timed out on it, and a timeout has no usage receipt.',
                  'Aside is 9 of 19: the harness could not sign it in for one task. Aside and EgoLite ran on a shared profile with a Korean UI on two sites.',
                  'The 20 are a sample by site, drawn without any tool\'s results. No LLM judge: not comparable to the paper.'],
    },
    '2026-12-15-webarena-pro-grouped': {
        'title': 'WebArena-Pro, 18 tasks on 16 sites (Pi / antigravity-gemini-4-neon): Kitsune (2026-12-14); '
                 'Chrome DevTools MCP, Playwright MCP, mozilla/firefox-mcp, Aside and EgoLite (2026-12-15)',
        'groups': [
            (('2026-12-14-kitsune-0.9.1-pi-neon.csv', '2026-12-15-webarena-pro-five-arm-pi-neon.csv'), 'pi',
             ['kitsune', 'chrome-devtools', 'playwright', 'mozilla'],
             'MCP SERVERS', 'headless browser, a fresh profile per attempt (Kitsune 2026-12-14; others 2026-12-15)'),
            ('2026-12-15-webarena-pro-five-arm-pi-neon.csv', 'pi', ['aside', 'egolite'],
             'AGENTIC BROWSERS', '2026-12-15 run · their own Chromium apps on an existing profile'),
        ],
        'excluded': {('aside', 'wap-227')}, 'include_partial': True,
        'arm_modes': {'playwright': '25 tools · Playwright (0 code)'},
        'tag': 'KITSUNE BENCHMARK / WEBARENA-PRO',
        'headline': '7 to 10 of 18 passed. Up to 7.0× on input.',
        'subtitle': '18 WebArena-Pro tasks on 16 sites · Pi + antigravity-gemini-4-neon · graded by backend state and answers',
        'legend': 'Pi 1.10.0 · google/antigravity-gemini-4-neon · MCP direct',
        'input': (1_500_000, 500_000), 'calls': (80, 20),
        'finding': ('Code-execution tools cut input tokens:', ' Kitsune (10/18) and EgoLite (10/18) tied on passes, with Kitsune at 215k cache-inclusive input/attempt.',
                    'Other MCP servers (single-action on Neon; 0 Playwright code calls) used 6.6×–7.0× Kitsune\'s input (1,428k–1,501k); Kitsune and Playwright passed wap-204.'),
        'notes': ['Means per attempt across all graded cells; input is cache-inclusive (input + cacheWrite + cacheRead), not billed cost. One repeat; 600 s timeout.',
                  'Kitsune 0.9.1 (851b0d4), Chrome DevTools MCP 1.16.0, Playwright MCP 0.0.87, mozilla/firefox-mcp 0.11.2 (cd3bc80), Aside 2.26.1213, EgoLite 0.6.4.33.',
                  'Execution modes: Kitsune/Aside/EgoLite run code; Playwright MCP made 0 browser_run_code_unsafe calls on Neon (92 on Opus); calls are not equivalent units.',
                  'Timeout cells (Playwright 1, mozilla 4) include Pi partial-stream usage up to cutoff (lower bound); excluding them: Playwright 1,220k, mozilla 1,168k.',
                  'Aside is 8 of 17: sign-in failed on wap-227 (shared localhost cookie). wap-057 (firefly) and wap-171 (nextcloud) excluded: arm64 Rosetta PHP segfault.',
                  'Sites ran locally in Colima (macOS arm64); grading uses backend state and exact answers (no LLM judge). One repeat does not isolate model vs strategy causes.'],
    },
    '2026-12-16-webarena-pro-grouped': {
        'title': 'WebArena-Pro, 18 tasks on 16 sites (Pi / claude-opus-5-5): Kitsune, Chrome DevTools MCP, Playwright MCP, '
                 'mozilla/firefox-mcp, Aside and EgoLite (2026-12-15 to 2026-12-16)',
        'groups': [
            ('2026-12-16-webarena-pro-six-arm-pi-opus.csv', 'pi', ['kitsune', 'chrome-devtools', 'playwright', 'mozilla'],
             'MCP SERVERS', 'headless browser, a fresh profile per attempt'),
            ('2026-12-16-webarena-pro-six-arm-pi-opus.csv', 'pi', ['aside', 'egolite'],
             'AGENTIC BROWSERS', 'the same run · their own Chromium apps on an existing profile'),
        ],
        'excluded': {('aside', 'wap-227')}, 'include_partial': True,
        'arm_modes': {'playwright': '25 tools · mixed (92 code calls)'},
        'tag': 'KITSUNE BENCHMARK / WEBARENA-PRO',
        'headline': '8 to 10 of 18 passed. Up to 15.4× on input.',
        'subtitle': '18 WebArena-Pro tasks on 16 sites · Pi + claude-opus-5-5 · graded by backend state and answers',
        'legend': 'Pi 1.10.0 · claude-opus-5-5 (thinking medium) · MCP direct',
        'input': (3_500_000, 1_000_000), 'calls': (120, 40),
        'finding': ('Cache-inclusive input split held:', ' code-execution arms used 222k–325k/attempt; Playwright (mixed) 952k, Chrome DevTools 975k, mozilla 3,417k.',
                    'Pass rate converged (8–10/18). Playwright made 92 browser_run_code_unsafe calls (8/18 cells); audit (#190) flagged page evaluation in 10 cells.'),
        'notes': ['Means per attempt across all graded cells; input is cache-inclusive (input + cacheWrite + cacheRead), not billed cost. Same pins as 2026-12-15; 1 repeat; 600 s.',
                  'Execution modes (#191): Kitsune/Aside/EgoLite run code; Chrome DevTools and mozilla are single-action; Playwright was mixed (92 code calls, 8/18 cells; 0 on Neon).',
                  'Tool calls are not equivalent units across arms; running Playwright code is not itself page evaluation. Single-action Playwright needs a separate no-code run.',
                  'Policy audit (#190): at least 13 successful page-evaluation calls across 10 cells (2 passes: Playwright wap-151, mozilla wap-142); raw grades unchanged; rerun to rank.',
                  'Timeout cells (EgoLite 1, Playwright 1, mozilla 1) include Pi partial-stream usage up to cutoff; excluding them: mozilla 2,942k, Playwright 955k, EgoLite 314k.',
                  'Aside is 8 of 17: sign-in failed on wap-227 (shared localhost cookie). wap-057 (firefly) and wap-171 (nextcloud) excluded: arm64 Rosetta PHP segfault.',
                  'Sites ran locally in Colima (macOS arm64); grading uses backend state and exact answers (no LLM judge). One repeat does not isolate wap-204 cause.'],
    },
    '2026-12-21-webarena-pro-grouped': {
        'header_style': 'v2',
        'title': 'WebArena-Pro, 18 tasks on 16 sites (Pi / antigravity-gemini-4-neon:high): Kitsune main (8f8841e), '
                 'Chrome DevTools MCP, Playwright MCP, mozilla/firefox-mcp, Aside and EgoLite (2026-12-21)',
        'groups': [
            ('2026-12-21-webarena-pro-six-arm-pi-neon-high.csv', 'pi',
             ['kitsune', 'chrome-devtools', 'playwright', 'mozilla'],
             'MCP SERVERS', 'headless browser, a fresh profile per attempt'),
            ('2026-12-21-webarena-pro-six-arm-pi-neon-high.csv', 'pi', ['aside', 'egolite'],
             'AGENTIC BROWSERS', 'same day · their own Chromium apps on an existing profile'),
        ],
        'excluded': {('aside', 'wap-227')}, 'include_partial': True,
        'arm_modes': {
            'kitsune': 'Python scripts · main (8f8841e)',
            'playwright': '25 tools · Playwright (0 code)',
            'egolite': 'JavaScript via CLI · EgoLite 0.6.5',
        },
        'tag': 'KITSUNE BENCHMARK · WEBARENA-PRO · 2026-12-21',
        'tag_width': 532,
        'headline': 'Kitsune led at 10/18 passed — up to 6.2× less input.',
        'subtitle': '6 browser tools on 18 WebArena-Pro tasks (16 sites) · graded by backend state &amp; exact answers',
        'meta_chips': [
            ('MODEL', 'Pi 1.10.0 · antigravity-gemini-4-neon:high', 350),
            ('KITSUNE', 'main (8f8841e)', 192),
            ('BUDGET', '600s · 1 repeat', 180),
            ('POLICY', '0/107 flagged', 174),
        ],
        'input': (3_000_000, 1_000_000), 'calls': (80, 20),
        'finding': ('Kitsune led under Neon high (0 timeouts):', ' 10/18 passed at 415k mean cache-inclusive input (177 s median), lowest across all 6 arms.',
                    'Thinking high increased timeouts on other arms (12 total vs 5 on medium); other MCPs used 4.7×–6.2× Kitsune\'s input on 17 common tasks.'),
        'notes': ['Means per attempt across all graded cells; input is cache-inclusive (input + cacheWrite + cacheRead), not billed dollar cost. One repeat; 600 s timeout.',
                  'Pins: Kitsune main (8f8841e), Chrome DevTools MCP 1.16.0 (Chrome 160), Playwright MCP 0.0.87, mozilla/firefox-mcp 0.11.2 (cd3bc80), Aside 2.26.1213, EgoLite 0.6.5.39.',
                  'Execution modes (#191): Kitsune/Aside/EgoLite run code; Playwright made 0 browser_run_code_unsafe calls (single-action on Neon); calls are not equivalent units.',
                  'Timeouts (EgoLite 1, Chrome DT 1, Playwright 2, mozilla 8) include Pi partial-stream (lower bound); excl. TO: Chrome DT 2,401k, Playwright 2,083k, mozilla 800k.',
                  'Policy compliance (#190/#208): 0/107 graded cells flagged across all 6 arms. Aside excludes wap-227 (sign-in failed twice on shared localhost cookie).',
                  'wap-057 (firefly) and wap-171 (nextcloud) excluded: arm64 Rosetta PHP segfault on local Colima. Grading uses backend state and exact answers (no LLM judge).'],
    },
}


def icon(name, x, y, size, color=None):
    """Inline an icon file's children, scaled from its viewBox into a size x size box at (x, y)."""
    text = (ICONS / f'{name}.svg').read_text()
    view = float(re.search(r'viewBox="0 0 ([\d.]+)', text)[1])
    root = re.search(r'<svg([^>]*)>', text)[1]
    inner = re.sub(r'^.*?<svg[^>]*>|</svg>\s*$', '', text.strip(), flags=re.S)
    # Keep the root's presentation attributes (fill="none", stroke=..., etc.); drop sizing ones.
    attrs = ''.join(f' {k}="{v}"' for k, v in re.findall(r'([\w:-]+)="([^"]*)"', root)
                    if k not in ('xmlns', 'width', 'height', 'viewBox'))
    attrs += f' color="{color}"' if color else ''
    return f'<g transform="translate({x} {y}) scale({size / view:g})"{attrs}>{inner}</g>'


def header(x, y, icon_name, label, sublabel=None):
    out = icon(icon_name, x, y - 17, 22, MUTED) + \
        f'<text x="{x + 30}" y="{y}" fill="{MUTED}" font-size="13" font-weight="700" letter-spacing="1.2">{label}</text>'
    if sublabel:
        out += f'<text x="{x + 30}" y="{y + 17}" fill="#7f9f94" font-size="11.5">{sublabel}</text>'
    return out


def summarize(rows, harness, tasks=None, excluded=(), cost_exclude=(), include_partial=False):
    """Per arm: attempts, passes and per-attempt means of input tokens and tool calls, over tasks if given."""
    groups = defaultdict(list)
    for r in rows:
        if r['harness'] == harness and (tasks is None or r['task'] in tasks) and (r['arm'], r['task']) not in excluded:
            groups[r['arm']].append(r)
    out = {}
    for arm, g in groups.items():
        cost = [r for r in g if r['task'] not in cost_exclude
                and (include_partial or r.get('usage_source') != 'partial_stream')]
        out[arm] = {'attempts': len(g), 'pass': sum(r['status'] == 'pass' for r in g),
                    'timeouts': sum(r.get('status') == 'error' and r.get('error') == 'timeout' for r in g),
                    'mean_input_tokens': sum(int(r['input']) for r in cost) / len(cost),
                    'mean_tool_calls': sum(int(r['tool_calls']) for r in cost) / len(cost)}
    return out


def load(spec):
    """Each group's summary of its arms, over the tasks of the first group's CSV."""
    summaries, tasks = [], None
    for name, harness, arms, _, _ in spec['groups']:
        names = (name,) if isinstance(name, str) else name
        rows = []
        for n in names:
            with (RESULTS / n).open(newline='') as f:
                rows.extend(r for r in csv.DictReader(f) if r['harness'] == harness)
        tasks = tasks or {r['task'] for r in rows}
        excluded = spec.get('excluded', set())
        s = summarize(rows, harness, tasks, excluded, spec.get('cost_exclude', set()),
                      include_partial=spec.get('include_partial', False))
        if any(s[arm]['attempts'] != len(tasks) - sum(a == arm for a, _ in excluded) for arm in arms):
            raise ValueError(f'{name}: an arm lacks one attempt per task')
        summaries.append({arm: s[arm] for arm in arms})
    return summaries


def render(summaries, spec):
    (input_max, input_step), (calls_max, calls_step) = spec['input'], spec['calls']
    # Each group: a label band, then its rows. bands: (label top, first row top, rows end).
    bands, top = [], ROW_TOP
    for (_, _, arms, _, _) in spec['groups']:
        bands.append((top, top + GROUP_H, top + GROUP_H + len(arms) * ROW_H))
        top = bands[-1][2]
    axis_y = top
    box = axis_y + 44
    height = box + 96 + 22 * (len(spec['notes']) - 1) + 32
    desc = '; '.join(f'{ARMS[k][0]}: passed {v["pass"]}/{v["attempts"]}, mean input {v["mean_input_tokens"] / 1000:.0f}k '
                     f'tokens, mean tool calls {v["mean_tool_calls"]:.1f}' for s in summaries for k, v in s.items())
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{height}" viewBox="0 0 {W} {height}" role="img" '
           'aria-labelledby="title desc">',
           f'<title id="title">{spec["title"]}</title>',
           f'<desc id="desc">{desc}.</desc>',
           '<defs><linearGradient id="bg" x2="1" y2="1"><stop stop-color="#091f23"/><stop offset="1" stop-color="#10483f"/></linearGradient>'
           '<linearGradient id="fox"><stop stop-color="#f58b42"/><stop offset="1" stop-color="#ffc36d"/></linearGradient></defs>',
           f'<rect width="{W}" height="{height}" rx="28" fill="url(#bg)"/>',
           '<g font-family="Arial, Helvetica, sans-serif">']
    v2 = spec.get('header_style') == 'v2'
    # Title block.
    tag_w = spec.get('tag_width', 404)
    out += [f'<rect x="{LEFT}" y="38" width="{tag_w}" height="32" rx="16" fill="#173c39" stroke="#46635a"/>',
            '<circle cx="66" cy="54" r="5" fill="#b8d89d"/>',
            f'<text x="82" y="59.5" fill="#c9ddba" font-size="14" letter-spacing="2">{spec["tag"]}</text>',
            f'<text x="{LEFT}" y="122" fill="{CREAM}" font-size="{36 if v2 else 38}" font-weight="700">{spec["headline"]}</text>',
            f'<text x="{LEFT}" y="156" fill="#b5ccc1" font-size="{17 if v2 else 18}">{spec["subtitle"]}</text>',
            icon('arm-kitsune', RIGHT - 60 * (1 - ARM_PAD), 38 - 60 * ARM_PAD, 60)]
    if v2:
        cx = LEFT
        for key, val, cw in spec['meta_chips']:
            out += [f'<rect x="{cx}" y="176" width="{cw}" height="30" rx="8" fill="#133432" stroke="#36574f"/>',
                    f'<text x="{cx + 12}" y="195.5" font-size="13"><tspan fill="#8fb3a4" font-weight="700" '
                    f'letter-spacing="0.8">{key}</tspan><tspan fill="#e6f0e8">  {val}</tspan></text>']
            cx += cw + 12
        out.append(f'<path d="M{LEFT} 224 H{RIGHT}" stroke="{LINE}" stroke-width="1"/>')
        y = ROW_TOP - 42
        out += [f'<text x="{COL_TOOL[0]}" y="{y}" fill="{MUTED}" font-size="13" font-weight="700" letter-spacing="1.2">TOOL</text>',
                f'<text x="{COL_TOOL[0]}" y="{y + 17}" fill="#7f9f94" font-size="11.5">execution mode</text>',
                header(COL_PASS[0], y, 'metric-success', 'TASKS PASSED ↑', 'higher is better · timeouts'),
                header(COL_INPUT[0], y, 'metric-tokens', 'MEAN INPUT TOKENS ↓', 'lower is better · cache-inclusive'),
                header(COL_CALLS[0], y, 'metric-tools', 'MEAN TOOL CALLS ↓', 'lower is better · per attempt')]
    else:
        # The agent, aligned to the input bar column. One harness, so no swatch: each arm has its own colour.
        out.append(f'<text x="{COL_INPUT[0]}" y="209" fill="#d3ded0" font-size="15">{spec["legend"]}</text>')
        # Column headers.
        y = ROW_TOP - 22
        out += [f'<text x="{COL_TOOL[0]}" y="{y}" fill="{MUTED}" font-size="13" font-weight="700" letter-spacing="1.2">TOOL</text>',
                header(COL_PASS[0], y, 'metric-success', 'TASKS PASSED'),
                header(COL_INPUT[0], y, 'metric-tokens', 'INPUT TOKENS / ATTEMPT'),
                header(COL_CALLS[0], y, 'metric-tools', 'TOOL CALLS / ATTEMPT')]
    # Grid lines over each group's rows and axis ticks, drawn under the bars.
    ticks = [(COL_INPUT[0] + v / input_max * INPUT_SCALE, f'{v // 1000}k') for v in range(0, input_max + 1, input_step)]
    ticks += [(COL_CALLS[0] + v / calls_max * CALLS_SCALE, str(v)) for v in range(0, calls_max + 1, calls_step)]
    out.append(f'<path d="{" ".join(f"M{x:g} {first} V{end}" for _, first, end in bands for x, _ in ticks)}" '
               f'stroke="{LINE}" stroke-width="1"/>')
    out += [f'<text x="{x:g}" y="{axis_y + 20}" fill="{MUTED}" font-size="13" text-anchor="middle">{t}</text>' for x, t in ticks]
    for (_, _, _, bold, label), (label_top, first, _), s in zip(spec['groups'], bands, summaries):
        # Group label: a solid rule with the group's name and source run above it.
        out += [f'<text x="{LEFT}" y="{label_top + 26}" fill="#c9ddba" font-size="13"><tspan font-weight="700" '
                f'letter-spacing="1.2">{bold}</tspan> · {label}</text>',
                f'<path d="M{LEFT} {first} H{RIGHT}" stroke="#46635a"/>']
        for row, (key, v) in enumerate(s.items()):
            name, mode, color = ARMS[key]
            mode = spec.get('arm_modes', {}).get(key, mode)
            top = first + row * ROW_H
            mid = top + ROW_H / 2
            if key == 'kitsune':
                out.append(f'<rect x="{LEFT - 16}" y="{top + 4}" width="{RIGHT - LEFT + 32}" height="{ROW_H - 8}" rx="14" '
                           'fill="#f58b42" fill-opacity="0.07" stroke="#f58b42" stroke-opacity="0.35"/>')
            elif row:
                out.append(f'<path d="M{LEFT} {top} H{RIGHT}" stroke="{LINE}" stroke-dasharray="2 4"/>')
            out += [icon(f'arm-{key}', COL_TOOL[0] - 40 * ARM_PAD, mid - 20, 40),
                    f'<text x="{COL_TOOL[0] + 56}" y="{mid - 3:g}" fill="{ORANGE if key == "kitsune" else CREAM}" font-size="20" '
                    f'font-weight="700">{name}</text>',
                    f'<text x="{COL_TOOL[0] + 56}" y="{mid + 17:g}" fill="{MUTED}" font-size="13">{mode}</text>']
            y = mid - BAR_H / 2
            text_y = y + BAR_H / 2 + 5
            out += [f'<rect x="{COL_PASS[0]}" y="{y:g}" width="64" height="{BAR_H}" rx="10" fill="#173b36" stroke="#46635a"/>',
                    f'<text x="{COL_PASS[0] + 32}" y="{text_y:g}" fill="{CREAM}" font-size="14" font-weight="700" '
                    f'text-anchor="middle">{v["pass"]}/{v["attempts"]}</text>']
            if v2 and v.get('timeouts'):
                out += [f'<rect x="{COL_PASS[0] + 72}" y="{y:g}" width="48" height="{BAR_H}" rx="10" fill="{ALERT}" '
                        f'fill-opacity="0.16" stroke="{ALERT}" stroke-opacity="0.55"/>',
                        f'<text x="{COL_PASS[0] + 96}" y="{text_y:g}" fill="{ALERT}" font-size="12" font-weight="700" '
                        f'text-anchor="middle">{v["timeouts"]} TO</text>']
            w = v['mean_input_tokens'] / input_max * INPUT_SCALE
            out += [f'<rect x="{COL_INPUT[0]}" y="{y:g}" width="{w:.1f}" height="{BAR_H}" rx="4" fill="{color}"/>',
                    f'<text x="{COL_INPUT[0] + w + 8:.1f}" y="{text_y:g}" fill="{CREAM}" font-size="14" font-weight="700">'
                    f'{v["mean_input_tokens"] / 1000:.0f}k</text>']
            w = v['mean_tool_calls'] / calls_max * CALLS_SCALE
            out += [f'<rect x="{COL_CALLS[0]}" y="{y:g}" width="{w:.1f}" height="{BAR_H}" rx="4" fill="{color}"/>',
                    f'<text x="{COL_CALLS[0] + w + 8:.1f}" y="{text_y:g}" fill="{CREAM}" font-size="14" font-weight="700">'
                    f'{v["mean_tool_calls"]:.1f}</text>']
    # Finding and caveats.
    bold, rest, second = spec['finding']
    out += [f'<rect x="{LEFT}" y="{box}" width="{RIGHT - LEFT}" height="64" rx="14" fill="#173c39" fill-opacity="0.55" '
            'stroke="#b8d89d" stroke-opacity="0.6"/>',
            icon('metric-success', LEFT + 18, box + 20, 24, '#b8d89d'),
            f'<text x="{LEFT + 56}" y="{box + 27}" fill="{CREAM}" font-size="15"><tspan font-weight="700">{bold}</tspan>{rest}</text>',
            f'<text x="{LEFT + 56}" y="{box + 49}" fill="#d3ded0" font-size="14">{second}</text>']
    out += [f'<text x="{LEFT}" y="{box + 96 + 22 * i}" fill="#bfd1c3" font-size="14">{t}</text>' for i, t in enumerate(spec['notes'])]
    out += ['</g>', '</svg>']
    return '\n'.join(out) + '\n'


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('out', type=Path)
    p.add_argument('--figure', choices=FIGURES, required=True)
    args = p.parse_args()
    spec = FIGURES[args.figure]
    args.out.write_text(render(load(spec), spec))


if __name__ == '__main__':
    main()
