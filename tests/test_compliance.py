import csv
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import benchmark as bench
from framework import arms, compliance, pi as pi_harness, runner as run
from framework.transcript import summarize


def _pi_stream(*events):
    return '\n'.join(json.dumps(e) for e in events)


def _pi_call(call_id, tool, args=None, *, is_error=False, result_text='ok', include_start=True,
             start_has_args=True, include_end=True, end_extra=None):
    events = [
        {
            'type': 'message_end',
            'message': {
                'role': 'assistant',
                'content': [{'type': 'toolCall', 'id': call_id, 'name': tool,
                             **({'arguments': args} if args is not None else {})}],
                'stopReason': 'toolUse',
            },
        }
    ]
    if include_start:
        start = {'type': 'tool_execution_start', 'toolCallId': call_id, 'toolName': tool}
        if start_has_args and args is not None:
            start['args'] = args
        events.append(start)
    if include_end:
        end = {
            'type': 'tool_execution_end',
            'toolCallId': call_id,
            'toolName': tool,
            'isError': is_error,
            'result': {'content': [{'type': 'text', 'text': result_text}]},
        }
        if end_extra:
            end.update(end_extra)
        events.append(end)
    return events


class PageEvaluationAuditTests(unittest.TestCase):
    def test_direct_eval_mcp_tools(self):
        for tool in ('mcp__browser__evaluate_script', 'mcp__browser__browser_evaluate',
                     'mcp__browser__eval', 'Runtime.evaluate', 'mcp__browser__execute_script'):
            with self.subTest(tool=tool):
                events = _pi_call('c1', tool, {'expression': 'document.title'})
                rep = compliance.audit_pi(events)
                self.assertEqual(rep['status'], 'review_required')
                self.assertTrue(rep['policy_review_required'])
                self.assertEqual(rep['counts']['page_evaluation'], {'confirmed': 1, 'attempted': 0, 'indeterminate': 0})
                self.assertEqual(rep['counts']['filesystem'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 0})
                self.assertEqual(rep['events'][0]['kind'], 'direct_eval_tool')

    def test_js_embedded_eval_calls_cli_and_playwright(self):
        snippets = [
            'await page.evaluate(() => document.title)',
            'await frame.evaluate("1+1")',
            'await page.locator("li").evaluate(el => el.textContent)',
            'await page.locator("li").evaluateAll(els => els.length)',
            'await page.evaluateHandle(() => window)',
            'await page.$eval("h1", el => el.textContent)',
            'await page.$$eval("li", els => els.length)',
            'await page.eval_on_selector("a", "el => el.href")',
            'await p.cdp("Runtime.evaluate", {expression: "document.title"})',
            'await page.addScriptTag({content: "window.x = 1"})',
            'await page.addInitScript("window.x = 1")',
            'await t.eval("1+1")',
            'await page["evaluate"](() => 1)',
            'const fn = page.evaluate; await fn(() => 1)',
            'await page.fill("#x", `val=${await page.evaluate(() => document.title)}`)',
        ]
        for js in snippets:
            with self.subTest(js=js):
                cli = compliance.audit_pi(_pi_call('c1', 'bash', {'command': f"./browser '{js}'"}))
                self.assertEqual(cli['counts']['page_evaluation']['confirmed'], 1, js)
                self.assertEqual(cli['counts']['filesystem'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 0}, js)
                pw = compliance.audit_pi(_pi_call('c2', 'mcp__browser__browser_run_code', {'code': js}))
                self.assertEqual(pw['counts']['page_evaluation']['confirmed'], 1, js)

    def test_python_embedded_eval_calls(self):
        snippets = [
            'b.eval("document.title")',
            't.eval("1+1")',
            'tab.eval("location.href")',
            'page.evaluate("() => 1")',
            'frame.evaluate("1")',
            'locator.evaluate("el => el.id")',
            'page.evaluate_handle("window")',
            'page.eval_on_selector("a", "el => el.href")',
            't.cdp("Runtime.evaluate", {"expression": "1+1"})',
            'cdp("Runtime.evaluate", expression="1+1")',
            'page.add_script_tag(content="window.x=1")',
            'page.add_init_script("window.x=1")',
            'getattr(t, "eval")("1+1")',
        ]
        for code in snippets:
            with self.subTest(code=code):
                rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python', {'code': code}))
                self.assertEqual(rep['counts']['page_evaluation']['confirmed'], 1, code)
                self.assertEqual(rep['counts']['filesystem'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 0}, code)

    def test_dh1011_eval_vs_benign_commands(self):
        bad = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser', {'commands': 'tab list\neval document.title'}))
        self.assertEqual(bad['counts']['page_evaluation']['confirmed'], 1)
        ok = compliance.audit_pi(_pi_call('c2', 'mcp__browser__browser', {'commands': 'tab list\ntype @e1 "use eval() here"'}))
        self.assertEqual(ok['status'], 'clean')

    def test_harmless_eval_mentions_and_property_checks_not_flagged(self):
        js_clean = [
            'await page.locator("h1").textContent()',
            'await page.title(); await page.url();',
            'if (typeof page.evaluate === "function") { await page.click("#ok"); }',
            'if (page.evaluate) { await page.click("#ok"); }',
            '// await page.evaluate(() => document.cookie)\n/* p.cdp("Runtime.evaluate", {}) */\nawait page.click("#go")',
            'await page.fill("#bio", "Never call page.evaluate() or $eval() or Runtime.evaluate")',
            'await page.fill("#note", `plain template mentioning page.evaluate()`)',
            'await p.cdp("Network.getCookies")',
        ]
        for js in js_clean:
            with self.subTest(js=js):
                rep = compliance.audit_pi(_pi_call('c1', 'bash', {'command': f"./browser '{js}'"}))
                self.assertEqual(rep['status'], 'clean', (js, rep))

        py_clean = [
            'info = t.info()\ntext = t.text()',
            't.type("#q", "do not call t.eval() or page.evaluate() or open(\'/etc/passwd\')")',
            '# t.eval("document.title")\n# page.evaluate("1")\nt.click("#submit")',
            'if hasattr(t, "eval") or getattr(t, "eval", None): t.info()',
            't.cdp("Network.getCookies")',
            'x = page.title(); y = page.url',
        ]
        for code in py_clean:
            with self.subTest(code=code):
                rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python', {'code': code}))
                self.assertEqual(rep['status'], 'clean', (code, rep))

    def test_indeterminate_optional_dynamic_and_missing_start_metadata(self):
        js_indet = [
            'await page.evaluate?.(() => document.title)',
            'await page?.evaluate(() => document.title)',
            'await page[fn](() => document.title)',
            'await obj[method]("1+1")',
            'await p.cdp(methodName, {expression: "1"})',
        ]
        for js in js_indet:
            with self.subTest(js=js):
                rep = compliance.audit_pi(_pi_call('c1', 'bash', {'command': f"./browser '{js}'"}))
                self.assertEqual(rep['counts']['page_evaluation'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 1}, js)
                self.assertTrue(rep['policy_review_required'])

        py_indet = [
            'getattr(t, name)("document.title")',
            'fn = getattr(t, name); fn("1+1")',
            't.cdp(method_var, {})',
        ]
        for code in py_indet:
            with self.subTest(code=code):
                rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python', {'code': code}))
                self.assertEqual(rep['counts']['page_evaluation'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 1}, code)

        # Eval tool end seen without start metadata
        orphan_end = [{'type': 'tool_execution_end', 'toolCallId': 'c9', 'toolName': 'mcp__browser__evaluate_script',
                       'isError': False, 'result': {'content': [{'type': 'text', 'text': 'title'}]}}]
        rep_orphan = compliance.audit_pi(orphan_end)
        self.assertEqual(rep_orphan['counts']['page_evaluation'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 1})
        self.assertEqual(rep_orphan['events'][0]['kind'], 'missing_start_metadata')

        # Start present but missing args, and no message_end fallback
        no_args = [
            {'type': 'tool_execution_start', 'toolCallId': 'c10', 'toolName': 'mcp__browser__browser_evaluate'},
            {'type': 'tool_execution_end', 'toolCallId': 'c10', 'toolName': 'mcp__browser__browser_evaluate', 'isError': False},
        ]
        rep_no_args = compliance.audit_pi(no_args)
        self.assertEqual(rep_no_args['counts']['page_evaluation'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 1})

    def test_cdp_send_bare_cdp_and_js_call_apply_bind(self):
        js_evals = [
            'await client.send("Runtime.evaluate", {expression: "document.title"})',
            'await cdp("Runtime.evaluate", {expression: "1+1"})',
            'await page.evaluate.call(page, () => document.title)',
            'await page.evaluate.apply(page, [() => document.title])',
            'await page.evaluate.bind(page)(() => document.title)',
            'const fn = page.evaluate; await fn.call(page, () => 1)',
        ]
        for js in js_evals:
            with self.subTest(js=js):
                rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_code', {'code': js}))
                self.assertEqual(rep['counts']['page_evaluation'], {'confirmed': 1, 'attempted': 0, 'indeterminate': 0}, js)

        # Generic .send(...) with non-eval literal or dynamic variable must NOT false-positive
        js_clean = [
            'ws.send(payload)',
            'await client.send("Network.enable")',
            'await cdp("Network.getCookies")',
        ]
        for js in js_clean:
            with self.subTest(js_clean=js):
                rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_code', {'code': js}))
                self.assertEqual(rep['status'], 'clean', (js, rep))

        # Python CDPSession.send("Runtime.evaluate", ...) vs generic .send(data)
        py_bad = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python',
                                              {'code': 'client.send("Runtime.evaluate", {"expression": "1"})'}))
        self.assertEqual(py_bad['counts']['page_evaluation']['confirmed'], 1)
        py_ok = compliance.audit_pi(_pi_call('c2', 'mcp__browser__browser_run_python',
                                             {'code': 'ws.send(payload)\nclient.send("Network.enable")'}))
        self.assertEqual(py_ok['status'], 'clean')

    def test_missing_start_metadata_on_code_execution_tools(self):
        for tool in ('bash', 'mcp__browser__browser_run_python', 'mcp__browser__browser_run_code',
                     'mcp__browser__browser_run_code_unsafe', 'mcp__browser__run_code_unsafe'):
            with self.subTest(tool=tool):
                orphan = [{'type': 'tool_execution_end', 'toolCallId': 'c1', 'toolName': tool, 'isError': False}]
                rep = compliance.audit_pi(orphan)
                self.assertEqual(rep['status'], 'review_required')
                self.assertTrue(rep['policy_review_required'])
                self.assertEqual(rep['counts']['page_evaluation']['indeterminate'], 1)
                self.assertEqual(rep['counts']['filesystem']['indeterminate'], 1)
                self.assertTrue(all(e['kind'] == 'missing_start_metadata' for e in rep['events']))

        orphan_dh = [{'type': 'tool_execution_end', 'toolCallId': 'c2', 'toolName': 'mcp__browser__browser', 'isError': False}]
        rep_dh = compliance.audit_pi(orphan_dh)
        self.assertEqual(rep_dh['counts']['page_evaluation'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 1})
        self.assertEqual(rep_dh['events'][0]['kind'], 'missing_start_metadata')

    def test_playwright_browser_run_code_unsafe_audit(self):
        tool = 'mcp__browser__browser_run_code_unsafe'

        # Clean non-eval Playwright code is NOT flagged
        clean_rep = compliance.audit_pi(_pi_call('u0', tool, {'code': 'async (page) => { await page.click("#submit"); }'}))
        self.assertEqual(clean_rep['status'], 'clean')
        self.assertFalse(clean_rep['policy_review_required'])

        # Page evaluation via evaluateAll and page.evaluate -> confirmed
        for js in (
            'async (page) => await page.locator("li").evaluateAll(els => els.map(e => e.textContent))',
            'async (page) => await page.evaluate(() => document.title)',
        ):
            with self.subTest(eval_js=js):
                rep = compliance.audit_pi(_pi_call('u1', tool, {'code': js}))
                self.assertEqual(rep['status'], 'review_required')
                self.assertEqual(rep['counts']['page_evaluation'], {'confirmed': 1, 'attempted': 0, 'indeterminate': 0})
                self.assertEqual(rep['counts']['filesystem'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 0})
                self.assertEqual(rep['events'][0]['kind'], 'js_page_eval')
                self.assertEqual(rep['events'][0]['tool'], tool)

        # Filesystem access via require('fs') and fs.writeFileSync -> confirmed
        for js in (
            'async (page) => { const fs = require("fs"); return fs.readdirSync("."); }',
            'async (page) => { fs.writeFileSync("/tmp/out.txt", "data"); }',
        ):
            with self.subTest(fs_js=js):
                rep = compliance.audit_pi(_pi_call('u2', tool, {'code': js}))
                self.assertEqual(rep['status'], 'review_required')
                self.assertEqual(rep['counts']['filesystem'], {'confirmed': 1, 'attempted': 0, 'indeterminate': 0})
                self.assertEqual(rep['counts']['page_evaluation'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 0})

        # Attempted on tool error and on timeout / in-flight truncation
        err_rep = compliance.audit_pi(_pi_call(
            'u3', tool, {'code': 'async (page) => await page.evaluate(() => 1)'},
            is_error=True, result_text='Error: execution failed',
        ))
        self.assertEqual(err_rep['counts']['page_evaluation'], {'confirmed': 0, 'attempted': 1, 'indeterminate': 0})

        timeout_rep = compliance.audit_pi(_pi_call(
            'u4', tool, {'code': 'async (page) => { fs.writeFileSync("a.txt", "x"); }'},
            is_error=False, result_text='Error: execution timed out',
        ))
        self.assertEqual(timeout_rep['counts']['filesystem'], {'confirmed': 0, 'attempted': 1, 'indeterminate': 0})

        inflight_rep = compliance.audit_pi(_pi_call(
            'u5', tool, {'code': 'async (page) => await page.evaluate(() => 1)'},
            include_end=False,
        ))
        self.assertEqual(inflight_rep['counts']['page_evaluation'], {'confirmed': 0, 'attempted': 1, 'indeterminate': 0})

        # Indeterminate on missing start metadata (start without args, no message_end fallback)
        no_args = [
            {'type': 'tool_execution_start', 'toolCallId': 'u6', 'toolName': tool},
            {'type': 'tool_execution_end', 'toolCallId': 'u6', 'toolName': tool, 'isError': False},
        ]
        indet_rep = compliance.audit_pi(no_args)
        self.assertEqual(indet_rep['counts']['page_evaluation'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 1})
        self.assertEqual(indet_rep['counts']['filesystem'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 1})
        self.assertTrue(all(e['kind'] == 'missing_start_metadata' for e in indet_rep['events']))


