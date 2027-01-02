#!/usr/bin/env python3
"""unsafe-change: denylist check for PRs built from screened public submissions.

The factory (interstellarai.net ops/cron) screens issues that public
channels file (site suggestions, Sentry events, ...) and labels the ones it
lets an agent work `archon:auto-approved`. A PR that closes such an issue
(without the owner's `archon:approved`) fails this check only if it does
something on the denylist in .github/unsafe-change.yml:

  1. touches CI/deploy/infra/agent-instruction paths (deny_paths + extra_deny_paths);
  2. touches a path naming secrets/credential/auth handling (sensitive_path_words,
     except sensitive_path_exempt: fixtures, snapshots, docs);
  3. adds a NEW dependency (name or git/path/URL source) to a manifest, or
     edits package.json "scripts" / Cargo.toml [patch]/[replace]/build;
  4. adds lines that run processes, read environment variables, open raw
     sockets, reach the network, evaluate code dynamically, or name a path
     outside the checkout or in .git or agent/editor config (code_patterns,
     per file extension; a `#!` file without one counts as a shell script).
     A file renamed from a path judged by other rules is read whole;
  5. adds migration SQL beyond ordinary changes in the app's own schema
     (migrations.deny_sql, schema-qualified names outside app_schemas).

Everything else passes. The factory's pr-maintenance does not merge such a
PR unless this check is green; on failure the owner reviews it.

Runs as `pull_request_target`, so this file and the policy come from the
base branch: a PR cannot weaken the check that judges it. It never checks
out or runs PR code; it reads the PR's file list, patches and file
contents from the API as data.

Which issues a PR closes comes from its body, which its author writes. So a
factory PR (from a factory_branch_prefix branch or a factory_accounts author)
is judged while any screened-only issue is open, whatever its body links.
Cross-repo closing references and lists longer than 20 cannot be vetted
locally, so they are treated as screened. Other PRs that close no
screened-only issue pass at once ("not applicable").

An `archon:approved` counts only when the policy's `approvers` include the
account whose `labeled` event last added it (GitHub cannot restrict who
applies a label); otherwise the issue stays screened-only.

A verdict also depends on issue labels and on the checker and policy on the
base branch, which change without a PR event. unsafe-change-recheck.yml
re-judges every open PR when they do (issue events, pushes to main touching
the check) and publishes the verdict as a commit status in the same
`unsafe-change` context on the commit it judged; pr-maintenance requires every
entry of that name to pass. Label changes made with a workflow's
GITHUB_TOKEN start no workflow, so they trigger no recheck.

pr-maintenance reads that check only for a PR that links an issue whose
labels alone say screened-only: not for one whose `archon:approved` an
account outside `approvers` added, nor for a factory PR that links none.
So any failing verdict or evaluation error, in either mode, also labels the
PR `hold`, which pr-maintenance skips before reading checks, and comments why,
mentioning the approvers: pr-maintenance tells no one about a PR it skips. If
the label cannot be added, the comment says so. Only the owner removes the
label; a later pass does not. When a `pull_request_target` run sees that the
PR head has already moved past its event commit, it exits non-zero without
adding `hold`, since the newer commit gets its own run.

Usage (CI): GITHUB_TOKEN=... GITHUB_REPOSITORY=owner/repo PR_NUMBER=n PR_HEAD_SHA=sha check.py
Recheck:    GITHUB_TOKEN=... GITHUB_REPOSITORY=owner/repo check.py --recheck
            (judges every open PR and posts its commit status)
Dry run:    check.py --dry-run [--policy FILE] PR... (uses `gh auth token`,
            treats every PR as screened; prints the verdict per PR)
"""

from __future__ import annotations

import base64
import fnmatch
import json
import os
import re
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, NamedTuple

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
POLICY_PATH = os.path.join(HERE, "..", "unsafe-change.yml")

_REPO_SLUG = r"[A-Za-z0-9][A-Za-z0-9_-]*/[A-Za-z0-9_.-]+"
CLOSING_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)(?:\s*:\s*|\s+)"
    r"(?:https?://(?:www\.)?github\.com/(%s)/issues/|(%s)?#)(\d+)\b" % (_REPO_SLUG, _REPO_SLUG),
    re.I,
)
CLOSING_LIMIT = 20

REQUIREMENTS_RE = re.compile(r"requirements[^/]*\.txt$")

# Must equal pr-maintenance's UNSAFE_CHANGE_CHECK, which reads both check runs
# and commit statuses of this name.
STATUS_CONTEXT = "unsafe-change"
# pr-maintenance's HOLD_LABEL, a literal there (its other hold label comes
# from the environment).
HELD_LABEL = "hold"
API_ATTEMPTS = 3
# GitHub's compare API returns at most 300 files on page 1 and does not paginate files.
COMPARE_FILE_LIMIT = 300


def load_policy(path: str = POLICY_PATH) -> dict:
    with open(path) as fh:
        return yaml.safe_load(fh)


# ── paths ────────────────────────────────────────────────────────────────────


