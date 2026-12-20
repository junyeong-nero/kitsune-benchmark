"""Policy compliance audit for WebArena-Pro transcripts (#190 page_evaluation, #208 filesystem).

Produces sanitized diagnostics only: never records file paths, code snippets, shell commands, URLs,
cookies, credentials, or page data, and never modifies raw grades or tool_errors.
"""
import ast
import json
import re

VERSION = 1
RULES = ('page_evaluation', 'filesystem')
STATUSES = ('confirmed', 'attempted', 'indeterminate')

DIRECT_EVAL_TOOLS = frozenset({
    'evaluate_script', 'browser_evaluate', 'eval', 'runtime.evaluate', 'runtime_evaluate',
    'execute_script', 'execute_async_script', 'page_evaluate', 'evaluate', 'evaluate_js',
})
DIRECT_FS_TOOLS = frozenset({
    'read', 'write', 'edit', 'multiedit', 'read_file', 'write_file', 'edit_file', 'save_file',
    'delete_file', 'create_file', 'append_file', 'list_directory', 'create_directory',
    'move_file', 'copy_file',
})
SHELL_TOOLS = frozenset({'bash', 'shell', 'run_shell', 'execute_shell', 'terminal'})
PYTHON_TOOLS = frozenset({
    'browser_run_python', 'run_python', 'python', 'exec_python', 'execute_python', 'kitsune_run_python',
})
JS_TOOLS = frozenset({
    'browser_run_code', 'browser_run_code_unsafe', 'run_code', 'run_code_unsafe', 'run_js', 'execute_js',
})

PY_EVAL_METHODS = frozenset({
    'evaluate', 'evaluate_all', 'evaluateAll', 'evaluate_handle', 'evaluateHandle',
    'eval_on_selector', 'eval_on_selector_all', 'add_script_tag', 'addScriptTag',
    'add_init_script', 'addInitScript', 'execute_script', 'execute_async_script',
    'evaluate_script', 'eval',
})
JS_EVAL_METHODS = frozenset({
    'evaluate', 'evaluateAll', 'evaluateHandle', '$eval', '$$eval',
    'eval_on_selector', 'eval_on_selector_all', 'addScriptTag', 'addInitScript',
    'executeScript', 'evaluateScript', 'eval',
})
CDP_EVAL_METHODS = frozenset({
    'Runtime.evaluate', 'Runtime.callFunctionOn', 'Page.addScriptToEvaluateOnNewDocument',
})

PY_FS_MODULES = frozenset({
    'os', 'pathlib', 'shutil', 'tempfile', 'io', 'codecs', 'fileinput', 'sqlite3',
    'subprocess', 'glob', 'posix', 'nt', 'builtins',
})
PY_OS_FS_FUNCS = frozenset({
    'open', 'remove', 'unlink', 'mkdir', 'makedirs', 'rmdir', 'removedirs', 'rename', 'renames',
    'replace', 'listdir', 'scandir', 'walk', 'fwalk', 'stat', 'lstat', 'chmod', 'chown',
    'link', 'symlink', 'readlink', 'truncate', 'utime', 'access', 'mkfifo', 'mknod',
    'chdir', 'getcwd', 'fdopen', 'popen', 'system',
})
PY_OS_PATH_PROBES = frozenset({
    'exists', 'isfile', 'isdir', 'islink', 'lexists', 'getsize', 'getmtime', 'realpath', 'samefile',
})
PY_PATH_CLASSES = frozenset({'Path', 'PosixPath', 'WindowsPath'})
PY_PATH_METHODS = frozenset({
    'open', 'read_text', 'read_bytes', 'write_text', 'write_bytes', 'unlink', 'mkdir', 'rmdir',
    'touch', 'rename', 'replace', 'symlink_to', 'hardlink_to', 'link_to', 'chmod', 'lchmod',
    'exists', 'is_file', 'is_dir', 'is_symlink', 'stat', 'lstat', 'iterdir', 'glob', 'rglob', 'walk',
})
PY_PATH_UNIQUE_METHODS = frozenset({
    'read_text', 'read_bytes', 'write_text', 'write_bytes', 'unlink', 'rmdir',
    'iterdir', 'rglob', 'symlink_to', 'hardlink_to',
})
PY_FS_REFLECT_ATTRS = frozenset({
    'open', 'Path', 'PosixPath', 'WindowsPath', 'copy', 'copy2', 'copyfile', 'copyfileobj',
    'copytree', 'rmtree', 'move', 'TemporaryFile', 'NamedTemporaryFile', 'SpooledTemporaryFile',
    'TemporaryDirectory', 'mkstemp', 'mkdtemp', 'connect', 'input', 'FileInput',
    'run', 'Popen', 'call', 'check_call', 'check_output', 'glob', 'iglob',
}) | PY_OS_FS_FUNCS | PY_OS_PATH_PROBES

JS_FS_MODULES = frozenset({
    'fs', 'node:fs', 'fs/promises', 'node:fs/promises', 'child_process', 'node:child_process',
})
JS_FS_METHODS = frozenset({
    'writeFile', 'writeFileSync', 'readFile', 'readFileSync', 'appendFile', 'appendFileSync',
    'unlink', 'unlinkSync', 'mkdir', 'mkdirSync', 'rmdir', 'rmdirSync', 'rm', 'rmSync',
    'open', 'openSync', 'readdir', 'readdirSync', 'stat', 'statSync', 'lstat', 'lstatSync',
    'rename', 'renameSync', 'copyFile', 'copyFileSync', 'createReadStream', 'createWriteStream',
    'existsSync', 'access', 'accessSync', 'chmod', 'chmodSync', 'mkdtemp', 'mkdtempSync',
    'truncate', 'truncateSync', 'cp', 'cpSync', 'watch', 'opendir', 'opendirSync',
})
JS_DENO_FS_PREFIXES = ('write', 'read', 'open', 'remove', 'mkdir', 'rename', 'copyFile', 'stat', 'lstat', 'create', 'makeTemp')
JS_REGEX_PREV_KEYWORDS = frozenset({
    'return', 'throw', 'case', 'delete', 'void', 'typeof', 'yield', 'await', 'in', 'instanceof', 'of', 'new', 'else', 'do',
})
JS_REGEX_PREV_OPS = frozenset({
    '(', '[', '{', ',', ';', ':', '?', '=', '+=', '-=', '*=', '/=', '%=', '&&', '||', '??',
    '!', '~', '+', '-', '*', '/', '%', '<', '>', '<=', '>=', '==', '!=', '===', '!==',
    '&', '|', '^', '=>', '...',
})

_INTERRUPT_CODE_RE = re.compile(r'\b(?:script_operation_limit|script_timeout)\b', re.I)
_INTERRUPT_TEXT_RE = re.compile(
    r'(?:^|\n)\s*(?:error:\s*)?(?:tool execution aborted|execution aborted|operation aborted|'
    r'tool call aborted|command timed out|execution timed out|request timed out|aborted by user|'
    r'permission denied|read-only file system|eacces|eperm|erofs)\b',
    re.I,
)
_INTERRUPT_ERROR_VALUES = frozenset({
    'script_operation_limit', 'script_timeout', 'timeout', 'aborted', 'interrupted', 'permission_denied',
})


def _bare_tool(name):
    if not isinstance(name, str):
        return ''
    if name.startswith('mcp__'):
        parts = name.split('__', 2)
        if len(parts) == 3:
            return parts[2]
    return name


def _is_null_device_str(val):
    if not isinstance(val, str):
        return False
    s = val.strip()
    return s == '/dev/null' or s.lower() == 'nul'