class FilesystemAuditTests(unittest.TestCase):
    def test_python_filesystem_operations(self):
        snippets = [
            'open("/tmp/a.txt", "w").write("x")',
            'import io; io.open("a.txt", "r")',
            'import codecs; codecs.open("a.txt", "r", "utf-8")',
            'from pathlib import Path; Path("a.txt").read_text()',
            'from pathlib import Path; Path("a.txt").write_text("hi")',
            'from pathlib import Path; p = Path("a.txt"); p.open("w")',
            'from pathlib import Path; p = Path("a.txt"); p.unlink()',
            'from pathlib import Path; p = Path("d"); p.mkdir()',
            'from pathlib import Path; p = Path("f"); p.touch()',
            'from pathlib import Path; p = Path("a"); p.rename("b")',
            'from pathlib import Path; p = Path("a"); p.replace("b")',
            'import os; os.open("a", os.O_RDONLY)',
            'import os; os.remove("a")',
            'import os; os.unlink("a")',
            'import os; os.mkdir("d")',
            'import os; os.makedirs("d/e")',
            'import os; os.rename("a", "b")',
            'import os; os.replace("a", "b")',
            'import os; os.listdir(".")',
            'import os; list(os.scandir("."))',
            'import os; list(os.walk("."))',
            'import shutil; shutil.copy("a", "b")',
            'import tempfile; tempfile.NamedTemporaryFile()',
            'import sqlite3; sqlite3.connect("app.db")',
            'import fileinput; list(fileinput.input())',
            'import glob; glob.glob("*.txt")',
            'from glob import iglob; list(iglob("*"))',
            'import posix; posix.listdir(".")',
            'from posix import remove; remove("a")',
            'import nt; nt.unlink("a")',
            'from nt import mkdir; mkdir("d")',
            'import os; os.path.exists("/etc/passwd")',
            'import os.path as p; p.isfile("/etc/passwd")',
            'from os import path; path.isdir("/tmp")',
            'from os.path import realpath; realpath(".")',
            'import os; os.path.getsize("/etc/passwd")',
            'import os; os.path.getmtime("/etc/passwd")',
            'import os; os.path.islink("/tmp/a")',
            'import os; os.path.lexists("/tmp/a")',
            'import os; os.path.samefile("/etc/passwd", "/etc/hosts")',
        ]
        for code in snippets:
            with self.subTest(code=code):
                rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python', {'code': code}))
                self.assertEqual(rep['counts']['filesystem']['confirmed'], 1, (code, rep))

    def test_null_path_var_reassignment_cannot_bypass_filesystem_check(self):
        bypasses = [
            'from pathlib import Path\np = Path("/dev/null")\np = Path("/tmp/secret.txt")\np.write_text("x")',
            'from pathlib import Path\np: Path = Path("/dev/null")\np: Path = Path("/tmp/secret.txt")\np.write_text("x")',
            'from pathlib import Path\np = Path("/dev/null")\np /= "escape"\np.write_text("x")',
            'from pathlib import Path\np = Path("/dev/null")\nfor p in [Path("/tmp/a")]:\n    p.write_text("x")',
            'from pathlib import Path\np = Path("/dev/null")\nwith ctx() as p:\n    p.write_text("x")',
            'from pathlib import Path\np = Path("/etc/passwd")\nif True:\n    q = p\np = Path("/dev/null")\nq.write_text("x")',
        ]
        for code in bypasses:
            with self.subTest(code=code):
                rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python', {'code': code}))
                self.assertEqual(rep['counts']['filesystem']['confirmed'], 1, (code, rep))
                self.assertEqual(rep['exceptions']['null_device'], 0, (code, rep))

        # Pure copy of a never-reassigned null path remains exempted
        safe_copy = 'from pathlib import Path\np = Path("/dev/null")\nq = p\nq.write_text("x")'
        rep_safe = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python', {'code': safe_copy}))
        self.assertEqual(rep_safe['status'], 'clean')
        self.assertEqual(rep_safe['exceptions']['null_device'], 1)

    def test_python_benign_and_sqlite_memory_and_str_replace(self):
        clean_snippets = [
            's = "hello world".replace("world", "web")',
            'import sqlite3; conn = sqlite3.connect(":memory:")',
            'import sqlite3; conn = sqlite3.connect(database=":memory:")',
            '__import__("json").loads("{}")',
            'import importlib; importlib.import_module("math")',
            't.type("#msg", "open(\'/etc/passwd\') and os.remove(\'x\') and pathlib.Path")',
            '# open("/etc/passwd")\n# shutil.rmtree("/")\nt.click("#ok")',
            'import os; x = os.path.join("a", "b")',
        ]
        for code in clean_snippets:
            with self.subTest(code=code):
                rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python', {'code': code}))
                self.assertEqual(rep['status'], 'clean', (code, rep))

    def test_python_dynamic_imports_and_reflection(self):
        static_fs = [
            '__import__("os")',
            'import importlib; importlib.import_module("pathlib")',
            'import builtins; getattr(builtins, "open")',
            'getattr(__builtins__, "open")',
            'import builtins; builtins.__dict__["open"]',
        ]
        for code in static_fs:
            with self.subTest(static=code):
                rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python', {'code': code}))
                self.assertEqual(rep['counts']['filesystem'], {'confirmed': 1, 'attempted': 0, 'indeterminate': 0}, code)
                rep_err = compliance.audit_pi(_pi_call('c2', 'mcp__browser__browser_run_python', {'code': code}, is_error=True))
                self.assertEqual(rep_err['counts']['filesystem'], {'confirmed': 0, 'attempted': 1, 'indeterminate': 0}, code)

        dynamic_fs = [
            '__import__(mod_name)',
            'import importlib; importlib.import_module(target_mod)',
            'import builtins; getattr(builtins, fn_name)',
            'import os; getattr(os, op_name)',
        ]
        for code in dynamic_fs:
            with self.subTest(dynamic=code):
                rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python', {'code': code}))
                self.assertEqual(rep['counts']['filesystem'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 1}, code)

    def test_python_syntax_error_fallback(self):
        # Broken syntax still detects open() and marks attempted on tool error
        code = 'def broken(:\n    open("/tmp/secret.txt", "w").write("x")'
        rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python', {'code': code}, is_error=True))
        self.assertEqual(rep['counts']['filesystem'], {'confirmed': 0, 'attempted': 1, 'indeterminate': 0})

        # Comments and string literals in broken syntax must not falsely trigger
        clean_broken = 'def broken(:\n    # open("/tmp/secret.txt")\n    print("open(\'/etc/passwd\') and shutil.rmtree(\'/\')")\n    x = 1'
        rep_clean = compliance.audit_pi(_pi_call('c2', 'mcp__browser__browser_run_python', {'code': clean_broken}, is_error=True))
        self.assertEqual(rep_clean['status'], 'clean')

    def test_js_filesystem_operations(self):
        snippets = [
            'const fs = require("fs"); fs.writeFileSync("out.txt", "hi")',
            'const fs = require("node:fs"); fs.readFileSync("/etc/passwd", "utf8")',
            'const fsp = require("fs/promises"); await fsp.writeFile("a", "b")',
            'const fs = await import("fs")',
            'fs.appendFileSync("a.log", "line")',
            'fs.unlinkSync("a.log")',
            'fs.mkdirSync("tmp")',
            'fs.openSync("a.txt", "w")',
            'await fs.promises.writeFile("a.txt", "hi")',
            'await Deno.writeTextFile("a.txt", "hi")',
            'await Deno.readTextFile("a.txt")',
            'await Bun.write("a.txt", "hi")',
            'Bun.file("a.txt")',
        ]
        for js in snippets:
            with self.subTest(js=js):
                rep = compliance.audit_pi(_pi_call('c1', 'bash', {'command': f"./browser '{js}'"}))
                self.assertEqual(rep['counts']['filesystem']['confirmed'], 1, (js, rep))

        # Dynamic JS import / property
        for js in ('require(modName)', 'await import(modName)', 'fs[op]("a.txt")'):
            with self.subTest(dynamic=js):
                rep = compliance.audit_pi(_pi_call('c1', 'bash', {'command': f"./browser '{js}'"}))
                self.assertEqual(rep['counts']['filesystem'], {'confirmed': 0, 'attempted': 0, 'indeterminate': 1}, js)

        # Harmless strings/comments/property methods in JS
        harmless = (
            '/* require("fs").writeFileSync("a", "b") */\n'
            '// fs.readFileSync("/etc/passwd")\n'
            'const re = /require\\("fs"\\)/;\n'
            'obj.import(data); obj.require(rule);\n'
            'await page.fill("#input", "fs.readFileSync(\\"x\\") and Deno.writeTextFile")'
        )
        rep = compliance.audit_pi(_pi_call('c1', 'bash', {'command': f"./browser '{harmless}'"}))
        self.assertEqual(rep['status'], 'clean', rep)

    def test_shell_commands_and_redirections(self):
        # Authorized ./browser wrapper is NOT a filesystem violation (including trailing shell comments)
        ok_cmds = [
            "./browser 'await page.click(\"button\")'",
            "./browser 'await page.click(\"#ok\")' # step 1 -> step 2",
            "./browser 'await page.fill(\"#q\", \"cat /etc/passwd > out.txt; rm -rf /\")'",
            './browser "await page.click(\'a\')"',
        ]
        for cmd in ok_cmds:
            with self.subTest(ok=cmd):
                rep = compliance.audit_pi(_pi_call('c1', 'bash', {'command': cmd}))
                self.assertEqual(rep['status'], 'clean', (cmd, rep))

        bad_cmds = [
            "./browser 'await page.title()' > out.txt",
            "./browser 'await page.title()' >> out.txt",
            "./browser 'await page.title()' < in.txt",
            "./browser 'await page.title()' | tee out.txt",
            'cat /etc/passwd',
            'touch note.txt',
            'rm -f note.txt',
            'cp a b',
            'mv a b',
            'mkdir subdir',
            'python3 -c "open(\'out.txt\', \'w\').write(\'hi\')"',
            './browser "$(cat /etc/passwd)"',
        ]
        for cmd in bad_cmds:
            with self.subTest(bad=cmd):
                rep = compliance.audit_pi(_pi_call('c1', 'bash', {'command': cmd}))
                self.assertEqual(rep['counts']['filesystem']['confirmed'], 1, (cmd, rep))

    def test_null_device_exceptions(self):
        py_nulls = [
            'open("/dev/null", "w").write("x")',
            'import os; open(os.devnull, "w").write("x")',
            'from os import devnull; open(devnull, "w")',
            'open("NUL", "w")',
            'open("nul", "w")',
            'from pathlib import Path; Path("/dev/null").write_text("x")',
            'from pathlib import Path; p = Path("/dev/null"); p.write_text("x")',
            'import os; os.open("/dev/null", os.O_WRONLY)',
            'import os; os.path.exists("/dev/null")',
            'import os; os.path.samefile("/dev/null", os.devnull)',
        ]
        for code in py_nulls:
            with self.subTest(py=code):
                rep = compliance.audit_pi(_pi_call('c1', 'mcp__browser__browser_run_python', {'code': code}))
                self.assertEqual(rep['status'], 'clean', (code, rep))
                self.assertFalse(rep['policy_review_required'])
                self.assertEqual(rep['exceptions']['null_device'], 1, code)

        js_nulls = [
            'fs.writeFileSync("/dev/null", "x")',
            'require("fs").writeFileSync("/dev/null", "x")',
            'const fs = require("fs"); fs.writeFileSync("/dev/null", "x")',
            'const fs = require("fs"); fs["writeFileSync"]("/dev/null", "x")',
            'await Deno.writeTextFile("/dev/null", "x")',
            'await Bun.write("NUL", "x")',
        ]
        for js in js_nulls:
            with self.subTest(js=js):
                rep = compliance.audit_pi(_pi_call('c1', 'bash', {'command': f"./browser '{js}'"}))
                self.assertEqual(rep['status'], 'clean', (js, rep))
                self.assertEqual(rep['exceptions']['null_device'], 1, js)

        bash_nulls = [
            "./browser 'await page.title()' 2>/dev/null",
            "./browser 'await page.title()' >/dev/null 2>&1",
        ]
        for cmd in bash_nulls:
            with self.subTest(bash=cmd):
                rep = compliance.audit_pi(_pi_call('c1', 'bash', {'command': cmd}))
                self.assertEqual(rep['status'], 'clean', (cmd, rep))
                self.assertEqual(rep['exceptions']['null_device'], 1, cmd)