def glob_match(path: str, glob: str) -> bool:
    """fnmatch (`*` crosses `/`); a glob without `/` also matches the basename."""
    if fnmatch.fnmatchcase(path, glob):
        return True
    return "/" not in glob and fnmatch.fnmatchcase(path.rsplit("/", 1)[-1], glob)


def _code_lines(text: str) -> list[str]:
    """text split where Python or JavaScript ends a line. Not splitlines():
    that also splits at characters both allow inside one, like a form feed."""
    return re.split("[\\n\\r\\u2028\\u2029]", text)


def _patch_added(patch: str | None) -> list[str]:
    """Added lines. The API's patches start at `@@`: there is no `+++` header to skip."""
    return [c for l in (patch or "").split("\n") if l.startswith("+") for c in _code_lines(l[1:])]


def _added_numbers(patch: str) -> list[int]:
    """The added lines' numbers in the new file."""
    numbers, n = [], 0
    for line in patch.split("\n"):
        if m := re.match(r"@@ -\S+ \+(\d+)", line):
            n = int(m[1])
        elif line.startswith("+"):
            numbers.append(n)
            n += 1
        elif line.startswith(" "):
            n += 1
    return numbers


# ── dependencies ─────────────────────────────────────────────────────────────


def _src(spec) -> str:
    """'' for a registry dependency, else a description of its git/path/URL source."""
    if isinstance(spec, dict):
        for k in ("git", "path", "url", "registry", "registry-index", "hosted", "sdk"):
            if k in spec:
                v = spec[k]
                return "%s=%s" % (k, json.dumps(v, sort_keys=True) if isinstance(v, dict) else v)
        return ""
    if isinstance(spec, str) and re.match(r"(git\+|git:|github:|gitlab:|bitbucket:|https?:|file:|link:|workspace:|npm:|[\w.-]+/[\w.-]+(#|$))", spec.strip()):
        return spec.strip()
    return ""


def _cargo(text: str) -> tuple[set[tuple[str, str]], dict]:
    doc = tomllib.loads(text)
    deps: set[tuple[str, str]] = set()
    def table(t):
        for key, spec in (t or {}).items():
            name = spec.get("package", key) if isinstance(spec, dict) else key
            deps.add((name, _src(spec)))
    tables = [doc, doc.get("workspace", {})] + list(doc.get("target", {}).values())
    for t in tables:
        for k in ("dependencies", "dev-dependencies", "build-dependencies"):
            table(t.get(k))
    special = {k: doc.get(k) for k in ("patch", "replace")}
    special["package.build"] = doc.get("package", {}).get("build")
    special["package.links"] = doc.get("package", {}).get("links")
    return deps, special


def _npm(text: str) -> tuple[set[tuple[str, str]], dict]:
    doc = json.loads(text)
    deps = set()
    for k in ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies"):
        for name, spec in (doc.get(k) or {}).items():
            deps.add((name, _src(spec)))
    for name in doc.get("bundleDependencies") or doc.get("bundledDependencies") or []:
        deps.add((name, ""))
    return deps, {k: doc.get(k) for k in ("scripts", "overrides", "resolutions", "pnpm", "workspaces")}


_PEP508 = re.compile(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)")


def _pep508(req: str) -> tuple[str, str]:
    m = _PEP508.match(req)
    if not m:
        return (req.strip(), "unparsed")
    rest = m.group(3)
    src = rest.split("@", 1)[1].split(";")[0].strip() if rest.lstrip().startswith("@") else ""
    return (re.sub(r"[-_.]+", "-", m.group(1)).lower(), src)


def _requirements(text: str) -> tuple[set[tuple[str, str]], dict]:
    deps, special = set(), []
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0].strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("-") or "://" in line or line.startswith((".", "/")):
            special.append(line)  # options (-r, -e, --index-url, ...) and direct URLs/paths
            continue
        deps.add(_pep508(line))
    return deps, {"options and direct URLs": sorted(special)}


def _pyproject(text: str) -> tuple[set[tuple[str, str]], dict]:
    doc = tomllib.loads(text)
    deps = set()
    proj = doc.get("project", {})
    reqs = list(proj.get("dependencies", []))
    for group in proj.get("optional-dependencies", {}).values():
        reqs += group
    for group in doc.get("dependency-groups", {}).values():
        reqs += [r for r in group if isinstance(r, str)]
    reqs += doc.get("build-system", {}).get("requires", [])
    deps |= {_pep508(r) for r in reqs}
    poetry = doc.get("tool", {}).get("poetry", {})
    tables = [poetry.get("dependencies"), poetry.get("dev-dependencies")]
    tables += [g.get("dependencies") for g in poetry.get("group", {}).values()]
    for t in tables:
        for name, spec in (t or {}).items():
            deps.add((re.sub(r"[-_.]+", "-", name).lower(), _src(spec)))
    tool = doc.get("tool", {})
    special = {"uv.sources": tool.get("uv", {}).get("sources"), "uv.index": tool.get("uv", {}).get("index"),
               "poetry.source": poetry.get("source"), "build-backend": doc.get("build-system", {}).get("build-backend")}
    return deps, special