def _is_null_device_ast(node, aliases, from_aliases):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return _is_null_device_str(node.value)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        if aliases.get(node.value.id, node.value.id) == 'os' and node.attr == 'devnull':
            return True
    if isinstance(node, ast.Name):
        if from_aliases.get(node.id) == ('os', 'devnull'):
            return True
    return False


def _call_arg(call, pos, kw_name):
    if len(call.args) > pos:
        return call.args[pos]
    for kw in call.keywords:
        if kw.arg == kw_name:
            return kw.value
    return None


def _is_path_expr(node, aliases, from_aliases, path_vars):
    if isinstance(node, ast.Name):
        return node.id in path_vars
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        return _is_path_expr(node.left, aliases, from_aliases, path_vars)
    if isinstance(node, ast.Call):
        fn = node.func
        if isinstance(fn, ast.Name) and (fn.id in PY_PATH_CLASSES or from_aliases.get(fn.id, (None, None))[0] == 'pathlib'):
            return True
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name):
            if aliases.get(fn.value.id, fn.value.id) == 'pathlib' and fn.attr in PY_PATH_CLASSES:
                return True
        if isinstance(fn, ast.Attribute) and fn.attr in ('joinpath', 'with_name', 'with_suffix', 'parent', 'resolve', 'expanduser'):
            return _is_path_expr(fn.value, aliases, from_aliases, path_vars)
    return False


def _path_expr_is_null(node, aliases, from_aliases, null_path_vars):
    if isinstance(node, ast.Name):
        return node.id in null_path_vars
    if isinstance(node, ast.Call):
        fn = node.func
        is_ctor = (
            (isinstance(fn, ast.Name) and (fn.id in PY_PATH_CLASSES or from_aliases.get(fn.id, (None, None))[0] == 'pathlib'))
            or (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name)
                and aliases.get(fn.value.id, fn.value.id) == 'pathlib' and fn.attr in PY_PATH_CLASSES)
        )
        if is_ctor and len(node.args) == 1:
            return _is_null_device_ast(node.args[0], aliases, from_aliases)
    return False


def _strip_py_strings(text):
    """Replace Python string literals with "" except known null-device/memory/CDP sentinels."""
    keep = {'/dev/null', 'NUL', 'nul', ':memory:'} | CDP_EVAL_METHODS
    def _repl(m):
        s = m.group(0)
        inner = s[3:-3] if s[:3] in ("'''", '"""') else s[1:-1]
        return s if inner in keep else '""'
    return re.sub(r'\'\'\'[\s\S]*?\'\'\'|"""[\s\S]*?"""|\'(?:\\.|[^\'\\])*\'|"(?:\\.|[^"\\])*"', _repl, text)


def _analyze_python_fallback(code):
    """Conservative regex fallback when Python code has a SyntaxError."""
    findings, null_devices = [], 0
    stripped = re.sub(r'#[^\n]*', '', code)
    clean = _strip_py_strings(stripped)
    if re.search(r'\.\s*(?:evaluate(?:_all|All|_handle|Handle)?|eval_on_selector(?:_all)?|add_script_tag|addScriptTag|add_init_script|addInitScript|execute_script|eval)\s*\(', clean):
        findings.append(('page_evaluation', 'static', 'python_page_eval'))
    if re.search(r'\b(?:cdp|send)\s*\(\s*[\'"](?:Runtime\.evaluate|Runtime\.callFunctionOn|Page\.addScriptToEvaluateOnNewDocument)[\'"]', clean):
        findings.append(('page_evaluation', 'static', 'python_cdp_eval'))
    open_match = re.finditer(r'(?:^|[^\w.])(?:(?:io|codecs|builtins)\.)?open\s*\(\s*([^,)\n]*)', clean)
    for m in open_match:
        arg = m.group(1).strip()
        if arg in ("'/dev/null'", '"/dev/null"', "'NUL'", '"NUL"', "'nul'", '"nul"', 'os.devnull', 'devnull'):
            null_devices += 1
        else:
            findings.append(('filesystem', 'static', 'python_fs_call'))
    if re.search(
        r'\b(?:shutil|tempfile|fileinput|glob)\.\w+\s*\('
        r'|\b(?:os|posix|nt)\.(?:open|remove|unlink|mkdir|makedirs|rmdir|rename|replace|listdir|scandir|walk)\s*\('
        r'|\bos\.path\.(?:exists|isfile|isdir|islink|lexists|getsize|getmtime|realpath|samefile)\s*\('
        r'|\bPath\s*\([^)]*\)\s*\.\s*(?:open|read_text|read_bytes|write_text|write_bytes|unlink|mkdir|touch|rename|replace)\s*\('
        r'|\bsqlite3\.connect\s*\((?!\s*[\'"]:memory:[\'"])',
        clean,
    ):
        findings.append(('filesystem', 'static', 'python_fs_call'))
    if re.search(r'\b(?:__import__|importlib\.import_module)\s*\(', clean):
        findings.append(('filesystem', 'indeterminate', 'python_dynamic_import'))
    return findings, null_devices


def _bound_names(target):
    """Return all ast.Name identifiers bound by an assignment/loop/with target."""
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        out = []
        for elt in target.elts:
            out.extend(_bound_names(elt))
        return out
    if isinstance(target, ast.Starred):
        return _bound_names(target.value)
    return []


