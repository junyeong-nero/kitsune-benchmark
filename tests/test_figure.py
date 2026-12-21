import importlib.util
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[1]


def load_figure_module():
    spec = importlib.util.spec_from_file_location('figure', ROOT / 'scripts/figure.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FigureAndReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.figure = load_figure_module()

    def test_2026_12_15_and_16_svgs_match_generator_byte_for_byte(self):
        for name in ('2026-12-15-webarena-pro-grouped', '2026-12-16-webarena-pro-grouped'):
            with self.subTest(figure=name):
                fig = self.figure.FIGURES[name]
                rendered = self.figure.render(self.figure.load(fig), fig)
                published = (ROOT / f'docs/assets/{name}.svg').read_text(encoding='utf-8')
                self.assertEqual(rendered, published)
                root = ET.fromstring(published)
                self.assertEqual(root.attrib['width'], str(self.figure.W))

    def test_historical_2026_12_03_and_04_svgs_remain_intact(self):
        for name in ('2026-12-03-webarena-pro-grouped', '2026-12-04-webarena-pro-grouped'):
            with self.subTest(figure=name):
                fig = self.figure.FIGURES[name]
                rendered = self.figure.render(self.figure.load(fig), fig)
                published = (ROOT / f'docs/assets/{name}.svg').read_text(encoding='utf-8')
                self.assertEqual(rendered, published)

    def test_original_csv_pass_input_and_call_numbers_unchanged(self):
        expected = {
            '2026-12-15-webarena-pro-grouped': {
                'kitsune': (10, 18, '215k', '17.0'),
                'chrome-devtools': (9, 18, '1428k', '33.6'),
                'playwright': (9, 18, '1460k', '44.1'),
                'mozilla': (7, 18, '1501k', '62.1'),
                'aside': (8, 17, '294k', '13.9'),
                'egolite': (10, 18, '547k', '17.4'),
            },
            '2026-12-16-webarena-pro-grouped': {
                'kitsune': (10, 18, '222k', '14.8'),
                'chrome-devtools': (10, 18, '975k', '42.7'),
                'playwright': (10, 18, '952k', '37.1'),
                'mozilla': (9, 18, '3417k', '114.6'),
                'aside': (8, 17, '234k', '12.8'),
                'egolite': (9, 18, '325k', '14.2'),
            },
        }
        for name, arms in expected.items():
            with self.subTest(figure=name):
                summaries = self.figure.load(self.figure.FIGURES[name])
                flat = {arm: stats for group in summaries for arm, stats in group.items()}
                self.assertEqual(set(flat), set(arms))
                for arm, (passed, attempts, input_k, calls) in arms.items():
                    stats = flat[arm]
                    self.assertEqual((stats['pass'], stats['attempts']), (passed, attempts))
                    self.assertEqual(f'{stats["mean_input_tokens"] / 1000:.0f}k', input_k)
                    self.assertEqual(f'{stats["mean_tool_calls"]:.1f}', calls)

    def test_opus_figure_classification_and_compliance_caveats(self):
        opus_svg = (ROOT / 'docs/assets/2026-12-16-webarena-pro-grouped.svg').read_text(encoding='utf-8')
        neon_svg = (ROOT / 'docs/assets/2026-12-15-webarena-pro-grouped.svg').read_text(encoding='utf-8')

        self.assertIn('25 tools · mixed (92 code calls)', opus_svg)
        self.assertIn('25 tools · Playwright (0 code)', neon_svg)
        self.assertNotIn('single-action MCP servers 952k–3,417k', opus_svg)
        self.assertIn('92 browser_run_code_unsafe calls', opus_svg)
        self.assertIn('8/18 cells', opus_svg)
        self.assertIn('0 on Neon', opus_svg)
        self.assertIn('cache-inclusive', opus_svg)
        self.assertIn('not billed cost', opus_svg)
        self.assertIn('#190', opus_svg)
        self.assertIn('at least 13 successful page-evaluation calls across 10 cells', opus_svg)
        self.assertIn('raw grades unchanged', opus_svg)

        self.assertIn('cache-inclusive', neon_svg)
        self.assertIn('not billed cost', neon_svg)
        self.assertIn('0 browser_run_code_unsafe calls on Neon', neon_svg)

    def test_reports_and_readme_issue_191_and_190_requirements(self):
        opus_md = ' '.join((ROOT / 'docs/results/2026-12-16-webarena-pro-six-arm-pi-opus.md').read_text(encoding='utf-8').split())
        neon_md = ' '.join((ROOT / 'docs/results/2026-12-15-webarena-pro-six-arm-pi-neon.md').read_text(encoding='utf-8').split())
        readme = ' '.join((ROOT / 'README.md').read_text(encoding='utf-8').split())

        # Unqualified causal claims and inaccurate single-action blanket statements removed.
        self.assertNotIn('The Neon split there came from the model, not the tool.', opus_md)
        self.assertNotIn("so Neon's split there came from the model.", readme)
        self.assertNotIn('single-action MCP servers used **952k–3,417k**', opus_md)
        self.assertNotIn('Single-action MCP servers averaged 37.1–114.6 calls and 952k–3,417k input', readme)

        # Issue #191 facts in Opus report and README.
        for text in (opus_md, readme):
            self.assertIn('browser_run_code_unsafe', text)
            self.assertIn('92 times across 8 of 18 attempts', text)
            self.assertIn('mixed execution', text.lower().replace('-', ' '))
            self.assertIn('not equivalent units of work', text)
            self.assertIn('not itself proof of page evaluation', text)
            self.assertIn('cache-inclusive', text)
            self.assertIn('not billed', text)
            self.assertIn('one repeat per cell does not isolate the model as the sole cause', text)
            self.assertIn('code execution disabled', text)
            self.assertIn('junyeong-nero/kitsune#772', text)

        # Issue #190 compliance annotation in Opus report and README.
        for text in (opus_md, readme):
            self.assertIn('#190', text)
            self.assertIn('tool_execution_start', text)
            self.assertIn('tool_execution_end', text)
            self.assertIn('toolCallId', text)
            self.assertIn('13 successful', text)
            self.assertIn('10 cells', text)
            self.assertIn('wap-151', text)
            self.assertIn('evaluateAll', text)
            self.assertIn('wap-142', text)
            self.assertIn('evaluate_script', text)
            self.assertIn('preserved unchanged', text)
            self.assertIn('rerun or separated', text)

        # Issue #191 facts in Neon report.
        self.assertIn('browser_run_code_unsafe', neon_md)
        self.assertIn('0 times', neon_md)
        self.assertIn('92 times across 8 of 18 attempts', neon_md)
        self.assertIn('cache-inclusive', neon_md)
        self.assertIn('not billed dollar cost', neon_md)
        self.assertIn('not equivalent units of work', neon_md)

    def test_2026_12_21_neon_high_svg_metrics_and_v2_header(self):
        name = '2026-12-21-webarena-pro-grouped'
        fig = self.figure.FIGURES[name]
        rendered = self.figure.render(self.figure.load(fig), fig)
        published = (ROOT / f'docs/assets/{name}.svg').read_text(encoding='utf-8')
        self.assertEqual(rendered, published)
        root = ET.fromstring(published)
        self.assertEqual(root.attrib['width'], str(self.figure.W))

        expected = {
            'kitsune': (10, 18, 0, '415k', '20.4'),
            'chrome-devtools': (9, 18, 1, '2582k', '43.2'),
            'playwright': (8, 18, 2, '2358k', '54.5'),
            'mozilla': (6, 18, 8, '1965k', '71.8'),
            'aside': (8, 17, 0, '674k', '20.8'),
            'egolite': (9, 18, 1, '891k', '20.1'),
        }
        summaries = self.figure.load(fig)
        flat = {arm: stats for group in summaries for arm, stats in group.items()}
        self.assertEqual(set(flat), set(expected))
        for arm, (passed, attempts, timeouts, input_k, calls) in expected.items():
            stats = flat[arm]
            self.assertEqual((stats['pass'], stats['attempts'], stats['timeouts']), (passed, attempts, timeouts))
            self.assertEqual(f'{stats["mean_input_tokens"] / 1000:.0f}k', input_k)
            self.assertEqual(f'{stats["mean_tool_calls"]:.1f}', calls)

        # Intuitive v2 header elements and timeout badges.
        for token in (
            'TASKS PASSED ↑',
            'higher is better · timeouts',
            'MEAN INPUT TOKENS ↓',
            'lower is better · cache-inclusive',
            'MEAN TOOL CALLS ↓',
            'lower is better · per attempt',
            'antigravity-gemini-4-neon:high',
            'main (8f8841e)',
            '0/107 flagged',
            '1 TO',
            '2 TO',
            '8 TO',
        ):
            self.assertIn(token, published)

        # Report and README link to the new figure and report.
        report = (ROOT / 'docs/results/2026-12-21-webarena-pro-six-arm-pi-neon-high.md').read_text(encoding='utf-8')
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        self.assertIn('2026-12-21-webarena-pro-grouped.svg', report)
        self.assertIn('2026-12-21-webarena-pro-grouped.svg', readme)
        self.assertIn('2026-12-21-webarena-pro-six-arm-pi-neon-high.md', readme)


if __name__ == '__main__':
    unittest.main()