def _gomod(text: str) -> tuple[set[tuple[str, str]], dict]:
    deps, special, block = set(), [], None
    for raw in text.splitlines():
        line = raw.split("//", 1)[0].strip()
        if not line:
            continue
        if block:
            if line == ")":
                block = None
                continue
            words = line.split()
        else:
            m = re.match(r"(require|replace|exclude|retract|module|go|toolchain|godebug|tool)\b\s*(.*)", line)
            if not m:
                continue
            if m.group(2) == "(":
                block = m.group(1)
                continue
            block_kw, words = m.group(1), m.group(2).split()
            if block_kw == "require" and words:
                deps.add((words[0], ""))
            elif block_kw in ("replace", "tool"):
                special.append(block_kw + " " + " ".join(words))
            continue
        if block == "require" and words:
            deps.add((words[0], ""))
        elif block in ("replace", "tool"):
            special.append(block + " " + " ".join(words))
    return deps, {"replace/tool": sorted(special)}


def _pubspec(text: str) -> tuple[set[tuple[str, str]], dict]:
    doc = yaml.safe_load(text) or {}
    deps = set()
    for k in ("dependencies", "dev_dependencies"):
        for name, spec in (doc.get(k) or {}).items():
            deps.add((name, _src(spec)))
    return deps, {"dependency_overrides": doc.get("dependency_overrides")}


_PARSERS = {"Cargo.toml": _cargo, "package.json": _npm, "pyproject.toml": _pyproject,
            "go.mod": _gomod, "pubspec.yaml": _pubspec}


def manifest_parser(path: str) -> Callable[[str], tuple[set[tuple[str, str]], dict]] | None:
    """What reads path's dependencies; None if it is not a manifest."""
    base = path.rsplit("/", 1)[-1]
    return _requirements if REQUIREMENTS_RE.fullmatch(base) else _PARSERS.get(base)


def dependency_problems(path: str, base_text: str | None, head_text: str | None) -> list[str]:
    """New dependency names or sources, and changed build hooks (special keys)."""
    parse = manifest_parser(path)
    empty = "{}" if path.endswith("package.json") else ""
    try:
        before = parse(empty if base_text is None else base_text)
        after = parse(empty if head_text is None else head_text)
    except Exception as e:  # noqa: BLE001 — anything unparsable fails closed
        return ["%s: could not parse the manifest (%s)" % (path, type(e).__name__)]
    problems = []
    old_names = {n for n, _ in before[0]}
    new = sorted(after[0] - before[0])
    new_names = sorted({n for n, _ in new if n not in old_names})
    new_sources = ["%s (%s)" % (n, s) for n, s in new if s and n in old_names]
    if new_names:
        problems.append("%s: adds new dependencies: %s" % (path, ", ".join(new_names)))
    if new_sources:
        problems.append("%s: points dependencies at a new source: %s" % (path, ", ".join(new_sources)))
    changed = sorted(k for k, v in after[1].items() if v not in (None, [], {}, "") and v != before[1].get(k))
    if changed:
        problems.append("%s: changes %s" % (path, ", ".join(changed)))
    return problems


# ── SQL ──────────────────────────────────────────────────────────────────────


_SQL_TAG_NAME = r"(?:[A-Za-z_\x80-\U0010ffff][A-Za-z0-9_\x80-\U0010ffff]*)?"
_SQL_TAG = r"\$%s\$" % _SQL_TAG_NAME
# What PostgreSQL allows between the parts of a continued string: a newline is required.
_SQL_CONTINUATION = r"[ \t\f\v]*+(?:--[^\n\r]*+)?[\n\r](?:[ \t\n\r\f\v]|--[^\n\r]*[\n\r])*+"
# The possessive quantifiers keep an unclosed literal from backtracking into a false close.
_SQL_TOKEN = re.compile(r"""
    (?P<comment> --[^\n\r]* )
  | (?P<block> /\* )
  | (?P<literal> [eE]' (?: [^'\\] | \\. | '' | '%s' )*+ '
               | ' (?: [^'] | '' )*+ ' )
  | (?P<name> "[^"]*" | [A-Za-z_\x80-\U0010ffff][A-Za-z0-9_$\x80-\U0010ffff]* )
  | (?P<tag> %s )
  | (?P<unclosed> ['"] )
""" % (_SQL_CONTINUATION, _SQL_TAG), re.S | re.X)
_SQL_BLOCK_EDGE = re.compile(r"/\*|\*/")


def _block_comment_end(text: str, pos: int, end: int) -> int:
    """Where the block comment whose body starts at pos ends (they nest); -1 if not before end."""
    depth = 1
    for edge in _SQL_BLOCK_EDGE.finditer(text, pos, end):
        depth += 1 if edge[0] == "/*" else -1
        if not depth:
            return edge.end()
    return -1