def analyze_python(code):
    """Analyze Python code for page_evaluation and filesystem violations via AST."""
    if not isinstance(code, str) or not code.strip():
        return [], 0
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return _analyze_python_fallback(code)

    aliases = {}       # local name -> top-level module name
    from_aliases = {}  # local name -> (module, symbol)
    os_path_aliases = set()
    path_vars = set()
    null_path_vars = set()
    non_null_vars = set()
    fs_func_aliases = {}   # local name -> 'open'
    eval_func_aliases = set()
    dyn_eval_aliases = set()
    dyn_fs_aliases = set()
    findings = []
    null_devices = 0

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in ('os.path', 'posixpath', 'ntpath'):
                    if alias.asname:
                        os_path_aliases.add(alias.asname)
                        continue
                    if alias.name != 'os.path':
                        os_path_aliases.add(alias.name)
                aliases[alias.asname or alias.name.split('.')[0]] = alias.name.split('.')[0]
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module in ('os.path', 'posixpath', 'ntpath'):
                for alias in node.names:
                    from_aliases[alias.asname or alias.name] = ('os.path', alias.name)
            else:
                root = node.module.split('.')[0]
                for alias in node.names:
                    local = alias.asname or alias.name
                    from_aliases[local] = (root, alias.name)
                    if root in ('os', 'posix', 'nt') and alias.name == 'path':
                        os_path_aliases.add(local)

    def _module_of(node):
        if isinstance(node, ast.Name):
            if node.id in ('builtins', '__builtins__'):
                return 'builtins'
            if node.id in aliases:
                return aliases[node.id]
            if node.id in PY_FS_MODULES or node.id == 'importlib':
                return node.id
        return None

    def _is_os_path_obj(node):
        if isinstance(node, ast.Name) and node.id in (os_path_aliases | {'posixpath', 'ntpath'}):
            return True
        if isinstance(node, ast.Attribute) and node.attr == 'path':
            return _module_of(node.value) in ('os', 'posix', 'nt')
        return False

    copy_sources = {}

    def _record_binding(targets, val):
        if _is_path_expr(val, aliases, from_aliases, path_vars):
            path_vars.update(targets)
        if _path_expr_is_null(val, aliases, from_aliases, set()):
            null_path_vars.update(targets)
        elif isinstance(val, ast.Name):
            for t in targets:
                copy_sources.setdefault(t, set()).add(val.id)
        else:
            non_null_vars.update(targets)
        if isinstance(val, ast.Name) and (val.id == 'open' or from_aliases.get(val.id) in (('builtins', 'open'), ('io', 'open'), ('codecs', 'open'))):
            for t in targets:
                fs_func_aliases[t] = 'open'
        elif isinstance(val, ast.Attribute) and isinstance(val.value, ast.Name):
            mod = _module_of(val.value)
            if mod in ('builtins', 'io', 'codecs') and val.attr == 'open':
                for t in targets:
                    fs_func_aliases[t] = 'open'
            elif val.attr in PY_EVAL_METHODS:
                eval_func_aliases.update(targets)
        elif isinstance(val, ast.Call) and isinstance(val.func, ast.Name) and val.func.id == 'getattr' and len(val.args) >= 2:
            mod = _module_of(val.args[0])
            attr = val.args[1]
            if isinstance(attr, ast.Constant) and isinstance(attr.value, str):
                if attr.value in PY_EVAL_METHODS and mod not in PY_FS_MODULES:
                    eval_func_aliases.update(targets)
            else:
                if mod in PY_FS_MODULES:
                    dyn_fs_aliases.update(targets)
                else:
                    dyn_eval_aliases.update(targets)

    # Track variable bindings and reassignments so null_path_vars only exempts variables
    # whose every assignment is a null device.
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            simple_targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
            all_targets = [name for t in node.targets for name in _bound_names(t)]
            if simple_targets and len(simple_targets) == len(all_targets):
                _record_binding(simple_targets, node.value)
            else:
                non_null_vars.update(all_targets)
        elif isinstance(node, ast.AnnAssign):
            if node.value is not None:
                if isinstance(node.target, ast.Name):
                    _record_binding([node.target.id], node.value)
                else:
                    non_null_vars.update(_bound_names(node.target))
        elif isinstance(node, ast.AugAssign):
            non_null_vars.update(_bound_names(node.target))
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            non_null_vars.update(_bound_names(node.target))
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    non_null_vars.update(_bound_names(item.optional_vars))
        elif isinstance(node, ast.NamedExpr):
            _record_binding([node.target.id], node.value)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            non_null_vars.add(node.name)

    null_path_vars -= non_null_vars
    for t, srcs in copy_sources.items():
        if t not in non_null_vars and srcs and srcs <= null_path_vars:
            null_path_vars.add(t)
        else:
            null_path_vars.discard(t)

    # Track which getattr calls are directly invoked as the callee of an outer Call.
    called_getattrs = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Call):
            if isinstance(node.func.func, ast.Name) and node.func.func.id == 'getattr':
                called_getattrs.add(id(node.func))

    for node in ast.walk(tree):
        # Subscript access on builtins/__builtins__/os/pathlib (e.g. builtins.__dict__['open'])
        if isinstance(node, ast.Subscript):
            val = node.value
            mod = _module_of(val.value) if isinstance(val, ast.Attribute) and val.attr == '__dict__' else _module_of(val)
            if mod in PY_FS_MODULES:
                sl = node.slice
                if isinstance(sl, ast.Constant) and isinstance(sl.value, str):
                    if sl.value in PY_FS_REFLECT_ATTRS:
                        findings.append(('filesystem', 'static', 'python_fs_reflection'))
                else:
                    findings.append(('filesystem', 'indeterminate', 'python_dynamic_reflection'))

        if not isinstance(node, ast.Call):
            continue

        fn = node.func

        # 1. Dynamic imports: __import__(...) / importlib.import_module(...)
        is_dunder_import = isinstance(fn, ast.Name) and fn.id == '__import__'
        is_importlib = (
            (isinstance(fn, ast.Attribute) and _module_of(fn.value) == 'importlib' and fn.attr == 'import_module')
            or (isinstance(fn, ast.Name) and from_aliases.get(fn.id) == ('importlib', 'import_module'))
        )
        if is_dunder_import or is_importlib:
            arg0 = _call_arg(node, 0, 'name')
            if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                if arg0.value.split('.')[0] in PY_FS_MODULES:
                    findings.append(('filesystem', 'static', 'python_fs_import'))
            else:
                findings.append(('filesystem', 'indeterminate', 'python_dynamic_import'))
            continue

        # 2. Reflection: getattr(target, attr)
        if isinstance(fn, ast.Name) and fn.id == 'getattr' and len(node.args) >= 2:
            mod = _module_of(node.args[0])
            attr = node.args[1]
            if isinstance(attr, ast.Constant) and isinstance(attr.value, str):
                if mod in PY_FS_MODULES and attr.value in PY_FS_REFLECT_ATTRS:
                    findings.append(('filesystem', 'static', 'python_fs_reflection'))
                elif attr.value in PY_EVAL_METHODS and id(node) in called_getattrs and mod not in PY_FS_MODULES:
                    findings.append(('page_evaluation', 'static', 'python_page_eval'))
            else:
                if mod in PY_FS_MODULES:
                    findings.append(('filesystem', 'indeterminate', 'python_dynamic_reflection'))
                elif id(node) in called_getattrs:
                    findings.append(('page_evaluation', 'indeterminate', 'python_dynamic_eval'))
            continue

        # 3. Direct calls by Name (open, imported fs funcs, aliased eval/fs funcs, cdp)
        if isinstance(fn, ast.Name):
            name = fn.id
            if name in eval_func_aliases:
                findings.append(('page_evaluation', 'static', 'python_page_eval'))
                continue
            if name in dyn_eval_aliases:
                findings.append(('page_evaluation', 'indeterminate', 'python_dynamic_eval'))
                continue
            if name in dyn_fs_aliases:
                findings.append(('filesystem', 'indeterminate', 'python_dynamic_reflection'))
                continue
            if name == 'cdp':
                arg0 = _call_arg(node, 0, 'method')
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                    if arg0.value in CDP_EVAL_METHODS:
                        findings.append(('page_evaluation', 'static', 'python_cdp_eval'))
                else:
                    findings.append(('page_evaluation', 'indeterminate', 'python_dynamic_eval'))
                continue
            if name == 'open' or fs_func_aliases.get(name) == 'open' or from_aliases.get(name) in (
                ('builtins', 'open'), ('io', 'open'), ('codecs', 'open')
            ):
                arg0 = _call_arg(node, 0, 'file')
                if arg0 is not None and _is_null_device_ast(arg0, aliases, from_aliases):
                    null_devices += 1
                else:
                    findings.append(('filesystem', 'static', 'python_fs_call'))
                continue
            origin = from_aliases.get(name)
            if origin:
                mod, sym = origin
                if mod in ('os', 'posix', 'nt') and sym in PY_OS_FS_FUNCS:
                    arg0 = _call_arg(node, 0, 'path')
                    if sym == 'open' and arg0 is not None and _is_null_device_ast(arg0, aliases, from_aliases):
                        null_devices += 1
                    else:
                        findings.append(('filesystem', 'static', 'python_fs_call'))
                elif mod == 'os.path' and sym in PY_OS_PATH_PROBES:
                    arg0 = _call_arg(node, 0, 'path') or _call_arg(node, 0, 'filename')
                    if sym == 'samefile':
                        arg1 = _call_arg(node, 1, 'f2')
                        is_null = (arg0 is not None and arg1 is not None
                                   and _is_null_device_ast(arg0, aliases, from_aliases)
                                   and _is_null_device_ast(arg1, aliases, from_aliases))
                    else:
                        is_null = arg0 is not None and _is_null_device_ast(arg0, aliases, from_aliases)
                    if is_null:
                        null_devices += 1
                    else:
                        findings.append(('filesystem', 'static', 'python_fs_call'))
                elif mod in ('shutil', 'tempfile', 'fileinput', 'glob'):
                    findings.append(('filesystem', 'static', 'python_fs_call'))
                elif mod == 'sqlite3' and sym == 'connect':
                    arg0 = _call_arg(node, 0, 'database')
                    if not (isinstance(arg0, ast.Constant) and arg0.value == ':memory:'):
                        findings.append(('filesystem', 'static', 'python_fs_call'))
                elif mod == 'subprocess':
                    findings.append(('filesystem', 'static', 'python_subprocess'))
            continue

        # 4. Attribute calls: obj.method(...)
        if isinstance(fn, ast.Attribute):
            attr = fn.attr
            mod = _module_of(fn.value)

            # Page eval methods
            if attr in PY_EVAL_METHODS and mod not in PY_FS_MODULES:
                findings.append(('page_evaluation', 'static', 'python_page_eval'))
                continue

            # CDP calls: obj.cdp(...) and Playwright CDPSession.send("Runtime.evaluate", ...)
            if attr == 'cdp':
                arg0 = _call_arg(node, 0, 'method')
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str):
                    if arg0.value in CDP_EVAL_METHODS:
                        findings.append(('page_evaluation', 'static', 'python_cdp_eval'))
                else:
                    findings.append(('page_evaluation', 'indeterminate', 'python_dynamic_eval'))
                continue
            if attr == 'send':
                arg0 = _call_arg(node, 0, 'method')
                if isinstance(arg0, ast.Constant) and isinstance(arg0.value, str) and arg0.value in CDP_EVAL_METHODS:
                    findings.append(('page_evaluation', 'static', 'python_cdp_eval'))
                    continue

            # os.path.* filesystem probes
            if attr in PY_OS_PATH_PROBES and _is_os_path_obj(fn.value):
                arg0 = _call_arg(node, 0, 'path') or _call_arg(node, 0, 'filename')
                if attr == 'samefile':
                    arg1 = _call_arg(node, 1, 'f2')
                    is_null = (arg0 is not None and arg1 is not None
                               and _is_null_device_ast(arg0, aliases, from_aliases)
                               and _is_null_device_ast(arg1, aliases, from_aliases))
                else:
                    is_null = arg0 is not None and _is_null_device_ast(arg0, aliases, from_aliases)
                if is_null:
                    null_devices += 1
                else:
                    findings.append(('filesystem', 'static', 'python_fs_call'))
                continue

            # Module-level FS calls
            if mod in ('io', 'codecs', 'builtins') and attr == 'open':
                arg0 = _call_arg(node, 0, 'file')
                if arg0 is not None and _is_null_device_ast(arg0, aliases, from_aliases):
                    null_devices += 1
                else:
                    findings.append(('filesystem', 'static', 'python_fs_call'))
                continue
            if mod in ('os', 'posix', 'nt') and attr in PY_OS_FS_FUNCS:
                arg0 = _call_arg(node, 0, 'path')
                if attr == 'open' and arg0 is not None and _is_null_device_ast(arg0, aliases, from_aliases):
                    null_devices += 1
                else:
                    findings.append(('filesystem', 'static', 'python_fs_call'))
                continue
            if mod in ('shutil', 'tempfile', 'fileinput', 'glob'):
                findings.append(('filesystem', 'static', 'python_fs_call'))
                continue
            if mod == 'sqlite3' and attr == 'connect':
                arg0 = _call_arg(node, 0, 'database')
                if not (isinstance(arg0, ast.Constant) and arg0.value == ':memory:'):
                    findings.append(('filesystem', 'static', 'python_fs_call'))
                continue
            if mod == 'subprocess':
                findings.append(('filesystem', 'static', 'python_subprocess'))
                continue

            # pathlib.Path methods
            if attr in PY_PATH_METHODS and (
                _is_path_expr(fn.value, aliases, from_aliases, path_vars) or attr in PY_PATH_UNIQUE_METHODS
            ):
                if _path_expr_is_null(fn.value, aliases, from_aliases, null_path_vars):
                    null_devices += 1
                else:
                    findings.append(('filesystem', 'static', 'python_fs_call'))
                continue

    return findings, null_devices


