# `wap-099` Offline Secondary Diagnostic (#203)

[Documentation index](README.md) · [Project README](../README.md)

## Ambiguity

WebArena-Pro `wap-099` (Mattermost) asks which service is scheduled for Tuesday and who owns it without specifying a
format. Upstream exact-match grading expects `service version; owner`, so valid answers using parenthesized versions
and `owned by` prose (e.g. synthetic `Service (v1), owned by Owner`) score `0.0`.

## Policy and scope

- **Non-official, opt-in diagnostic only.** Official WAP tasks, grades, historical metrics, and runner behavior are
  untouched. No official score is emitted.
- **No hardcoded real answer and no built-in aliases.** Expected `--service`, `--version`, and `--owner` values must be
  supplied explicitly; output is sanitized and never echoes raw answers or expected values.
- **No historical regrade here.** Any future regrade published using this diagnostic **must cover all arms** under the
  same rule and be reported separately from original cohort grades.

## Matching rule

`scripts/wap099_diagnostic.py` reads one answer from `stdin` and compares the whole normalized string (case-insensitive,
collapsed spaces, optional outer backticks and single trailing period) against exact templates built from the supplied
values: canonical (`Service v1; Owner`), parenthesized version (`Service (v1); Owner`), and `owned by` prose
(`Service (v1), owned by Owner`, `Service v1, owned by Owner`, etc.). Wrong components, version/name aliases, extra
owner suffixes not in `--owner`, negation, multi-line, and conflicting or trailing text are rejected.

## Synthetic examples

```sh
printf '%s\n' 'Service v1; Owner' | \
  python3 scripts/wap099_diagnostic.py --service 'Service' --version 'v1' --owner 'Owner'

printf '%s\n' 'Service (v1), owned by Owner' | \
  python3 scripts/wap099_diagnostic.py --service 'Service' --version 'v1' --owner 'Owner'

printf '%s\n' 'Service (v1), not owned by Owner' | \
  python3 scripts/wap099_diagnostic.py --service 'Service' --version 'v1' --owner 'Owner'
```

## Test

```sh
python3 -m unittest tests.test_wap099_diagnostic -v
```