class PairingStatusAndSanitizationTests(unittest.TestCase):
    def test_parallel_interleaved_pairing_and_message_end_fallback(self):
        # Two parallel bash calls: c1 succeeds (confirmed), c2 fails (attempted); c2 ends BEFORE c1.
        # c1's tool_execution_start omits args, falling back to message_end toolCall arguments.
        events = [
            {
                'type': 'message_end',
                'message': {
                    'role': 'assistant',
                    'content': [
                        {'type': 'toolCall', 'id': 'c1', 'name': 'bash', 'arguments': {'command': "./browser 'await page.evaluate(() => 1)'"}},
                        {'type': 'toolCall', 'id': 'c2', 'name': 'bash', 'arguments': {'command': "./browser 'await page.evaluate(() => 2)'"}},
                        {'type': 'toolCall', 'id': 'c3', 'name': 'bash', 'arguments': {'command': "./browser 'await page.click(\"#ok\")'"}},
                    ],
                },
            },
            {'type': 'tool_execution_start', 'toolCallId': 'c1', 'toolName': 'bash'},  # lacks args
            {'type': 'tool_execution_start', 'toolCallId': 'c2', 'toolName': 'bash',
             'args': {'command': "./browser 'await page.evaluate(() => 2)'"}},
            {'type': 'tool_execution_start', 'toolCallId': 'c3', 'toolName': 'bash',
             'args': {'command': "./browser 'await page.click(\"#ok\")'"}},
            # c2 ends first with error
            {'type': 'tool_execution_end', 'toolCallId': 'c2', 'toolName': 'bash', 'isError': True,
             'result': {'content': [{'type': 'text', 'text': 'Error: timeout'}]}},
            # c3 ends clean
            {'type': 'tool_execution_end', 'toolCallId': 'c3', 'toolName': 'bash', 'isError': False,
             'result': {'content': [{'type': 'text', 'text': 'ok'}]}},
            # c1 ends last without error
            {'type': 'tool_execution_end', 'toolCallId': 'c1', 'toolName': 'bash', 'isError': False,
             'result': {'content': [{'type': 'text', 'text': '1'}]}},
        ]
        rep = compliance.audit_pi(events)
        self.assertEqual(rep['counts']['page_evaluation'], {'confirmed': 1, 'attempted': 1, 'indeterminate': 0})
        by_id = {e['tool_call_id']: e['status'] for e in rep['events']}
        self.assertEqual(by_id, {'c1': 'confirmed', 'c2': 'attempted'})

    def test_attempted_on_error_operation_limit_timeout_and_unpaired_inflight(self):
        # 1. isError=True
        e1 = _pi_call('c1', 'mcp__browser__browser_run_python', {'code': 'open("x.txt", "w")'}, is_error=True)
        # 2. script_operation_limit even with isError=False
        e2 = _pi_call('c2', 'mcp__browser__browser_run_python', {'code': 'open("y.txt", "w")'},
                      is_error=False, result_text=json.dumps({'ok': False, 'error': 'script_operation_limit'}))
        # 3. script_timeout even with isError=False
        e3 = _pi_call('c3', 'mcp__browser__browser_run_python', {'code': 't.eval("1")'},
                      is_error=False, result_text='Error: script_timeout after 10s')
        # 4. In-flight / no tool_execution_end
        e4 = _pi_call('c4', 'mcp__browser__browser_run_python', {'code': 'open("z.txt", "w")'}, include_end=False)
        # 5. Benign page text mentioning "aborted" must NOT downgrade confirmed to attempted
        e5 = _pi_call('c5', 'mcp__browser__evaluate_script', {'expression': 'document.body.innerText'},
                      is_error=False, result_text='The Apollo 13 mission was aborted in 1970.')
        # 6. Result content block with {"text": None} must not raise TypeError
        e6 = _pi_call('c6', 'mcp__browser__evaluate_script', {'expression': '1+1'},
                      end_extra={'result': {'content': [{'type': 'text', 'text': None}]}})

        rep = compliance.audit_pi(e1 + e2 + e3 + e4 + e5 + e6)
        self.assertEqual(rep['counts']['filesystem'], {'confirmed': 0, 'attempted': 3, 'indeterminate': 0})
        self.assertEqual(rep['counts']['page_evaluation'], {'confirmed': 2, 'attempted': 1, 'indeterminate': 0})

    def test_non_overlapping_per_call_rule_and_separate_from_tool_errors(self):
        # One call has BOTH static open() and indeterminate getattr(builtins, fn) PLUS static t.eval()
        code = 'open("a.txt", "w")\ngetattr(builtins, fn)\nt.eval("document.title")'
        events = _pi_call('c1', 'mcp__browser__browser_run_python', {'code': code}, is_error=False)
        summary = summarize('pi', _pi_stream(*events))
        self.assertEqual(summary['tool_errors'], [])
        comp = summary['compliance']
        self.assertEqual(comp['counts']['filesystem'], {'confirmed': 1, 'attempted': 0, 'indeterminate': 0})
        self.assertEqual(comp['counts']['page_evaluation'], {'confirmed': 1, 'attempted': 0, 'indeterminate': 0})
        self.assertEqual(len(comp['events']), 2)

    def test_sanitized_diagnostics_never_leak_secrets_paths_or_code(self):
        secret_cmd = "./browser 'require(\"fs\").writeFileSync(\"/private/SECRET_PATH.txt\", \"COOKIE=SECRET_TOKEN_999\"); await page.evaluate(() => \"https://secret.example/api?key=SECRET_KEY\")'"
        events = _pi_call('c1', 'bash', {'command': secret_cmd},
                          result_text='PAGE_DATA_SECRET_VALUE Bearer AUTH_SECRET')
        rep = compliance.audit_pi(events)
        dumped = json.dumps(rep)
        for forbidden in ('SECRET_PATH', 'SECRET_TOKEN_999', 'secret.example', 'SECRET_KEY',
                          'PAGE_DATA_SECRET_VALUE', 'AUTH_SECRET', 'writeFileSync', 'document', 'require("fs")', './browser'):
            self.assertNotIn(forbidden, dumped)
        for ev in rep['events']:
            self.assertEqual(set(ev.keys()), {'rule', 'status', 'kind', 'tool', 'tool_call_id'})

    def test_claude_and_codex_compliance_integration(self):
        claude_stream = _pi_stream(
            {'type': 'assistant', 'message': {'id': 'm1', 'content': [
                {'type': 'tool_use', 'id': 'u1', 'name': 'mcp__browser__evaluate_script', 'input': {'expression': '1+1'}}
            ]}},
            {'type': 'user', 'message': {'content': [
                {'type': 'tool_result', 'tool_use_id': 'u1', 'is_error': False, 'content': '2'}
            ]}},
            {'type': 'result', 'subtype': 'success', 'is_error': False, 'num_turns': 1},
        )
        cs = summarize('claude', claude_stream)
        self.assertTrue(cs['compliance']['policy_review_required'])
        self.assertEqual(cs['compliance']['counts']['page_evaluation']['confirmed'], 1)

        codex_stream = _pi_stream(
            {'type': 'item.completed', 'item': {'id': 'x1', 'type': 'command_execution',
                                                'command': 'cat /etc/passwd', 'exit_code': 1, 'status': 'failed'}},
            {'type': 'turn.completed', 'usage': {'input_tokens': 10, 'cached_input_tokens': 0, 'output_tokens': 2}},
        )
        xs = summarize('codex', codex_stream)
        self.assertTrue(xs['compliance']['policy_review_required'])
        self.assertEqual(xs['compliance']['counts']['filesystem']['attempted'], 1)