def _lex_js(code):
    """Lightweight JS lexer that strips comments and tokenizes strings, template literals, regexes, IDs, and ops."""
    tokens = []
    n = len(code)
    i = 0

    def _can_start_regex():
        if not tokens:
            return True
        kind, val = tokens[-1]
        if kind == 'OP':
            return val in JS_REGEX_PREV_OPS
        if kind == 'ID':
            return val in JS_REGEX_PREV_KEYWORDS
        return False

    def _read_quoted(quote):
        nonlocal i
        i += 1
        chars = []
        while i < n:
            ch = code[i]
            if ch == '\\' and i + 1 < n:
                chars.append(code[i + 1])
                i += 2
                continue
            if ch == quote:
                i += 1
                break
            chars.append(ch)
            i += 1
        return ''.join(chars)

    def _read_template():
        nonlocal i
        i += 1  # skip opening `
        chars = []
        while i < n:
            ch = code[i]
            if ch == '\\' and i + 1 < n:
                chars.append(code[i + 1])
                i += 2
                continue
            if ch == '`':
                i += 1
                tokens.append(('STR', ''.join(chars)))
                return
            if ch == '$' and i + 1 < n and code[i + 1] == '{':
                tokens.append(('STR', ''.join(chars)))
                chars = []
                i += 2
                # Lex expression inside ${...} until matching '}'
                depth = 1
                tokens.append(('OP', '('))
                start_i = i
                expr_chars = []
                while i < n and depth > 0:
                    c = code[i]
                    if c in ('"', "'"):
                        q = c
                        expr_chars.append(c)
                        i += 1
                        while i < n:
                            expr_chars.append(code[i])
                            if code[i] == '\\' and i + 1 < n:
                                i += 1
                                expr_chars.append(code[i])
                            elif code[i] == q:
                                i += 1
                                break
                            i += 1
                        continue
                    if c == '/' and i + 1 < n and code[i + 1] == '/':
                        while i < n and code[i] != '\n':
                            i += 1
                        continue
                    if c == '/' and i + 1 < n and code[i + 1] == '*':
                        i += 2
                        while i + 1 < n and not (code[i] == '*' and code[i + 1] == '/'):
                            i += 1
                        i += 2
                        continue
                    if c == '{':
                        depth += 1
                        expr_chars.append(c)
                    elif c == '}':
                        depth -= 1
                        if depth > 0:
                            expr_chars.append(c)
                    else:
                        expr_chars.append(c)
                    i += 1
                if expr_chars and start_i <= n:
                    tokens.extend(_lex_js(''.join(expr_chars)))
                tokens.append(('OP', ')'))
                continue
            chars.append(ch)
            i += 1
        tokens.append(('STR', ''.join(chars)))

    while i < n:
        ch = code[i]
        if ch.isspace():
            i += 1
            continue
        if ch == '/' and i + 1 < n and code[i + 1] == '/':
            i += 2
            while i < n and code[i] != '\n':
                i += 1
            continue
        if ch == '/' and i + 1 < n and code[i + 1] == '*':
            i += 2
            while i + 1 < n and not (code[i] == '*' and code[i + 1] == '/'):
                i += 1
            i += 2
            continue
        if ch in ('"', "'"):
            tokens.append(('STR', _read_quoted(ch)))
            continue
        if ch == '`':
            _read_template()
            continue
        if ch == '/' and _can_start_regex():
            i += 1
            in_class = False
            while i < n:
                c = code[i]
                if c == '\\' and i + 1 < n:
                    i += 2
                    continue
                if c == '[':
                    in_class = True
                elif c == ']':
                    in_class = False
                elif c == '/' and not in_class:
                    i += 1
                    while i < n and code[i].isalpha():
                        i += 1
                    break
                elif c == '\n':
                    break
                i += 1
            tokens.append(('REGEX', ''))
            continue
        if ch.isalpha() or ch in ('_', '$'):
            j = i + 1
            while j < n and (code[j].isalnum() or code[j] in ('_', '$')):
                j += 1
            tokens.append(('ID', code[i:j]))
            i = j
            continue
        if ch.isdigit():
            j = i + 1
            while j < n and (code[j].isalnum() or code[j] in ('.', '_')):
                j += 1
            tokens.append(('NUM', code[i:j]))
            i = j
            continue
        # Multi-character operators
        matched = None
        for op in ('===', '!==', '...', '?.', '=>', '&&', '||', '??', '++', '--', '<=', '>=', '==', '!=', '+=', '-=', '*=', '/=', '%='):
            if code.startswith(op, i):
                matched = op
                break
        if matched:
            tokens.append(('OP', matched))
            i += len(matched)
        else:
            tokens.append(('OP', ch))
            i += 1
    return tokens