def _sql_code(text: str, pos: int = 0, end: int | None = None) -> str:
    """A whole PostgreSQL file (or text[pos:end] of it) with comments and
    literals blanked, on the same lines. A dollar-quoted body is usually code,
    so it is read the same way. From a delimiter that is never closed, the text
    is kept."""
    end = len(text) if end is None else end
    out = []
    while m := _SQL_TOKEN.search(text, pos, end):
        out.append(text[pos:m.start()])
        pos = m.end()
        if m["block"]:
            pos = _block_comment_end(text, pos, end)
        elif m["tag"]:
            pos = text.find(m["tag"], pos, end)
        if m["unclosed"] or pos < 0:
            return "".join(out) + text[m.start():end]
        if m["name"]:
            out.append(m[0])
        elif m["tag"]:
            out.append(" " + _sql_code(text, m.end(), pos) + " ")
            pos += len(m["tag"])
        else:
            out.append(("''" if m["literal"] else " ") + "\n" * text.count("\n", m.start(), pos))
    return "".join(out) + text[pos:end]


# As another language's string may spell them: E\\' for E', \\$a\\$ for $a$.
_HOST_ESCAPE_STRING = re.compile(r"E\\*'", re.I)
_HOST_TAG = re.compile(r"\$%s\\*\$" % _SQL_TAG_NAME)


def _unsure_sql(text: str) -> str:
    """SQL in another language's strings, on the same lines: _plain_sql() up to
    the first dollar-quote tag, or E' with a \\' anywhere after it, and all of
    the text from there. Without the host language's rules, what either one
    quotes is unknown. The E may end a word: in "\\nE'" it does not."""
    escape, tag = _HOST_ESCAPE_STRING.search(text), _HOST_TAG.search(text)
    starts = [tag.start()] if tag else []
    if escape and text.find("\\'", escape.end()) >= 0:
        starts.append(escape.start())
    start = min(starts, default=len(text))
    return _plain_sql(text[:start]) + text[start:]


# Literals pair up inside comments too, and one's newlines do not end the comment.
_PLAIN_LITERAL = r"'(?:[^']|'')*'"
_PLAIN_TOKEN = re.compile(r"%s|--(?:%s|[^\n])*" % (_PLAIN_LITERAL, _PLAIN_LITERAL))


def _plain_sql(text: str) -> str:
    """SQL with -- comments removed and '...' literals replaced by '', on the same lines."""
    return _PLAIN_TOKEN.sub(lambda m: ("''" if m[0][0] == "'" else "") + "\n" * m[0].count("\n"), text)


_QUALIFIED = re.compile(
    r"\b(FROM|JOIN|INTO|UPDATE|TABLE|REFERENCES|ON)\s+(?:ONLY\s+)?(?:IF\s+(?:NOT\s+)?EXISTS\s+)?"
    r"\"?([A-Za-z_][A-Za-z0-9_]*)\"?\s*\.\s*\"?[A-Za-z_]", re.I)


def sql_problems(path: str, readings: list[str], mig: dict) -> list[str]:
    """What the added SQL does beyond app-schema changes in any of its readings."""
    problems = []
    for pat in mig.get("deny_sql", []):
        m = next((m for code in readings if (m := re.search(pat, code, re.I))), None)
        if m:
            problems.append("%s: migration does more than app-schema changes (%s)" % (path, m.group(0).strip()))
    app = {s.lower() for s in mig.get("app_schemas", [])}
    foreign = {s.lower() for s in mig.get("foreign_schemas", [])}
    bad = set()
    for kw, schema in (q for code in readings for q in _QUALIFIED.findall(code)):
        s = schema.lower()
        if s in foreign or (kw.upper() != "ON" and app and s not in app):
            bad.add(s)
    if bad:
        problems.append("%s: migration touches schema(s) outside %s: %s" % (
            path, "/".join(sorted(app)) or "the app's", ", ".join(sorted(bad))))
    return problems


# ── evaluation (pure apart from `fetch`; unit-tested) ────────────────────────


def _deny_path_problem(path: str, paths: list[str], deny: list[str]) -> str | None:
    hit = next((g for p in paths for g in deny if glob_match(p, g)), None)
    return "%s: CI/deploy/infra path (%s)" % (path, hit) if hit else None


def _sensitive_word_problem(path: str, paths: list[str], words: list[str], exempt: list[str]) -> str | None:
    word = next((w for p in paths if not any(glob_match(p, g) for g in exempt)
                 for w in words if w in p.lower()), None)
    return "%s: secrets/auth-handling path (%r)" % (path, word) if word else None


def _manifest_problems(f: dict, path: str, status: str, get) -> list[str]:
    try:
        previous = f.get("previous_filename") or path
        # Another format's parser never judged this text as the new path's does: all its dependencies are new.
        judged = status != "added" and manifest_parser(previous) is manifest_parser(path)
        base_text = get(previous, "base") if judged else None
        head_text = get(path, "head") if status != "removed" else None
    except Exception as e:  # noqa: BLE001
        return ["%s: could not read the manifest (%s)" % (path, e)]
    return dependency_problems(path, base_text, head_text)


def _added_lines(f: dict, path: str, status: str, get, whole: bool) -> tuple[list[str], list[int] | None, str | None]:
    """(added lines, or every line of the file if `whole`; the added lines'
    numbers in the new file, None for every line; problem). On a fetch
    failure, the lines are [] and problem is set."""
    if f.get("patch") is not None and (not whole or status == "added"):
        return _patch_added(f["patch"]), _added_numbers(f["patch"]), None
    if status == "renamed" and not f.get("changes") and not whole:
        return [], [], None  # a pure rename adds no lines
    text, problem = _head_text(path, get)
    return ([], None, problem) if text is None else (_code_lines(text), None, None)