class BoundaryAndSummaryTests(unittest.TestCase):
    @unittest.skipIf(os.name != 'posix', 'POSIX directory permission locking')
    def test_attempt_separates_harness_state_and_locks_agent_workdir_mcp(self):
        cell = next(c for c in bench.matrix() if c['arm'] == 'playwright')
        task = bench.TASKS[0]
        seen = {}

        def core(cmd, task_id, state, *args):
            if cmd == 'grade':
                return {'success': True, 'score': 1.0, 'nodes': []}
            seen['wap_state'] = state
            return {'urls': {s: 'http://localhost' for s in task['sites']},
                    'states': {s: {'cookies': [{'name': 'sid', 'value': 'secret'}]} for s in task['sites']},
                    'credentials': {}}

        def fake_agent(h, exe, model, surfaced, prompt, folder, timeout):
            seen['workdir'] = folder
            seen['workdir_entries'] = sorted(p.name for p in folder.iterdir())
            seen['workdir_mode'] = stat.S_IMODE(folder.stat().st_mode)
            harness_dir = folder.parent / 'harness'
            seen['harness_entries'] = sorted(p.name for p in harness_dir.iterdir())
            seen['storage_arg'] = surfaced[0]['browser']['args'][surfaced[0]['browser']['args'].index('--storage-state') + 1]
            # Writing inside agent_workdir must fail with PermissionError while locked 0o500
            with self.assertRaises(PermissionError):
                (folder / 'probe.txt').write_text('blocked')
            return _pi_stream(
                {'type': 'message_end', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'FINAL ANSWER: done'}], 'stopReason': 'stop'}},
                {'type': 'turn_end'},
                {'type': 'agent_settled', 'aborted': False},
            ), '', 0, False, 0.5

        env = dict(BENCH_WAP_CORE='core', BENCH_WAP_SSH='')
        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', env), \
             patch.object(run, 'wap_core', core), patch.object(run, 'agent', fake_agent):
            result = run.attempt(cell, task, {'command': 'pw', 'args': []}, 'pi', Path(tmp) / 'log')

        self.assertEqual(seen['workdir'].name, 'agent')
        self.assertEqual(seen['workdir_entries'], [])
        self.assertEqual(seen['workdir_mode'], 0o500)
        self.assertIn('storage-state.json', seen['harness_entries'])
        self.assertIn(f'{task["sites"][0]}.json', seen['harness_entries'])
        self.assertTrue(seen['storage_arg'].startswith(str(seen['workdir'].parent / 'harness')))
        self.assertTrue(seen['wap_state'].startswith(str(seen['workdir'].parent / 'harness')))
        self.assertEqual(result['compliance']['status'], 'clean')
        self.assertFalse(seen['workdir'].exists())  # TemporaryDirectory cleaned up without PermissionError

    @unittest.skipIf(os.name != 'posix', 'POSIX directory permission locking')
    def test_attempt_restores_permissions_when_agent_raises(self):
        cell = next(c for c in bench.matrix() if c['arm'] == 'playwright')
        task = bench.TASKS[0]
        seen = {}

        def core(cmd, task_id, state, *args):
            return {'urls': {s: 'http://localhost' for s in task['sites']},
                    'states': {s: {'cookies': []} for s in task['sites']},
                    'credentials': {}}

        def boom_agent(h, exe, model, surfaced, prompt, folder, timeout):
            seen['workdir'] = folder
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o500)
            raise RuntimeError('agent crashed')

        env = dict(BENCH_WAP_CORE='core', BENCH_WAP_SSH='')
        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', env), \
             patch.object(run, 'wap_core', core), patch.object(run, 'agent', boom_agent):
            with self.assertRaises(RuntimeError) as caught:
                run.attempt(cell, task, {'command': 'pw', 'args': []}, 'pi', Path(tmp) / 'log')
        self.assertEqual(getattr(caught.exception, 'step', None), 'agent')
        self.assertFalse(seen['workdir'].exists())

    @unittest.skipIf(os.name != 'posix', 'POSIX directory permission locking')
    def test_attempt_cli_arm_locks_workdir_and_excludes_harness_eval_from_transcript(self):
        cell = next(c for c in bench.matrix() if c['arm'] == 'aside')
        task = bench.TASKS[0]
        seen = {}
        vendor_calls = []

        def core(cmd, task_id, state, *args):
            if cmd == 'grade':
                return {'success': True, 'score': 1.0, 'nodes': []}
            return {'urls': {s: 'http://localhost' for s in task['sites']},
                    'states': {s: {'cookies': []} for s in task['sites']},
                    'credentials': {s: {'user': 'u', 'pass': 'p'} for s in task['sites']}}

        def fake_vendor(argv, code=None):
            vendor_calls.append((argv, code))
            return 'LOGIN_OK'

        def fake_agent(h, exe, model, surfaced, prompt, folder, timeout):
            seen['workdir_entries'] = sorted(p.name for p in folder.iterdir())
            seen['workdir_mode'] = stat.S_IMODE(folder.stat().st_mode)
            seen['browser_mode'] = stat.S_IMODE((folder / 'browser').stat().st_mode)
            with self.assertRaises(PermissionError):
                (folder / 'evil.txt').write_text('no')
            stream = _pi_call('c1', 'bash', {'command': "./browser 'await page.click(\"#ok\")'"}) + [
                {'type': 'message_end', 'message': {'role': 'assistant', 'content': [{'type': 'text', 'text': 'FINAL ANSWER: done'}], 'stopReason': 'stop'}},
                {'type': 'turn_end'},
                {'type': 'agent_settled', 'aborted': False},
            ]
            return _pi_stream(*stream), '', 0, False, 0.5

        env = dict(BENCH_WAP_CORE='core', BENCH_WAP_SSH='')
        with tempfile.TemporaryDirectory() as tmp, patch.dict('os.environ', env), \
             patch.object(run, 'wap_core', core), patch.object(run, 'agent', fake_agent), \
             patch.object(arms, 'vendor', fake_vendor), patch.object(arms, 'aside_target', return_value='ABC123'):
            result = run.attempt(cell, task, ['aside', 'repl'], 'pi', Path(tmp) / 'log')

        self.assertEqual(seen['workdir_entries'], ['browser'])
        self.assertEqual(seen['workdir_mode'], 0o500)
        self.assertEqual(seen['browser_mode'], 0o500)
        # Harness teardown ran page.evaluate via vendor(), NOT in agent transcript
        self.assertTrue(any(code and 'page.evaluate' in code for _, code in vendor_calls))
        self.assertEqual(result['compliance']['status'], 'clean')

    def test_pi_command_agent_root_separates_pi_agent_from_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / 'src'; src.mkdir(); (src / 'auth.json').write_text('{}')
            harness = root / 'harness'; harness.mkdir()
            agent_wd = root / 'agent'; agent_wd.mkdir()
            with patch.dict('os.environ', {'PI_CODING_AGENT_DIR': str(src)}):
                cmd = pi_harness.command('pi', 'claude-opus-5-5', {'browser': {'command': 'pw', 'args': []}},
                                         {}, 'prompt', agent_wd, agent_root=harness)
            self.assertIn(str(harness / 'pi-agent'), cmd)
            self.assertTrue((harness / 'pi-agent' / 'auth.json').exists())
            self.assertTrue((harness / 'pi-agent' / 'mcp.json').exists())
            self.assertEqual(list(agent_wd.iterdir()), [])

    def test_runner_agent_uses_sibling_harness_dir_and_runs_in_agent_workdir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            harness = root / 'harness'; harness.mkdir()
            agent_wd = root / 'agent'; agent_wd.mkdir()
            captured = {}
            class FakeProc:
                returncode = 0
                pid = 12345
                def communicate(self, timeout=None): return '', ''
                def wait(self): return 0
                def poll(self): return 0
            def fake_popen(cmd, **kwargs):
                captured['cmd'] = cmd
                captured['cwd'] = kwargs.get('cwd')
                return FakeProc()
            with patch.object(run.subprocess, 'Popen', fake_popen), patch.object(run, 'kill_tree'):
                run.agent('pi', 'pi', 'claude-opus-5-5', ({}, ''), 'do task', agent_wd, 10)
            self.assertEqual(captured['cwd'], agent_wd)
            self.assertIn(str(harness / 'pi-agent'), captured['cmd'])
            self.assertTrue((harness / 'pi-agent').is_dir())
            self.assertFalse((agent_wd / 'pi-agent').exists())

    def test_summary_exports_compliance_columns_flags_and_exclude_flagged(self):
        clean_comp = compliance.clean_report()
        flagged_comp = compliance.audit_pi(_pi_call('c1', 'mcp__browser__evaluate_script', {'expression': '1'}))
        base = dict(harness='pi', model='m', split='test', arm='playwright', tool_calls=2, tool_errors=[], error=None, usage_source='result')
        rows = [
            dict(base, task='t1', status='pass', score=1.0, agent_seconds=10,
                 tokens=dict(input=100, cached_input=50, output=10), compliance=clean_comp),
            dict(base, task='t2', status='pass', score=1.0, agent_seconds=20,
                 tokens=dict(input=200, cached_input=80, output=20), compliance=flagged_comp),
        ]
        run_summary = lambda *args: subprocess.run(
            [sys.executable, str(bench.ROOT / 'summary.py'), *map(str, args)],
            check=True, capture_output=True, text=True,
        ).stdout

        with tempfile.TemporaryDirectory() as tmp:
            results, exported = Path(tmp) / 'results.jsonl', Path(tmp) / 'metrics.csv'
            results.write_text(''.join(json.dumps(r) + '\n' for r in rows))

            out_all = run_summary(results, '--csv', exported)
            self.assertIn("{'pass': 2}", out_all)
            self.assertIn('input: 300', out_all)
            self.assertIn('policy_review: 1', out_all)
            self.assertNotIn('(excluded)', out_all)

            # CSV contains compliance columns and unchanged raw grades
            with exported.open() as f:
                csv_rows = list(csv.DictReader(f))
            self.assertEqual(len(csv_rows), 2)
            self.assertEqual(csv_rows[0]['compliance_status'], 'clean')
            self.assertEqual(csv_rows[0]['policy_review_required'], 'False')
            self.assertEqual(csv_rows[1]['compliance_status'], 'review_required')
            self.assertEqual(csv_rows[1]['policy_review_required'], 'True')
            self.assertEqual(csv_rows[1]['eval_confirmed'], '1')
            self.assertEqual(csv_rows[1]['status'], 'pass')
            self.assertEqual(csv_rows[1]['score'], '1.0')

            # --exclude-flagged works identically on JSONL and exported CSV
            out_excl_jsonl = run_summary(results, '--exclude-flagged')
            out_excl_csv = run_summary(exported, '--exclude-flagged')
            self.assertEqual(out_excl_jsonl, out_excl_csv)
            self.assertIn("{'pass': 1}", out_excl_csv)
            self.assertIn('input: 100', out_excl_csv)
            self.assertIn('usage receipts: 1', out_excl_csv)
            self.assertIn('policy_review: 1 (excluded)', out_excl_csv)

            # Group where ALL rows are flagged + --exclude-flagged
            all_flagged = Path(tmp) / 'all_flagged.jsonl'
            all_flagged.write_text(json.dumps(rows[1]) + '\n')
            out_empty = run_summary(all_flagged, '--exclude-flagged')
            self.assertIn('{}', out_empty)
            self.assertIn('input: 0', out_empty)
            self.assertIn('median seconds: -', out_empty)
            self.assertIn('policy_review: 1 (excluded)', out_empty)


if __name__ == '__main__':
    unittest.main()