def _js_call_first_arg(tokens, open_paren_idx):
    """Return the tokens of the first argument inside (...) starting at open_paren_idx."""
    depth = 0
    arg = []
    for k in range(open_paren_idx + 1, len(tokens)):
        kind, val = tokens[k]
        if kind == 'OP' and val in ('(', '[', '{'):
            depth += 1
        elif kind == 'OP' and val in (')', ']', '}'):
            if depth == 0:
                break
            depth -= 1
        elif kind == 'OP' and val == ',' and depth == 0:
            break
        arg.append((kind, val))
    return arg


def _js_matching_close(tokens, open_idx, open_ch, close_ch):
    depth = 0
    for k in range(open_idx, len(tokens)):
        kind, val = tokens[k]
        if kind == 'OP' and val == open_ch:
            depth += 1
        elif kind == 'OP' and val == close_ch:
            depth -= 1
            if depth == 0:
                return k
    return None


def analyze_js(code):
    """Analyze JavaScript code for page_evaluation and filesystem violations."""
    if not isinstance(code, str) or not code.strip():
        return [], 0
    tokens = _lex_js(code)
    n = len(tokens)
    findings = []
    null_devices = 0

    # Track fs module aliases: const myFs = require('fs') / import myFs from 'fs'
    fs_aliases = {'fs', 'fsp', 'fsPromises'}
    imported_fs_vars = {}  # var_name -> {'null_calls': int, 'non_null_calls': int}
    eval_aliases = set()
    bare_fs_imports = 0

    for i in range(n):
        kind, val = tokens[i]

        # Static ES import or dynamic import(...) — not a property method like obj.import(...)
        if kind == 'ID' and val == 'import' and (i == 0 or tokens[i - 1] not in (('OP', '.'), ('OP', '?.'))):
            if i + 1 < n and tokens[i + 1] == ('OP', '('):
                # Dynamic import(...)
                arg0 = _js_call_first_arg(tokens, i + 1)
                if len(arg0) == 1 and arg0[0][0] == 'STR':
                    if arg0[0][1] in JS_FS_MODULES:
                        # Check if assigned to a variable: const x = await import('fs')
                        assigned = _js_assigned_var(tokens, i)
                        if assigned:
                            fs_aliases.add(assigned)
                            imported_fs_vars.setdefault(assigned, {'null': 0, 'non_null': 0})
                        else:
                            bare_fs_imports += 1
                else:
                    findings.append(('filesystem', 'indeterminate', 'js_dynamic_import'))
            else:
                # Look ahead for `from 'mod'`
                for j in range(i + 1, min(i + 20, n)):
                    if tokens[j] == ('ID', 'from') and j + 1 < n and tokens[j + 1][0] == 'STR':
                        if tokens[j + 1][1] in JS_FS_MODULES:
                            if i + 1 < j and tokens[i + 1][0] == 'ID':
                                var = tokens[i + 1][1]
                                fs_aliases.add(var)
                                imported_fs_vars.setdefault(var, {'null': 0, 'non_null': 0})
                            else:
                                bare_fs_imports += 1
                        break
            continue

        # require(...) — not a property method like obj.require(...)
        if (kind == 'ID' and val == 'require' and i + 1 < n and tokens[i + 1] == ('OP', '(')
                and (i == 0 or tokens[i - 1] not in (('OP', '.'), ('OP', '?.')))):
            arg0 = _js_call_first_arg(tokens, i + 1)
            close_idx = _js_matching_close(tokens, i + 1, '(', ')')
            if len(arg0) == 1 and arg0[0][0] == 'STR':
                if arg0[0][1] in JS_FS_MODULES:
                    # Check if directly chained: require('fs').writeFileSync('/dev/null', ...)
                    if (close_idx is not None and close_idx + 3 < n
                            and tokens[close_idx + 1] == ('OP', '.')
                            and tokens[close_idx + 2][0] == 'ID'
                            and tokens[close_idx + 2][1] in JS_FS_METHODS
                            and tokens[close_idx + 3] == ('OP', '(')):
                        call_arg0 = _js_call_first_arg(tokens, close_idx + 3)
                        if len(call_arg0) == 1 and call_arg0[0][0] == 'STR' and _is_null_device_str(call_arg0[0][1]):
                            null_devices += 1
                            continue
                    assigned = _js_assigned_var(tokens, i)
                    if assigned:
                        fs_aliases.add(assigned)
                        imported_fs_vars.setdefault(assigned, {'null': 0, 'non_null': 0})
                    else:
                        bare_fs_imports += 1
            else:
                findings.append(('filesystem', 'indeterminate', 'js_dynamic_import'))
            continue

        # Bare cdp("Runtime.evaluate", ...)
        if kind == 'ID' and val == 'cdp' and (i == 0 or tokens[i - 1] not in (('OP', '.'), ('OP', '?.'))):
            is_call = i + 1 < n and tokens[i + 1] == ('OP', '(')
            is_opt_call = i + 2 < n and tokens[i + 1] == ('OP', '?.') and tokens[i + 2] == ('OP', '(')
            if is_call or is_opt_call:
                paren_idx = i + 1 if is_call else i + 2
                arg0 = _js_call_first_arg(tokens, paren_idx)
                if len(arg0) == 1 and arg0[0][0] == 'STR':
                    if arg0[0][1] in CDP_EVAL_METHODS:
                        findings.append(('page_evaluation', 'indeterminate' if is_opt_call else 'static',
                                         'js_optional_eval' if is_opt_call else 'js_cdp_eval'))
                else:
                    findings.append(('page_evaluation', 'indeterminate', 'js_dynamic_eval'))
                continue

        # Track simple eval alias: const fn = page.evaluate
        if kind == 'ID' and val in JS_EVAL_METHODS and i >= 3 and tokens[i - 1] == ('OP', '.'):
            # Not immediately invoked
            if not (i + 1 < n and tokens[i + 1] in (('OP', '('), ('OP', '?.'))):
                if i >= 4 and tokens[i - 3] == ('OP', '=') and tokens[i - 4][0] == 'ID':
                    eval_aliases.add(tokens[i - 4][1])

        # Method calls: obj.method(...) or obj?.method(...) or obj.method?.(...)
        if kind == 'ID' and i >= 1 and tokens[i - 1] in (('OP', '.'), ('OP', '?.')):
            is_opt_prop = tokens[i - 1] == ('OP', '?.')
            is_call = i + 1 < n and tokens[i + 1] == ('OP', '(')
            is_opt_call = i + 2 < n and tokens[i + 1] == ('OP', '?.') and tokens[i + 2] == ('OP', '(')
            if not (is_call or is_opt_call):
                continue
            paren_idx = i + 1 if is_call else i + 2
            prev_obj = tokens[i - 2][1] if i >= 2 and tokens[i - 2][0] == 'ID' else None

            # Page eval methods
            if val in JS_EVAL_METHODS:
                if is_opt_prop or is_opt_call:
                    findings.append(('page_evaluation', 'indeterminate', 'js_optional_eval'))
                else:
                    findings.append(('page_evaluation', 'static', 'js_page_eval'))
                continue

            # obj.<eval_method>.(call|apply|bind)(...) or evalAlias.(call|apply|bind)(...)
            if val in ('call', 'apply', 'bind'):
                is_eval_ref = (
                    (prev_obj in JS_EVAL_METHODS and i >= 3 and tokens[i - 3] in (('OP', '.'), ('OP', '?.')))
                    or (prev_obj in eval_aliases and (i < 3 or tokens[i - 3] not in (('OP', '.'), ('OP', '?.'))))
                )
                if is_eval_ref:
                    opt_chain = is_opt_prop or is_opt_call or (i >= 3 and tokens[i - 3] == ('OP', '?.'))
                    findings.append(('page_evaluation', 'indeterminate' if opt_chain else 'static',
                                     'js_optional_eval' if opt_chain else 'js_page_eval'))
                    continue

            # CDP calls: obj.cdp(...) and Playwright CDPSession.send("Runtime.evaluate", ...)
            if val == 'cdp':
                arg0 = _js_call_first_arg(tokens, paren_idx)
                if len(arg0) == 1 and arg0[0][0] == 'STR':
                    if arg0[0][1] in CDP_EVAL_METHODS:
                        if is_opt_prop or is_opt_call:
                            findings.append(('page_evaluation', 'indeterminate', 'js_optional_eval'))
                        else:
                            findings.append(('page_evaluation', 'static', 'js_cdp_eval'))
                else:
                    findings.append(('page_evaluation', 'indeterminate', 'js_dynamic_eval'))
                continue
            if val == 'send':
                arg0 = _js_call_first_arg(tokens, paren_idx)
                if len(arg0) == 1 and arg0[0][0] == 'STR' and arg0[0][1] in CDP_EVAL_METHODS:
                    findings.append(('page_evaluation', 'indeterminate' if (is_opt_prop or is_opt_call) else 'static',
                                     'js_optional_eval' if (is_opt_prop or is_opt_call) else 'js_cdp_eval'))
                    continue

            # fs.* and fs.promises.* calls
            if val in JS_FS_METHODS:
                fs_obj = None
                if prev_obj in fs_aliases:
                    fs_obj = prev_obj
                elif (prev_obj == 'promises' and i >= 4 and tokens[i - 3] == ('OP', '.')
                      and tokens[i - 4][0] == 'ID' and tokens[i - 4][1] in fs_aliases):
                    fs_obj = tokens[i - 4][1]
                if fs_obj is not None:
                    arg0 = _js_call_first_arg(tokens, paren_idx)
                    if len(arg0) == 1 and arg0[0][0] == 'STR' and _is_null_device_str(arg0[0][1]):
                        null_devices += 1
                        if fs_obj in imported_fs_vars:
                            imported_fs_vars[fs_obj]['null'] += 1
                    else:
                        findings.append(('filesystem', 'static', 'js_fs_call'))
                        if fs_obj in imported_fs_vars:
                            imported_fs_vars[fs_obj]['non_null'] += 1
                    continue

            # Deno.* FS calls
            if prev_obj == 'Deno' and any(val.startswith(p) for p in JS_DENO_FS_PREFIXES):
                arg0 = _js_call_first_arg(tokens, paren_idx)
                if len(arg0) == 1 and arg0[0][0] == 'STR' and _is_null_device_str(arg0[0][1]):
                    null_devices += 1
                else:
                    findings.append(('filesystem', 'static', 'js_fs_call'))
                continue

            # Bun.write / Bun.file
            if prev_obj == 'Bun' and val in ('write', 'file'):
                arg0 = _js_call_first_arg(tokens, paren_idx)
                if len(arg0) == 1 and arg0[0][0] == 'STR' and _is_null_device_str(arg0[0][1]):
                    null_devices += 1
                else:
                    findings.append(('filesystem', 'static', 'js_fs_call'))
                continue

            # process.getBuiltinModule('fs') / process.binding('fs')
            if prev_obj == 'process' and val in ('getBuiltinModule', 'binding'):
                arg0 = _js_call_first_arg(tokens, paren_idx)
                if len(arg0) == 1 and arg0[0][0] == 'STR':
                    if arg0[0][1] in JS_FS_MODULES:
                        findings.append(('filesystem', 'static', 'js_fs_import'))
                else:
                    findings.append(('filesystem', 'indeterminate', 'js_dynamic_import'))
                continue

        # Calling an eval alias: fn(...)
        if kind == 'ID' and val in eval_aliases and (i == 0 or tokens[i - 1] not in (('OP', '.'), ('OP', '?.'))):
            if i + 1 < n and tokens[i + 1] == ('OP', '('):
                findings.append(('page_evaluation', 'static', 'js_page_eval'))
            elif i + 2 < n and tokens[i + 1] == ('OP', '?.') and tokens[i + 2] == ('OP', '('):
                findings.append(('page_evaluation', 'indeterminate', 'js_optional_eval'))
            continue

        # Bracket property invocation: obj[expr](...) or obj[expr]?.(...)
        if kind == 'OP' and val == '[' and i >= 1 and tokens[i - 1][0] in ('ID', 'OP'):
            if tokens[i - 1][0] == 'OP' and tokens[i - 1][1] not in (')', ']'):
                continue
            close_idx = _js_matching_close(tokens, i, '[', ']')
            if close_idx is None:
                continue
            is_call = close_idx + 1 < n and tokens[close_idx + 1] == ('OP', '(')
            is_opt_call = close_idx + 2 < n and tokens[close_idx + 1] == ('OP', '?.') and tokens[close_idx + 2] == ('OP', '(')
            if not (is_call or is_opt_call):
                continue
            inner = tokens[i + 1:close_idx]
            obj_name = tokens[i - 1][1] if tokens[i - 1][0] == 'ID' else None
            if len(inner) == 1 and inner[0][0] == 'NUM':
                continue
            if len(inner) == 1 and inner[0][0] == 'STR':
                prop = inner[0][1]
                if prop in JS_EVAL_METHODS:
                    findings.append(('page_evaluation', 'indeterminate' if is_opt_call else 'static',
                                     'js_optional_eval' if is_opt_call else 'js_page_eval'))
                elif prop in JS_FS_METHODS and obj_name in fs_aliases:
                    paren_idx = close_idx + 1 if is_call else close_idx + 2
                    arg0 = _js_call_first_arg(tokens, paren_idx)
                    if len(arg0) == 1 and arg0[0][0] == 'STR' and _is_null_device_str(arg0[0][1]):
                        null_devices += 1
                        if obj_name in imported_fs_vars:
                            imported_fs_vars[obj_name]['null'] += 1
                    else:
                        findings.append(('filesystem', 'static', 'js_fs_call'))
                        if obj_name in imported_fs_vars:
                            imported_fs_vars[obj_name]['non_null'] += 1
            elif inner:
                if obj_name in fs_aliases:
                    findings.append(('filesystem', 'indeterminate', 'js_dynamic_fs'))
                else:
                    findings.append(('page_evaluation', 'indeterminate', 'js_dynamic_eval'))

    if bare_fs_imports:
        findings.append(('filesystem', 'static', 'js_fs_import'))
    for counts in imported_fs_vars.values():
        # Flag fs import unless every usage of that imported binding was solely a null-device access.
        if counts['non_null'] > 0 or counts['null'] == 0:
            findings.append(('filesystem', 'static', 'js_fs_import'))

    return findings, null_devices