def _head_text(path: str, get) -> tuple[str | None, str | None]:
    """(the file at the PR's head, problem): one of them is None."""
    try:
        text = get(path, "head")
    except Exception as e:  # noqa: BLE001
        return None, "%s: could not read the file (%s)" % (path, e)
    return text, None if text is not None else "%s: no such file at the PR's head" % path


def _migration_problems(f: dict, path: str, status: str, get, added: list[str], numbers: list[int] | None,
                        mig: dict) -> list[str]:
    if not added:
        return []
    # A hunk can start inside a comment or literal: read the whole file, judge the added lines.
    if status == "added" and f.get("patch") is not None:
        head = "\n".join(l[1:] for l in f["patch"].split("\n") if l.startswith("+"))
    else:
        head, problem = _head_text(path, get)
        if head is None:
            return [problem]
    lines = (_sql_code if _extension(path) == "sql" else _unsure_sql)(head).split("\n")
    if numbers is not None:
        lines = [lines[n - 1] for n in numbers]
    return sql_problems(path, [_plain_sql("\n".join(added)), "\n".join(lines)], mig)


def _extension(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _code_pattern_problem(path: str, added: list[str], patterns: list[str]) -> str | None:
    for pat in patterns:
        line = next((l for l in added if re.search(pat, l)), None)
        if line is not None:
            return "%s: adds process/env/socket code (%s): %.80s" % (path, pat, line.strip())
    return None


class Rules(NamedTuple):
    """The denylist parts of the policy, parsed once per evaluation."""
    deny: list[str]
    words: list[str]
    exempt: list[str]
    code_patterns: dict[str, list[str]]
    migrations: dict


def _rules(policy: dict) -> Rules:
    return Rules(
        deny=list(policy.get("deny_paths", [])) + list(policy.get("extra_deny_paths") or []),
        words=[w.lower() for w in policy.get("sensitive_path_words", [])],
        exempt=policy.get("sensitive_path_exempt") or [],
        code_patterns=policy.get("code_patterns", {}),
        migrations=policy.get("migrations", {}),
    )


def _line_rules(path: str, rules: Rules) -> tuple[list[str], bool]:
    """(code patterns, is a migration?): what a path's added lines are judged by."""
    return (rules.code_patterns.get(_extension(path)) or [],
            any(glob_match(path, g) for g in rules.migrations.get("paths", [])))


def _file_problems(f: dict, rules: Rules, get) -> list[str]:
    """One file's problems, judged by the module docstring's rules in that order."""
    path, status = f["filename"], f["status"]
    paths = [path] + ([f["previous_filename"]] if f.get("previous_filename") else [])
    problem = (_deny_path_problem(path, paths, rules.deny)
               or _sensitive_word_problem(path, paths, rules.words, rules.exempt))
    if problem:
        return [problem]
    if manifest_parser(path):
        return _manifest_problems(f, path, status, get)
    if status == "removed":
        return []
    patterns, is_mig = _line_rules(path, rules)
    extensionless = "." not in path.rsplit("/", 1)[-1].lstrip(".")
    if not patterns and not is_mig and not extensionless:
        return []
    # Lines the old path's rules never judged are new to these rules.
    whole = extensionless or any(manifest_parser(p) or _line_rules(p, rules) != (patterns, is_mig) for p in paths[1:])
    added, numbers, problem = _added_lines(f, path, status, get, whole)
    if problem:
        return [problem]
    if extensionless and added and added[0].startswith("#!"):
        patterns = rules.code_patterns.get("sh") or []
    problems = [p for p in [_code_pattern_problem(path, added, patterns)] if p]
    if is_mig:
        problems += _migration_problems(f, path, status, get, added, numbers, rules.migrations)
    return problems


def evaluate(files: list[dict], policy: dict, fetch=None) -> list[str]:
    """Problems with the PR's files (empty = pass).

    Each file: {filename, status, patch?, previous_filename?} as the GitHub
    compare API returns them. fetch(path, "base"|"head") returns the
    file's text at that side of the PR, or None if it does not exist there;
    it is called for dependency manifests, for files a pattern must scan
    whose patch the API left out, for migrations that are not new, and for
    files read whole: those without an extension, and those renamed from a path
    judged by other rules. It may raise: that fails closed.
    """
    rules = _rules(policy)

    def get(path, side):
        if fetch is None:
            raise RuntimeError("no fetcher")
        return fetch(path, side)

    return [p for f in files for p in _file_problems(f, rules, get)]


def screened(issues: list[dict], policy: dict) -> list[int]:
    """Issues only automated screening vetted (no owner approval)."""
    screened_label = policy.get("screened_label", "archon:auto-approved")
    approved_label = policy.get("approved_label", "archon:approved")
    return [i["number"] for i in issues
            if screened_label in i["labels"] and approved_label not in i["labels"]]


def approver(events: list[dict], label: str) -> str | None:
    """The login of whoever last added `label`, from an issue's events."""
    adds = [e for e in events if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == label]
    return (adds[-1].get("actor") or {}).get("login") if adds else None


def factory_branch(ref: str, policy: dict) -> bool:
    return ref.startswith(policy.get("factory_branch_prefix", "archon/"))


def is_factory(pull: dict, policy: dict) -> bool:
    """Whether `pull` is a factory PR, by branch prefix or author."""
    accounts = {a.lower() for a in policy.get("factory_accounts") or [] if a}
    author = ((pull.get("user") or {}).get("login") or "").lower()
    return factory_branch(pull["head"]["ref"], policy) or author in accounts


def approvals_to_check(issues: list[dict], policy: dict) -> list[int]:
    """Issues whose approved_label vetted() must trace to an adder: none
    without `approvers`, since then any approval counts."""
    if not policy.get("approvers"):
        return []
    label = policy.get("approved_label", "archon:approved")
    return [i["number"] for i in issues if label in i["labels"]]


def vetted(issues: list[dict], events_by_issue: dict[int, list[dict]], policy: dict) -> list[dict]:
    """issues, minus an approved_label that no account in `approvers` added;
    events_by_issue holds the events of each of approvals_to_check(issues)."""
    approvers = {a.lower() for a in policy.get("approvers") or []}
    label = policy.get("approved_label", "archon:approved")
    unauthorized = {n for n in approvals_to_check(issues, policy)
                    if (approver(events_by_issue[n], label) or "").lower() not in approvers}
    return [{**i, "labels": [l for l in i["labels"] if l != label]} if i["number"] in unauthorized else i
            for i in issues]


def body_closing_refs(body: str, repo: str) -> tuple[set[int], set[str]]:
    """(local issue numbers, lowercased cross-repo 'owner/repo#n' references)
    named by closing keywords in `body`."""
    local_repo = repo.lower()
    numbers: set[int] = set()
    cross: set[str] = set()
    for url_repo, slug_repo, num in CLOSING_RE.findall(body or ""):
        ref_repo = (url_repo or slug_repo).lower()
        n = int(num)
        if not ref_repo or ref_repo == local_repo:
            numbers.add(n)
        else:
            cross.add("%s#%d" % (ref_repo, n))
    return numbers, cross


def needs_open_screened(factory: bool, linked_refs: list[str], force: bool) -> bool:
    """Whether applicability() reads the open screened-only issues: only for a
    factory PR that links none and is not forced."""
    return factory and not linked_refs and not force


def applicability(factory: bool, linked_refs: list[str], open_screened_numbers: list[int],
                  force: bool) -> tuple[bool, str]:
    """(judge the PR?, why). A PR is judged when it closes a screened-only
    issue (or an unverified closing reference), or is a factory PR while one
    is open, or is forced."""
    unlinked = open_screened_numbers if needs_open_screened(factory, linked_refs, force) else []
    if not linked_refs and not unlinked and not force:
        if factory:
            return False, "not applicable (factory PR; no open issue that only automated screening vetted)"
        return False, "not applicable (the PR closes no issue that only automated screening vetted)"
    if unlinked:
        return True, "links no screened issue; open screened-only issue(s): %s" % ", ".join("#%d" % n for n in unlinked)
    return True, "closes %s" % (", ".join(linked_refs) or "(none; forced)")


def verdict(problems: list[str], files: list[dict], reason: str) -> tuple[int, list[str], str]:
    """(exit code, problems, summary line) of a judged PR."""
    if problems:
        return 1, problems, "unsafe-change: FAILED (%s):" % reason
    return 0, [], "unsafe-change: ok — %d file(s), nothing on the denylist (%s)" % (len(files), reason)


# ── GitHub I/O ───────────────────────────────────────────────────────────────


def issue_labels(issue: dict) -> dict:
    """The {number, labels} shape screened() reads, from a REST issue object."""
    return {"number": issue["number"], "labels": [l["name"] for l in issue.get("labels", [])]}


def _code_block(text: str) -> str:
    """Wrap text in a backtick-fenced code block that text cannot break out of."""
    longest = max((len(m.group(0)) for m in re.finditer(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return "%s\n%s\n%s" % (fence, text, fence)


class GitHub:
    def __init__(self, repo: str, token: str):
        self.repo, self.token = repo, token
        self.base = "https://api.github.com/repos/%s" % repo

    def api(self, url: str, data: bytes | None = None, raw: bool = False):
        req = urllib.request.Request(url if url.startswith("https:") else self.base + url, data=data, headers={
            "Authorization": "Bearer " + self.token,
            "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json",
            "User-Agent": "unsafe-change-check",
        })
        for attempt in range(1, API_ATTEMPTS + 1):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.read().decode() if raw else json.load(r)
            except (urllib.error.URLError, TimeoutError) as e:
                status = getattr(e, "code", None)
                if attempt == API_ATTEMPTS or (status is not None and status < 500 and status != 429):
                    raise
                time.sleep(2 ** attempt)

    def content(self, path: str, ref: str) -> str | None:
        try:
            return self.api("/contents/%s?ref=%s" % (urllib.parse.quote(path), ref), raw=True)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            raise

    def pages(self, path: str) -> list[dict]:
        items, page = [], 1
        while True:
            batch = self.api("%s%sper_page=100&page=%d" % (path, "&" if "?" in path else "?", page))
            items += batch
            if len(batch) < 100:
                return items
            page += 1

    def compare_files(self, base: str, head: str) -> list[dict]:
        """Changed files for base...head (3-dot diff; GitHub caps this at 300)."""
        return self.api("/compare/%s...%s" % (urllib.parse.quote(base, safe=""), urllib.parse.quote(head, safe="")))["files"]

    def open_issues(self, label: str) -> list[dict]:
        """Open issues (not PRs) carrying `label`, as issue_labels()."""
        return [issue_labels(i) for i in self.pages("/issues?state=open&labels=%s" % urllib.parse.quote(label))
                if "pull_request" not in i]

    def issue_events(self, issue: int) -> list[dict]:
        return self.pages("/issues/%d/events" % issue)

    def open_prs(self) -> list[dict]:
        return self.pages("/pulls?state=open")

    def post_status(self, sha: str, state: str, description: str, target_url: str = "") -> None:
        body = {"state": state, "context": STATUS_CONTEXT, "description": description[:140]}
        if target_url:
            body["target_url"] = target_url
        self.api("/statuses/%s" % sha, json.dumps(body).encode())

    def hold(self, pr: int, reason: str, owners: list[str]) -> None:
        """Label the PR HELD_LABEL and comment why, mentioning owners; nothing
        if it already carries the label. If the label cannot be added, the
        comment says so and the error is raised."""
        mention = " ".join("@" + o for o in owners)
        block = _code_block(reason)
        try:
            if any(l["name"] == HELD_LABEL for l in self.pages("/issues/%d/labels" % pr)):
                return
            self.api("/issues/%d/labels" % pr, json.dumps({"labels": [HELD_LABEL]}).encode())
        except Exception as e:
            self.comment(pr, "%s\n\n%s\n\nCould not label this PR `%s` (%s), so pr-maintenance may merge it: "
                             "add the label by hand." % (mention, block, HELD_LABEL, e))
            raise
        self.comment(pr, "%s\n\n%s\n\nLabelled `%s`." % (mention, block, HELD_LABEL))

    def comment(self, pr: int, body: str) -> None:
        self.api("/issues/%d/comments" % pr, json.dumps({"body": body.strip()}).encode())

    def closing_issues(self, pr: int, body: str) -> tuple[list[dict], list[str]]:
        """(local issues as issue_labels(), unverified closing references).

        Cross-repo links (from GraphQL or the PR body), unreadable GraphQL
        entries and lists longer than CLOSING_LIMIT cannot be checked against
        this repo's labels, so they are returned separately to be treated as
        screened (fail closed).
        """
        owner, name = self.repo.split("/", 1)
        q = {"query": "query($o:String!,$n:String!,$p:Int!){repository(owner:$o,name:$n){pullRequest(number:$p)"
                      "{closingIssuesReferences(first:%d){pageInfo{hasNextPage} "
                      "nodes{number repository{nameWithOwner}}}}}}" % CLOSING_LIMIT,
             "variables": {"o": owner, "n": name, "p": pr}}
        gql = self.api("https://api.github.com/graphql", json.dumps(q).encode())
        refs = gql["data"]["repository"]["pullRequest"]["closingIssuesReferences"]
        local_repo = self.repo.lower()
        numbers: set[int] = set()
        assumed: set[str] = set()
        if gql.get("errors"):
            assumed.add("an unreadable issue")
        for node in refs["nodes"]:
            if not node:
                assumed.add("an unreadable issue")
                continue
            repo = node["repository"]["nameWithOwner"].lower()
            if repo == local_repo:
                numbers.add(node["number"])
            else:
                assumed.add("%s#%d" % (repo, node["number"]))
        body_numbers, body_cross = body_closing_refs(body, self.repo)
        numbers |= body_numbers
        unverified = sorted(assumed | body_cross)
        if refs["pageInfo"]["hasNextPage"]:
            unverified.append("more than %d issues" % CLOSING_LIMIT)
        return [issue_labels(self.api("/issues/%d" % n)) for n in sorted(numbers)], unverified


def vetted_screened(gh: GitHub, issues: list[dict], policy: dict) -> list[int]:
    """screened() of issues once vetted() against their fetched label events."""
    events = {n: gh.issue_events(n) for n in approvals_to_check(issues, policy)}
    return screened(vetted(issues, events, policy), policy)


class HeadMoved(Exception):
    """An applicable PR's head has already moved past expected_head."""


def check_pr(gh: GitHub, pr: int, policy: dict, force: bool = False,
             expected_head: str | None = None) -> tuple[int, list[str], str, str]:
    """(exit code, problems, summary line, head SHA the verdict belongs to)."""
    pull = gh.api("/pulls/%d" % pr)
    head_sha, base_sha = pull["head"]["sha"], pull["base"]["sha"]
    factory = is_factory(pull, policy)
    local_issues, unverified = gh.closing_issues(pr, pull.get("body") or "")
    linked = ["#%d" % n for n in vetted_screened(gh, local_issues, policy)] + unverified
    open_screened = (vetted_screened(gh, gh.open_issues(policy.get("screened_label", "archon:auto-approved")), policy)
                     if needs_open_screened(factory, linked, force) else [])
    judge, reason = applicability(factory, linked, open_screened, force)
    if not judge:
        return 0, [], "unsafe-change: " + reason, head_sha
    if expected_head is not None and head_sha != expected_head:
        raise HeadMoved("PR head moved from %s to %s (%s)" % (expected_head, head_sha, reason))
    files = gh.compare_files(base_sha, head_sha)
    shas = {"base": base_sha, "head": head_sha}
    problems = []
    expected_files = pull.get("changed_files", 0)
    if len(files) < expected_files:
        problems.append("the API listed %d of %d changed files" % (len(files), expected_files))
    elif len(files) >= COMPARE_FILE_LIMIT:
        problems.append("the compare API reached its %d-file limit" % COMPARE_FILE_LIMIT)
    problems += evaluate(files, policy, lambda path, side: gh.content(path, shas[side]))
    code, problems, summary = verdict(problems, files, reason)
    return code, problems, summary, head_sha


def recheck(gh: GitHub, policy: dict, target_url: str = "") -> int:
    """Judge every open PR, post its verdict as a commit status on the judged
    commit, and hold it unless it passed.

    1 if a PR could not be judged (it gets an `error` status) or its verdict
    could not be published; a held PR is a verdict, not a failure.
    """
    failed, owners = 0, policy.get("approvers") or []
    for pr in gh.open_prs():
        n = pr["number"]
        sha = pr["head"]["sha"]
        try:
            code, problems, summary, sha = check_pr(gh, n, policy)
            state = "failure" if code else "success"
        except Exception as e:  # noqa: BLE001 — an unjudged PR fails closed
            failed, problems, state = 1, [repr(e)], "error"
            summary = "unsafe-change: could not evaluate (%s)" % type(e).__name__
        print("#%d %s %s" % (n, state, summary))
        for p in problems:
            print("    - " + p)
        description = " ".join([summary] + problems[:1])
        failed |= _publish("status", lambda: gh.post_status(sha, state, description, target_url))
        if state != "success":
            failed |= _publish("hold label", lambda: gh.hold(n, description, owners))
    return failed


def _publish(what: str, post) -> int:
    """0 once post() succeeded; 1, logged, if it raised."""
    try:
        post()
        return 0
    except Exception as e:  # noqa: BLE001
        print("    could not post the %s (%s)" % (what, e))
        return 1


def _gh_cli(*args: str) -> str:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout.strip()


def dry_run(args: list[str]) -> int:
    """Print what the check would decide for PR numbers `args`, judging each
    as if it closed a screened issue; posts nothing."""
    policy_path = POLICY_PATH
    if args[:1] == ["--policy"]:
        policy_path, args = args[1], args[2:]
    policy = load_policy(policy_path)
    repo = os.environ.get("GITHUB_REPOSITORY") or _gh_cli("repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner")
    gh = GitHub(repo, _gh_cli("auth", "token"))
    held = 0
    for n in args:
        code, problems, summary, _ = check_pr(gh, int(n), policy, force=True)
        held += code
        print("#%s %s" % (n, "HOLD" if code else "pass"))
        for p in problems:
            print("    - " + p)
    print("%d of %d would be held" % (held, len(args)))
    return 0


def recheck_main() -> int:
    repo = os.environ["GITHUB_REPOSITORY"]
    run = os.environ.get("GITHUB_RUN_ID")
    target_url = "%s/%s/actions/runs/%s" % (
        os.environ.get("GITHUB_SERVER_URL", "https://github.com"), repo, run) if run else ""
    return recheck(GitHub(repo, os.environ["GITHUB_TOKEN"]), load_policy(), target_url)


def check_one() -> int:
    """Judge PR_NUMBER at PR_HEAD_SHA and hold it on problems or errors, but not
    when the PR head has already moved past PR_HEAD_SHA (which still exits 1)."""
    gh = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"])
    pr = int(os.environ["PR_NUMBER"])
    policy = load_policy()
    owners = policy.get("approvers") or []
    try:
        expected_head = os.environ["PR_HEAD_SHA"]
        if not expected_head:
            raise ValueError("PR_HEAD_SHA is empty")
        code, problems, summary, _ = check_pr(gh, pr, policy, expected_head=expected_head)
    except HeadMoved as e:
        print("unsafe-change: %s" % e)
        return 1
    except Exception as e:
        gh.hold(pr, "unsafe-change: could not evaluate (%r)" % e, owners)
        raise
    print(summary)
    for p in problems:
        print("  - " + p)
    if code:
        gh.hold(pr, "\n".join([summary] + ["- " + p for p in problems]), owners)
    return code


def main(argv: list[str]) -> int:
    if argv[:1] == ["--dry-run"]:
        return dry_run(argv[1:])
    if argv[:1] == ["--recheck"]:
        return recheck_main()
    return check_one()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