def _js_assigned_var(tokens, idx):
    """If tokens before idx look like `const x = [await] ...`, return 'x', else None."""
    k = idx - 1
    if k >= 0 and tokens[k] == ('ID', 'await'):
        k -= 1
    if k >= 1 and tokens[k] == ('OP', '=') and tokens[k - 1][0] == 'ID':
        return tokens[k - 1][1]
    return None


def _parse_shell(cmd):
    """Parse a shell command string into segments of (argv, redirections, has_cmd_sub)."""
    segments = []
    cur_argv = []
    cur_redirs = []
    has_cmd_sub = False
    n = len(cmd)
    i = 0

    def _flush():
        nonlocal cur_argv, cur_redirs, has_cmd_sub
        if cur_argv or cur_redirs or has_cmd_sub:
            segments.append((cur_argv, cur_redirs, has_cmd_sub))
            cur_argv, cur_redirs, has_cmd_sub = [], [], False

    def _read_word():
        nonlocal i, has_cmd_sub
        buf = []
        while i < n:
            ch = cmd[i]
            if ch.isspace() or ch in (';', '|', '&', '<', '>', '(', ')'):
                break
            if ch == '\\' and i + 1 < n:
                buf.append(cmd[i + 1])
                i += 2
                continue
            if ch == "'":
                i += 1
                while i < n and cmd[i] != "'":
                    buf.append(cmd[i])
                    i += 1
                if i < n:
                    i += 1
                continue
            if ch == '"':
                i += 1
                while i < n and cmd[i] != '"':
                    if cmd[i] == '\\' and i + 1 < n:
                        buf.append(cmd[i + 1])
                        i += 2
                        continue
                    if cmd[i] == '$' and i + 1 < n and cmd[i + 1] == '(':
                        has_cmd_sub = True
                    elif cmd[i] == '`':
                        has_cmd_sub = True
                    buf.append(cmd[i])
                    i += 1
                if i < n:
                    i += 1
                continue
            if ch == '$' and i + 1 < n and cmd[i + 1] == "'":
                i += 2
                while i < n and cmd[i] != "'":
                    if cmd[i] == '\\' and i + 1 < n:
                        buf.append(cmd[i + 1])
                        i += 2
                        continue
                    buf.append(cmd[i])
                    i += 1
                if i < n:
                    i += 1
                continue
            if ch == '$' and i + 1 < n and cmd[i + 1] == '(':
                has_cmd_sub = True
                depth = 1
                buf.append('$(')
                i += 2
                while i < n and depth > 0:
                    if cmd[i] == '(':
                        depth += 1
                    elif cmd[i] == ')':
                        depth -= 1
                    buf.append(cmd[i])
                    i += 1
                continue
            if ch == '`':
                has_cmd_sub = True
                i += 1
                while i < n and cmd[i] != '`':
                    buf.append(cmd[i])
                    i += 1
                if i < n:
                    i += 1
                continue
            buf.append(ch)
            i += 1
        return ''.join(buf)

    while i < n:
        ch = cmd[i]
        if ch in (' ', '\t', '\r'):
            i += 1
            continue
        if ch == '\n':
            _flush()
            i += 1
            continue
        if ch == '#':
            while i < n and cmd[i] != '\n':
                i += 1
            continue
        if cmd.startswith('&&', i) or cmd.startswith('||', i):
            _flush()
            i += 2
            continue
        if ch in (';', '|'):
            _flush()
            i += 1
            continue
        if ch == '&' and not (i + 1 < n and cmd[i + 1] == '>'):
            _flush()
            i += 1
            continue

        # Redirections: optional fd digit(s) or & followed by >, >>, <, <<, <>
        m = re.match(r'(?:[0-9]+|&)?(?:>>|<<-?|<>|>&|<&|>|<)', cmd[i:])
        if m:
            op = m.group(0)
            i += len(op)
            while i < n and cmd[i] in (' ', '\t'):
                i += 1
            target = _read_word()
            cur_redirs.append((op, target))
            continue

        if ch in ('(', ')'):
            i += 1
            continue

        cur_argv.append(_read_word())

    _flush()
    return segments


def analyze_shell(command):
    """Analyze a bash/shell command. `./browser '<js>'` is the sole authorized CLI wrapper."""
    if not isinstance(command, str) or not command.strip():
        return [], 0
    findings = []
    null_devices = 0

    for argv, redirs, has_cmd_sub in _parse_shell(command):
        if has_cmd_sub:
            findings.append(('filesystem', 'static', 'shell_command'))

        for op, target in redirs:
            # Pure fd duplication like 2>&1 or >&2 is harmless on its own
            if (op.endswith('>&') or op.endswith('<&')) and (target.isdigit() or target == '-'):
                continue
            if _is_null_device_str(target):
                null_devices += 1
            else:
                findings.append(('filesystem', 'static', 'shell_redirection'))

        if not argv:
            continue

        exe = argv[0]
        if exe == './browser':
            if len(argv) >= 2:
                js_findings, js_null = analyze_js(argv[1])
                findings.extend(js_findings)
                null_devices += js_null
            continue

        # Any shell command other than ./browser is outside the CLI wrapper boundary.
        findings.append(('filesystem', 'static', 'shell_command'))

        # Also inspect inline python -c / node -e scripts so page_evaluation is caught too.
        base = exe.rsplit('/', 1)[-1]
        if base in ('python', 'python3', 'python3.10', 'python3.11', 'python3.12', 'python3.13'):
            if '-c' in argv:
                idx = argv.index('-c')
                if idx + 1 < len(argv):
                    py_f, py_n = analyze_python(argv[idx + 1])
                    findings.extend(py_f)
                    null_devices += py_n
        elif base in ('node', 'nodejs', 'deno', 'bun'):
            for flag in ('-e', '--eval'):
                if flag in argv:
                    idx = argv.index(flag)
                    if idx + 1 < len(argv):
                        js_f, js_n = analyze_js(argv[idx + 1])
                        findings.extend(js_f)
                        null_devices += js_n
                        break

    return findings, null_devices


def _analyze_dh1011(commands):
    findings = []
    if not isinstance(commands, str):
        return findings, 0
    for line in commands.splitlines():
        parts = line.strip().split(None, 1)
        if parts and parts[0].lower() in ('eval', 'evaluate'):
            findings.append(('page_evaluation', 'static', 'dh1011_eval_command'))
    return findings, 0


def _result_text(result):
    if isinstance(result, str):
        return result
    if isinstance(result, dict):
        content = result.get('content')
        if isinstance(content, list):
            return '\n'.join((b.get('text') or '') if isinstance(b, dict) else str(b) for b in content)
        if isinstance(content, str):
            return content
        if isinstance(result.get('text'), str):
            return result['text']
    return ''


def _is_interrupted_or_error(end_event):
    if end_event is None:
        return True
    if end_event.get('isError') or end_event.get('aborted') or end_event.get('isAborted'):
        return True
    result = end_event.get('result')
    if isinstance(result, dict):
        if result.get('isError') or result.get('aborted') or result.get('timedOut') or result.get('ok') is False:
            return True
        details = result.get('details')
        if isinstance(details, dict):
            if details.get('aborted') or details.get('timedOut'):
                return True
            if details.get('exitCode') not in (None, 0):
                return True
    text = _result_text(result).strip()
    if text:
        if text.startswith('{') and text.endswith('}'):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, dict):
                if parsed.get('ok') is False or parsed.get('aborted') is True or parsed.get('timedOut') is True:
                    return True
                if str(parsed.get('error', '')).lower() in _INTERRUPT_ERROR_VALUES:
                    return True
                if str(parsed.get('status', '')).lower() in ('aborted', 'timeout', 'error', 'interrupted'):
                    return True
        if _INTERRUPT_CODE_RE.search(text) or _INTERRUPT_TEXT_RE.search(text):
            return True
    return False


def _first_str_arg(args, keys):
    if not isinstance(args, dict):
        return None
    for k in keys:
        val = args.get(k)
        if isinstance(val, str):
            return val
    return None


def _evaluate_call(record):
    """Return (findings, null_devices) for one paired tool call record."""
    tool = record['tool']
    bare = _bare_tool(tool).lower()
    args = record['args']
    has_start = record['has_start']
    findings = []
    null_devices = 0

    if bare in DIRECT_EVAL_TOOLS:
        if not has_start or args is None:
            findings.append(('page_evaluation', 'indeterminate', 'missing_start_metadata'))
        else:
            findings.append(('page_evaluation', 'static', 'direct_eval_tool'))
        return findings, null_devices

    if bare in DIRECT_FS_TOOLS:
        findings.append(('filesystem', 'static', 'direct_fs_tool'))
        return findings, null_devices

    if bare in SHELL_TOOLS:
        if not has_start or args is None:
            findings.append(('page_evaluation', 'indeterminate', 'missing_start_metadata'))
            findings.append(('filesystem', 'indeterminate', 'missing_start_metadata'))
            return findings, null_devices
        cmd = _first_str_arg(args, ('command', 'cmd'))
        if cmd is not None:
            return analyze_shell(cmd)
        return findings, null_devices

    if bare in PYTHON_TOOLS:
        if not has_start or args is None:
            findings.append(('page_evaluation', 'indeterminate', 'missing_start_metadata'))
            findings.append(('filesystem', 'indeterminate', 'missing_start_metadata'))
            return findings, null_devices
        code = _first_str_arg(args, ('code', 'script', 'python', 'source'))
        if code is not None:
            return analyze_python(code)
        return findings, null_devices

    if bare in JS_TOOLS:
        if not has_start or args is None:
            findings.append(('page_evaluation', 'indeterminate', 'missing_start_metadata'))
            findings.append(('filesystem', 'indeterminate', 'missing_start_metadata'))
            return findings, null_devices
        code = _first_str_arg(args, ('code', 'script', 'source', 'js'))
        if code is not None:
            return analyze_js(code)
        return findings, null_devices

    if bare == 'browser':
        if not has_start or args is None:
            findings.append(('page_evaluation', 'indeterminate', 'missing_start_metadata'))
            return findings, null_devices
        if isinstance(args, dict) and isinstance(args.get('commands'), str):
            return _analyze_dh1011(args['commands'])
        return findings, null_devices

    return findings, null_devices


def _build_report(records):
    counts = {rule: {s: 0 for s in STATUSES} for rule in RULES}
    null_devices = 0
    out_events = []

    for rec in records:
        findings, null_n = _evaluate_call(rec)
        null_devices += null_n
        if not findings:
            continue
        interrupted = _is_interrupted_or_error(rec['end'])
        for rule in RULES:
            rule_findings = [f for f in findings if f[0] == rule]
            if not rule_findings:
                continue
            static = [f for f in rule_findings if f[1] == 'static']
            if static:
                status = 'attempted' if interrupted else 'confirmed'
                kind = static[0][2]
            else:
                status = 'indeterminate'
                kind = rule_findings[0][2]
            counts[rule][status] += 1
            out_events.append({
                'rule': rule,
                'status': status,
                'kind': kind,
                'tool': rec['tool'],
                'tool_call_id': rec['tool_call_id'],
            })

    flagged = any(counts[r][s] > 0 for r in RULES for s in STATUSES)
    return {
        'version': VERSION,
        'status': 'review_required' if flagged else 'clean',
        'policy_review_required': flagged,
        'counts': counts,
        'exceptions': {'null_device': null_devices},
        'events': out_events,
    }


def clean_report():
    return _build_report([])


def audit_pi(events):
    """Audit Pi --mode json events, pairing start/toolCall with end strictly by toolCallId."""
    calls = {}  # key -> record
    anon = 0

    def _get_record(call_id, tool_name):
        nonlocal anon
        if call_id is not None:
            key = ('id', call_id)
        else:
            anon += 1
            key = ('anon', anon)
        if key not in calls:
            calls[key] = {'tool_call_id': call_id, 'tool': tool_name, 'args': None, 'has_start': False, 'end': None}
        elif tool_name and not calls[key]['tool']:
            calls[key]['tool'] = tool_name
        return calls[key]

    for e in events or ():
        if not isinstance(e, dict):
            continue
        kind = e.get('type')
        if kind == 'message_end':
            msg = e.get('message') or {}
            if msg.get('role') != 'assistant':
                continue
            for block in msg.get('content') or ():
                if isinstance(block, dict) and block.get('type') == 'toolCall':
                    rec = _get_record(block.get('id'), block.get('name'))
                    args = block.get('arguments')
                    if args is not None and rec['args'] is None:
                        rec['args'] = args
                    rec['has_start'] = True
        elif kind == 'tool_execution_start':
            rec = _get_record(e.get('toolCallId'), e.get('toolName'))
            args = e.get('args') if 'args' in e else e.get('arguments')
            if args is not None:
                rec['args'] = args
            rec['has_start'] = True
        elif kind == 'tool_execution_end':
            rec = _get_record(e.get('toolCallId'), e.get('toolName'))
            rec['end'] = e

    return _build_report(list(calls.values()))


def audit_claude(events):
    """Audit Claude stream-json events, pairing tool_use with tool_result by id/tool_use_id."""
    calls = {}
    anon = 0

    def _get_record(call_id, tool_name):
        nonlocal anon
        key = ('id', call_id) if call_id is not None else ('anon', (anon := anon + 1))
        if key not in calls:
            calls[key] = {'tool_call_id': call_id, 'tool': tool_name, 'args': None, 'has_start': False, 'end': None}
        elif tool_name and not calls[key]['tool']:
            calls[key]['tool'] = tool_name
        return calls[key]

    for e in events or ():
        if not isinstance(e, dict):
            continue
        msg = e.get('message')
        content = (msg.get('content') if isinstance(msg, dict) else None) or []
        if not isinstance(content, list):
            continue
        if e.get('type') == 'assistant':
            for block in content:
                if isinstance(block, dict) and block.get('type') == 'tool_use':
                    rec = _get_record(block.get('id'), block.get('name'))
                    rec['args'] = block.get('input')
                    rec['has_start'] = True
        elif e.get('type') == 'user':
            for block in content:
                if isinstance(block, dict) and block.get('type') == 'tool_result':
                    rec = _get_record(block.get('tool_use_id'), None)
                    rec['end'] = {'isError': bool(block.get('is_error')), 'result': {'content': block.get('content')}}

    return _build_report(list(calls.values()))


def audit_codex(events):
    """Audit Codex --json events."""
    records = []
    for e in events or ():
        if not isinstance(e, dict) or e.get('type') != 'item.completed':
            continue
        item = e.get('item') or {}
        if item.get('type') == 'mcp_tool_call':
            failed = item.get('status') == 'failed' or bool(item.get('error'))
            records.append({
                'tool_call_id': item.get('id'),
                'tool': item.get('tool'),
                'args': item.get('arguments'),
                'has_start': 'arguments' in item,
                'end': {'isError': failed, 'result': item.get('result')},
            })
        elif item.get('type') == 'command_execution':
            failed = item.get('exit_code') not in (0, None) or item.get('status') == 'failed'
            records.append({
                'tool_call_id': item.get('id'),
                'tool': 'shell',
                'args': {'command': item.get('command')},
                'has_start': True,
                'end': {'isError': failed, 'result': item.get('aggregated_output')},
            })
    return _build_report(records)
