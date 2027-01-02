"""Unit tests for the unsafe-change check (run: python3 -m unittest discover -s .github/unsafe-change)."""

import contextlib
import io
import os
import time
import unittest
import urllib.error
from unittest import mock

import check

POLICY = check.load_policy()


def f(path, status="added", patch=None, **kw):
    d = {"filename": path, "status": status}
    if patch is not None:
        d["patch"] = patch
    d.update(kw)
    return d


def added(*lines):
    return "@@ -0,0 +1,%d @@\n" % len(lines) + "\n".join("+" + l for l in lines)


def ev(files, contents=None):
    """evaluate() with file contents {(path, side): text}."""
    contents = contents or {}
    return check.evaluate(files, POLICY, lambda p, side: contents.get((p, side)))


SEED = added(
    "-- Seed the Horniman scraper, daily. We never GRANT anything here.",
    "INSERT INTO events.sources (key, kind, base_url, enabled, policy_note)",
    "VALUES ('horniman', 'scraper', 'https://www.horniman.ac.uk', TRUE,",
    "        'Terms: facts + link only; don''t copy or execute anything')",
    "ON CONFLICT (key) DO NOTHING;",
)


class Passes(unittest.TestCase):
    def test_ordinary_changes_pass(self):
        self.assertEqual(ev([
            f("watchface/src/main/res/raw/watchface.xml", "modified", added("<PartImage x=\"0\" y=\"0\" width=\"426\" height=\"426\">")),
            f("watchface/src/main/res/drawable-nodpi/lyra_idle.webp", "modified"),
            f("watchface/src/main/res/values/strings.xml", "modified", added("<string name=\"x\">x</string>")),
            f("watchface/src/main/res/xml/watch_face_info.xml", "modified", added("<Preview value=\"@drawable/preview\" />")),
            f("tools/render/render.mjs", "modified", added("await page.screenshot({ path: out });")),
            f("tools/render/make_webp.py", "modified", added("frames = [Image.open(p) for p in paths]")),
            f("reference/game.js", "modified", added("const W = 320, H = 192;")),
            f("docs/screenshots/active.png", "modified"),
            f("tests/fixtures/scrapers/horniman/whats-on.html"),
            f("tests/snapshots/source_horniman.snap"),
            f("docs/adding-a-scraper.md", "modified", added("notes")),
            f("README.md", "modified", added("- Horniman")),
            f("DECISIONS.md", "modified", added("notes")),
            f("docs/cursor/notes.md", "modified", added("notes")),
            f("docs/vscode/notes.md", "modified", added("notes")),
            f("docs/devcontainer/notes.md", "modified", added("notes")),
            f("docs/mcp.json", "modified", added("{}")),
            f("foo.vscode/tasks.json", "modified", added("{}")),
            f("foo.cursor/rule.mdc", "modified", added("x")),
            f("migrations/20260926400000_seed_horniman.sql", patch=SEED),
            f("src/old.rs", "removed"),
        ]), [])

    def test_ordinary_migrations_in_the_app_schema_pass(self):
        sql = added(
            "CREATE TABLE events.things (id BIGSERIAL PRIMARY KEY, name TEXT NOT NULL REFERENCES events.sources (key));",
            "CREATE INDEX things_name ON events.things (name);",
            "ALTER TABLE events.things ADD COLUMN n INT;",
            "UPDATE events.sources SET enabled = FALSE FROM events.things t WHERE t.name = events.sources.key;",
            "DELETE FROM events.things WHERE id = 1;",
            "DROP TABLE events.old_things;",
            "CREATE SEQUENCE events.s OWNED BY events.things.id;",
            "SELECT 1 FROM events.things a JOIN events.sources b ON a.name = b.key;",
        )
        self.assertEqual(ev([f("migrations/2026_x.sql", patch=sql)]), [])

    def test_version_bumps_and_lockfiles_pass(self):
        base = '[package]\nname = "m"\nversion = "0.1.0"\n\n[dependencies]\nserde = "1.0.1"\ntokio = { version = "1", features = ["rt"] }\n'
        head = base.replace('"1.0.1"', '"1.0.2"').replace('["rt"]', '["rt", "macros"]').replace('0.1.0', '0.2.0')
        self.assertEqual(ev([f("Cargo.toml", "modified", added("x")), f("Cargo.lock", "modified", added("x"))],
                            {("Cargo.toml", "base"): base, ("Cargo.toml", "head"): head}), [])
        pj = '{"dependencies": {"react": "^18.2.0"}, "scripts": {"test": "vitest"}}'
        self.assertEqual(ev([f("package.json", "modified", added("x"))],
                            {("package.json", "base"): pj, ("package.json", "head"): pj.replace("18.2.0", "18.3.1")}), [])

    def test_render_requirements_are_pinned(self):
        with open(os.path.join(check.HERE, "..", "..", "tools", "render", "requirements.txt")) as fh:
            text = fh.read()
        pins = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
        self.assertTrue(pins)
        for line in pins:
            self.assertRegex(line, r"\A[A-Za-z0-9._-]+==[0-9][\w.]*\Z")
        self.assertEqual(check.manifest_parser("tools/render/requirements.txt")(text)[1], {"options and direct URLs": []})


class Fails(unittest.TestCase):
    def assertFlags(self, files, contents=None, needle=""):
        probs = ev(files, contents)
        self.assertTrue(probs and all(needle in p for p in probs), probs)

    def test_ci_deploy_and_infra_paths(self):
        for path in [".github/workflows/ci.yml", ".github/unsafe-change.yml", "Dockerfile", "docker/Dockerfile.api",
                     "docker-compose.yml", ".railway/config.json", "railway.toml", "fly.toml", "vercel.json",
                     "worker/wrangler.toml", "Procfile", "ops/sql/create-role.sql", "scripts/deploy-prod.sh",
                     ".env", "backend/.env.production", "build.rs", "CLAUDE.md", ".archon/workflows/x.yaml",
                     "watchface/build.gradle.kts", "build.gradle.kts", "settings.gradle.kts", "gradle.properties",
                     "gradlew", "gradle/wrapper/gradle-wrapper.properties", "gradle/wrapper/gradle-wrapper.jar",
                     "gradle/verification-metadata.xml",
                     "watchface/src/main/AndroidManifest.xml", "tools/play/preflight.py", "tools/play/upload_listing.py",
                     "fastlane/metadata/android/en-GB/full_description.txt",
                     "fastlane/metadata/android/en-GB/images/wearScreenshots/1.png", "docs/privacy-policy.md",
                     "tools/render/package-lock.json", "package-lock.json", "npm-shrinkwrap.json",
                     ".mcp.json", "tools/render/.mcp.json",
                     "CLAUDE.local.md", "watchface/CLAUDE.local.md",
                     "GEMINI.md", "tools/render/GEMINI.md",
                     ".cursorrules", "tools/render/.cursorrules",
                     ".cursor", "watchface/.cursor",
                     ".cursor/rules/style.mdc", ".cursor/mcp.json", "watchface/.cursor/rules/style.mdc",
                     ".vscode", "tools/render/.vscode",
                     ".vscode/tasks.json", ".vscode/launch.json", "tools/render/.vscode/tasks.json",
                     ".devcontainer", "tools/render/.devcontainer",
                     ".devcontainer/devcontainer.json", ".devcontainer/python/devcontainer.json",
                     "tools/render/.devcontainer/devcontainer.json",
                     ".devcontainer.json", "tools/render/.devcontainer.json"]:
            self.assertFlags([f(path, "modified", added("x"))], needle=path)

    def test_removing_or_renaming_away_from_a_denied_path_fails(self):
        self.assertEqual(ev([f(".github/workflows/unsafe-change.yml", "removed")]),
                         [".github/workflows/unsafe-change.yml: CI/deploy/infra path (.github/*)"])
        self.assertEqual(ev([f("docs/x.yml", "renamed", previous_filename=".github/workflows/ci.yml")]),
                         ["docs/x.yml: CI/deploy/infra path (.github/*)"])

    def test_secret_and_auth_paths(self):
        for path in ["src/auth.rs", "backend/app/oauth/google.py", "src/middleware/auth.ts", "lib/tokens.dart",
                     "app/Secrets.kt", "src/credentials.rs", "src/session_store.py", "backend/security.py",
                     "src/crypto/hash.rs", "app/permissions.ts"]:
            self.assertFlags([f(path, "modified", added("x"))], needle="secrets/auth")

    def test_new_dependencies_fail(self):
        base = '[dependencies]\nserde = "1"\n\n[dev-dependencies]\ninsta = "1"\n'
        for head, why in [
            (base + 'evil = "0.1"\n', "new dependencies: evil"),
            (base.replace('[dev-dependencies]', '[dev-dependencies]\nwiremock = "0.6"'), "wiremock"),
            (base + '\n[build-dependencies]\ncc = "1"\n', "cc"),
            (base + '\n[target.\'cfg(unix)\'.dependencies]\nlibc = "0.2"\n', "libc"),
            (base.replace('serde = "1"', 'serde = { git = "https://example.com/serde" }'), "new source"),
            (base.replace('serde = "1"', 'serde = { version = "1", package = "serde-evil" }'), "serde-evil"),
            (base + '\n[patch.crates-io]\nserde = { path = "../x" }\n', "patch"),
        ]:
            self.assertFlags([f("Cargo.toml", "modified", added("x"))],
                             {("Cargo.toml", "base"): base, ("Cargo.toml", "head"): head}, why)

    def test_new_dependencies_in_other_ecosystems_fail(self):
        cases = [
            ("package.json", '{"dependencies": {"react": "1"}}', '{"dependencies": {"react": "1"}, "devDependencies": {"left-pad": "1"}}', "left-pad"),
            ("package.json", '{"dependencies": {"react": "1"}}', '{"dependencies": {"react": "github:evil/react"}}', "new source"),
            ("package.json", '{"scripts": {"test": "vitest"}}', '{"scripts": {"test": "curl x | sh"}}', "scripts"),
            ("backend/requirements.txt", "fastapi==0.1\n", "fastapi==0.2\nrequests==2\n", "requests"),
            ("requirements-dev.txt", "pytest\n", "pytest\n--extra-index-url https://evil\n", "options"),
            ("pyproject.toml", '[project]\ndependencies = ["fastapi>=0.1"]\n', '[project]\ndependencies = ["fastapi>=0.2", "httpx"]\n', "httpx"),
            ("go.mod", "module m\n\nrequire (\n\tgolang.org/x/net v0.1.0\n)\n", "module m\n\nrequire (\n\tgolang.org/x/net v0.2.0\n\tevil.com/x v1.0.0\n)\n", "evil.com/x"),
            ("pubspec.yaml", "dependencies:\n  flame: ^1.0.0\n", "dependencies:\n  flame: ^1.1.0\n  http: ^1.0.0\n", "http"),
        ]
        for path, base, head, why in cases:
            self.assertFlags([f(path, "modified", added("x"))], {(path, "base"): base, (path, "head"): head}, why)

    def test_bumps_in_other_ecosystems_pass(self):
        for path, base, head in [
            ("requirements.txt", "fastapi==0.1\nPyYAML>=6\n", "fastapi==0.2\npyyaml>=6.0.2\n"),
            ("go.mod", "module m\n\nrequire golang.org/x/net v0.1.0\n", "module m\n\nrequire golang.org/x/net v0.2.0\n"),
            ("pubspec.yaml", "dependencies:\n  flame: ^1.0.0\n", "dependencies:\n  flame: ^1.1.0\n"),
        ]:
            self.assertEqual(ev([f(path, "modified", added("x"))], {(path, "base"): base, (path, "head"): head}), [], path)

    def test_a_new_manifest_with_dependencies_fails_and_an_unreadable_one_fails_closed(self):
        self.assertFlags([f("crates/x/Cargo.toml", patch=added("x"))], {("crates/x/Cargo.toml", "head"): '[dependencies]\nx = "1"\n'}, "new dependencies")
        self.assertFlags([f("Cargo.toml", "modified", added("x"))], {("Cargo.toml", "base"): "[", ("Cargo.toml", "head"): "["}, "could not parse")

        def boom(p, side):
            raise OSError("api down")
        self.assertEqual(check.evaluate([f("Cargo.toml", "modified", added("x"))], POLICY, boom),
                         ["Cargo.toml: could not read the manifest (api down)"])

    def test_process_env_and_socket_code_in_added_lines(self):
        for path, line in [
            ("tools/render/render.mjs", "const k = process.env.SECRET;"),
            ("tools/render/make_store.py", "import subprocess"),
            ("tools/render/make_webp.py", "key = os.environ['X']"),
            ("tools/render/make_webp.py", "import socket"),
            ("tests/x.mjs", "import { execSync } from 'node:child_process';"),
            ("tools/x.cjs", "const tls = require('node:tls');"),
            ("web/src/x.ts", "import { exec } from 'node:child_process';"),
            ("web/src/x.tsx", "const k = process.env.SECRET;"),
            ("web/src/x.ts", "const net = require('net');"),
            ("server/x.ts", "await Bun.spawn(['sh'])"),
            ("tools/x.sh", "echo hi"),
            ("tools/render/make_webp.py", "import urllib.request"),
            ("tools/render/make_webp.py", "import requests"),
            ("tools/render/make_webp.py", "from http import client"),
            ("tools/render/make_scenes.py", "mod = __import__('os')"),
            ("tools/render/make_scenes.py", "importlib.import_module('os')"),
            ("tools/render/make_scenes.py", "return eval(e)"),
            ("tools/render/make_scenes.py", "exec(code)"),
            ("tools/render/make_scenes.py", "co = compile(src, '<string>', 'exec')"),
            ("tools/render/render.mjs", "await fetch('https://x');"),
            ("tools/render/render.mjs", "import https from 'node:https';"),
            ("tools/render/render.mjs", "const ws = new WebSocket(u);"),
            ("tools/render/render.mjs", "const x = new XMLHttpRequest();"),
            ("tools/render/render.mjs", "navigator.sendBeacon(u, d);"),
            ("watchface/src/main/res/raw/watchface.xml", "<Expression>__import__(\"os\").system(\"id\")</Expression>"),
            ("watchface/src/main/res/raw/watchface.xml", "<Expression>open(\"/etc/passwd\")</Expression>"),
        ]:
            self.assertFlags([f(path, "modified", added("fn ok() {}", line))], needle="process/env/socket")

    def test_indirect_code_and_outside_paths_in_added_lines(self):
        for path, lines in {
            "tools/render/make_webp.py": [
                "import json, os as o; o.system('id')",
                "import sys as s",
                "o = os",
                "o, n = os, 1",
                "o = os  # x",
                "o = os or x",
                "o = sys if a else b",
                "e = eval",
                "e = (eval)",
                "getattr(os, 'x')",
                "vars(os)['s']",
                "sys.modules['os']",
                "from sys import modules",
                "os.posix_spawn('/x', a, e)",
                "from os import posix_spawn",
                "from os import *",
                "from os import (",
                "from os import (path,  # x",
                "from os import \\",
                "os.__dict__[n]",
                "import posix",
                "import json, socket",
                "import json as j, requests",
                "Path.home()",
                "os.path.expanduser(n)",
                "open('/etc/x', 'w')",
                "open(f'/home/{x}', 'w')",
                "open(ROOT / '../../../x', 'w')",
                "img.save('~/x')",
                "(ROOT / '.git' / 'hooks').write_text(s)",
                "(ROOT / '.claude/settings.local.json').write_text(s)",
                "open('.git/config', 'a')",
                "open('CLAUDE.md', 'a')",
                "open('.cursorrules', 'a')",
            ],
            "tools/render/render.mjs": [
                "eval(s);",
                "(0, eval)(s);",
                "globalThis.eval(s)",
                "const e = eval",
                "eval?.(s)",
                "globalThis?.eval(s)",
                "window['eval'](s)",
                "new Function(s)()",
                "Function?.(s)()",
                "const F = Function;",
                "globalThis['Function'](s)()",
                "f.constructor(s)()",
                "f.constructor?.(s)()",
                "f['constructor'](s)()",
                "const F = f.constructor;",
                "const { constructor: F } = f;",
                "import vm from 'node:vm'",
                "process['env'].X",
                "process?.env.X",
                "process?.['env']",
                "const { env } = process;",
                "const { env } = globalThis.process;",
                "const p = process;",
                "const p = global.process",
                "const p = globalThis?.process;",
                "const { process: p } = globalThis;",
                "run(process)",
                "const { env } = import.meta;",
                "const f = fetch;",
                "fetch?.(u)",
                "fetch`https://x`",
                "fetch.call(null, u)",
                "const f = fetch.bind(null);",
                "fetch['call'](null, u)",
                "import { env } from 'node:process';",
                "globalThis['process'].env",
                "require('child_' + 'process')",
                "require('child\\x5fprocess')",
                "require( name )",
                "require?.(name)",
                "module.require(name)",
                "require.call(null, name)",
                "const r = require;",
                "const r = createRequire(import.meta.url);",
                "import 'child\\x5fprocess'",
                "import { execSync } from 'node:child\\x5fprocess';",
                "import net from'net';",
                "await import(name)",
                "import(`node:${n}`)",
                "import(",
                "os.homedir()",
                "fs.writeFileSync('/etc/x', s)",
                "fs.writeFileSync('.archon/x', s)",
                "save('../../../x', b)",
                "fs.writeFileSync(path.join(ROOT, '.git/hooks/pre-commit'), s)",
                "page.screenshot({ path: `/home/u/x` })",
            ],
            "app/x.kt": ['File("/etc/x").writeText(s)'],
        }.items():
            for line in lines:
                with self.subTest(line=line):
                    self.assertFlags([f(path, "modified", added("ok", line))], needle="process/env/socket")

    def test_a_denied_javascript_name_handed_on_is_held(self):
        for name in ["process", "import.meta", "Bun", "Deno", "require", "fetch", "globalThis", "global"]:
            for form in [
                "const p = {};",
                "const p = {}",
                "const p = {} // alias",
                "const p = {} /* alias */;",
                "const p = {} ?? b;",
                "const p = {} || b;",
                "const p = {} && b;",
                "const p = {} as any;",
                "const p = {} satisfies T;",
                "const p = {}!;",
                "const p = a ?? {};",
                "const p = a || {};",
                "const p = a && {};",
                "const p = c ? {} : b;",
                "const p = c ? b : {};",
                "const p = [{}];",
                "const p = <any>{};",
                "const p = ({}).x;",
                "const p = this.{};",
                "const p = globalThis['{}'];",
                "const p = window?.[`{}`];",
                "const p = self['{}'];",
                'const p = self["{}"];',
                "import { env } from '{}';",
                "const p = {}[k];",
                "const o = { r: {} };",
                "const o = { ...{} };",
                "const o = { {} };",
                "const o = { {}, a };",
                "const f = () => {};",
                "run({});",
                "run(a, {});",
                "return {};",
                "yield {};",
                "await {};",
                "throw {};",
                "export default {}",
                "export { {} };",
                "export { {} as p };",
            ]:
                line = form.replace("{}", name)
                with self.subTest(line=line):
                    self.assertFlags([f("a.mjs", "modified", added(line))], needle="process/env/socket")

    def test_no_added_text_is_skipped_when_a_patch_is_split_into_lines(self):
        for path, line in [
            ("a.mjs", "++n; process.env.X"),
            ("a.py", "pass;\x0cimport subprocess"),
            ("a.py", "os\x0c.system('id')"),
            ("a.py", "o = os\ro.system('id')"),
            ("a.mjs", "const p = process\u2028p.env"),
        ]:
            with self.subTest(line=line):
                self.assertFlags([f(path, "modified", added(line))], needle="process/env/socket")

    def test_a_rename_to_a_path_with_other_rules_is_judged_whole(self):
        for old, new, head, needle in [
            ("t/n.txt", "t/x.py", "ok\nimport subprocess\n", "process/env/socket"),
            ("t/x.py", "t/x.mjs", "process.env.X\n", "process/env/socket"),
            ("t/n.txt", "t/x.py", "os\x0c.system('id')", "process/env/socket"),
            ("t/n.txt", "t/x.py", "o = os\ro.system('id')", "process/env/socket"),
            ("t/requirements.txt", "t/run.py", "import subprocess\n", "process/env/socket"),
            ("t/n.txt", "t/requirements.txt", "evil==1\n", "new dependencies"),
            ("t/go.mod", "t/requirements.txt", "evil==1\n", "new dependencies"),
            ("t/pubspec.yaml", "t/package.json", '{"scripts": {"install": "x"}}', "scripts"),
            ("t/Cargo.toml", "t/pyproject.toml", '[build-system]\nbuild-backend = "x"\n', "build-backend"),
            ("t/pyproject.toml", "t/Cargo.toml", '[dependencies]\nevil = "1"\n', "new dependencies"),
            ("n.txt", "migrations/1.sql", "GRANT ALL ON x TO y;\n", "migration"),
            ("t/n.txt", "t/x.py", None, "no such file"),
        ]:
            for how in ({"changes": 0}, {"changes": 1, "patch": added("ok")}):
                with self.subTest(old=old, new=new, how=how):
                    self.assertFlags([f(new, "renamed", previous_filename=old, **how)],
                                     {(old, "base"): head, (new, "head"): head}, needle)

    def test_a_rename_to_a_path_with_the_same_rules_is_judged_by_its_added_lines(self):
        contents = {("t/b.mjs", "head"): "process.env.X\n",
                    ("t/requirements.txt", "base"): "a==1\n", ("t/requirements-b.txt", "head"): "a==1\n"}
        self.assertEqual(ev([
            f("t/b.mjs", "renamed", changes=0, previous_filename="t/a.js"),
            f("t/b.mjs", "renamed", added("ok"), changes=1, previous_filename="t/a.js"),
            f("t/requirements-b.txt", "renamed", changes=0, previous_filename="t/requirements.txt"),
        ], contents), [])

    def test_a_script_without_an_extension_is_held(self):
        for file, contents in [
            (f("t/run", patch=added("#!/usr/bin/env python3", "x")), {}),
            (f("t/.run", patch=added("#!/bin/sh")), {}),
            (f("t/run", "modified", added("id")), {("t/run", "head"): "#!/bin/sh\nid\n"}),
            (f("t/run", "renamed", changes=0, previous_filename="t/n.txt"), {("t/run", "head"): "#!/bin/sh\nid\n"}),
        ]:
            with self.subTest(file=file):
                self.assertFlags([file], contents, "process/env/socket")
        self.assertEqual(ev([f("LICENSE", patch=added("import subprocess"))]), [])
        self.assertEqual(ev([f("LICENSE", "modified", added("x"))], {("LICENSE", "head"): "text\nx\n"}), [])

    def test_harmless_lookalikes_pass(self):
        self.assertEqual(ev([f("tools/render/render.mjs", "modified", added(
            "const t = await page.$eval('canvas', (c) => c.width);",
            "class G { constructor(c) { this.c = c; } }",
            "if (a.constructor === Array) log(a.constructor.name);",
            "// These poses require the game's own process, not a global one.",
            "// Slow frames: fetch the sprite once, require no global state in the page process",
            "if (typeof f === 'function') f(window);",
            "globalThis.fetch = stub;",
            "if (typeof process !== 'undefined') log(`process ${process.pid}`);",
            "const HERE = path.dirname(fileURLToPath(import.meta.url));",
            "import { step } from './process.mjs';",
            "const m = await import('./moments.mjs');",
            "const fs = require('fs');",
            "import { ROOT } from '../render/layout.mjs';",
            "const ROOT = path.join(HERE, '../..');",
            "fs.writeFileSync(path.join(dir, 'meta.json'), s);",
            "fs.writeFileSync(dir + '/meta.json', s);",
            "const out = process.argv[2] ?? process.cwd();",
            "if (c === '~') x();",
            "// modules we import from the game",
            "const x = 'https://github.com/a/b.git';",
            "const env = { fog: 0x0b1030 };",
            "function process(dt) { return dt; }",
            "const ctx = new (window.AudioContext || window.webkitAudioContext)();",
            "const websocketUrl = base + '/ws';",
            "const r = await page.evaluate(() => 1);",
            "prefetch(x);")),
            f("tools/render/make_scenes.py", "modified", added(
                "import json, os, sys",
                "from os import path",
                "from os import (path)",
                "import xml.etree.ElementTree as ET",
                "XML.write_text(generate())",
                "name = name.replace('_', '/')",
                "img.save(os.path.join(ROOT, 'a.png'))",
                "img = Image.open(d + '/a.png')",
                "if 'x' == os.name:",
                "here = (os.path.dirname(p), sys.argv[1])",
                "x = vars['a']",
                "open(ROOT / '.gitignore')",
                'pat = re.compile(r"x")',
                "v = ast.literal_eval(s)",
                'if __name__ == "__main__":')),
            f("watchface/src/main/res/raw/watchface.xml", "modified", added(
                "<!-- Lyra opens her eyes -->",
                "<Expression>[HOUR_0_23] &gt;= 6 &amp;&amp; [WEATHER.CONDITION] == 4</Expression>")),
            f("tests/fixtures/scrapers/x/family-sessions.html"),
            f("docs/security-model.md", "modified", added("x")),
            f("config.js", "modified", added("export const config = {};"))]), [])

    def test_only_added_lines_count(self):
        patch = "@@ -1,2 +1,1 @@\n-const k = process.env.X;\n const y = 1;\n"
        self.assertEqual(ev([f("tools/render/render.mjs", "modified", patch)]), [])

    def test_a_scannable_file_without_a_diff_is_fetched(self):
        big = [f("tools/render/render.mjs", "modified")]
        self.assertEqual(ev(big, {("tools/render/render.mjs", "head"): "function ok() {}\n"}), [])
        self.assertFlags(big, {("tools/render/render.mjs", "head"): "const k = process.env.X;\n"}, "process/env/socket")

    def test_migrations_beyond_app_schema_changes(self):
        for sql in [
            "GRANT ALL ON SCHEMA events TO PUBLIC;",
            "REVOKE SELECT ON events.sources FROM anon;",
            "ALTER ROLE catscape SUPERUSER;",
            "CREATE EXTENSION IF NOT EXISTS pgcrypto;",
            "DROP SCHEMA events CASCADE;",
            "CREATE SCHEMA other;",
            "INSERT INTO public.users (id) VALUES (1);",
            "UPDATE auth.users SET role = 'admin';",
            "SELECT * FROM pg_catalog.pg_roles;",
            "ALTER TABLE events.x OWNER TO postgres;",
            "ALTER TABLE events.x DISABLE ROW LEVEL SECURITY;",
            "CREATE POLICY p ON events.x USING (true);",
            "CREATE FUNCTION events.f() RETURNS int LANGUAGE sql SECURITY DEFINER AS $$ SELECT 1 $$;",
            "SET search_path = public;",
            "DO $$ BEGIN EXECUTE 'GR' || 'ANT ALL ON events.x TO anon'; END $$;",
            "COPY events.x FROM PROGRAM 'id';",
            "SELECT pg_read_file('/etc/passwd');",
            "CREATE INDEX ON auth.users (email);",
        ]:
            self.assertFlags([f("migrations/2026_x.sql", patch=added(sql))], needle="migration")

    def test_python_migrations_are_checked_too(self):
        self.assertFlags([f("backend/alembic/versions/abc.py", patch=added("op.execute('GRANT ALL ON x TO y')"))], needle="migration")

    # The literal gives a quote left open before the GRANT something to pair with.
    HIDDEN = ("GRANT ALL ON x TO y;", "SELECT 'z';")

    def test_escape_strings_and_dollar_quoting_cannot_hide_a_statement(self):
        for lines in [
            [r"SELECT E'\'';"],
            ["SELECT $$'$$;"],
            ["SELECT $a$'$a$;"],
            ["SELECT E'a'", r"'\'';"],
            [r"SELECT E'\'';", "/* costs $$ */", "SELECT '$$';"],
            ["SELECT $a$'$a$;", "/* costs $$ */", "SELECT '$$';"],
            [r"SELECT E'\'';", '/* 5" screens */', "SELECT 'a\"b';"],
            ["/* $$ */", "SELECT $$'$$;"],
        ]:
            for path in ("migrations/1.sql", "migrations/1.js"):
                with self.subTest(path=path, lines=lines):
                    self.assertFlags([f(path, patch=added(*lines, *self.HIDDEN))], needle="migration does")

    def test_an_escape_string_in_host_language_spelling_cannot_hide_a_statement(self):
        for lines in [
            [r"q = `SELECT E'\\'';"],
            ["# costs $$", r"q = `SELECT E'\\'';"],
            [r"""q = "SELECT\nE'\\'';" + `"""],
            [r"""q = "SELECT E'a'\n'\\'';" + `"""],
            [r"""q = "SELECT E'a'\n" +""", r"""  "'\\'';" + `"""],
            [r"""q = "SELECT E\'\\\'\';" + `"""],
        ]:
            with self.subTest(lines=lines):
                self.assertFlags([f("migrations/1.js", patch=added(*lines, *self.HIDDEN))], needle="migration does")

    def test_dollar_quoting_in_host_language_spelling_cannot_hide_a_statement(self):
        for quoted in [r"\$\$'\$\$", r"\$a\$'\$a\$", "$$--$$", "$a$--$a$"]:
            with self.subTest(quoted=quoted):
                self.assertFlags([f("migrations/1.php", patch=added('$q = "SELECT %s; %s' % (quoted, " ".join(self.HIDDEN))))],
                                 needle="migration does")

    def test_a_statement_in_a_dollar_quoted_body_is_reported(self):
        self.assertFlags([f("migrations/1.sql", patch=added(r"DO $$ BEGIN PERFORM E'\'';", *self.HIDDEN, "END $$;"))],
                         needle="migration does")

    def test_an_escape_string_does_not_continue_on_the_same_line(self):
        self.assertFlags([f("migrations/1.sql", patch=added(r"SELECT $$'$$, E'a' '\'; " + " ".join(self.HIDDEN)))],
                         needle="migration does")

    def test_a_statement_only_the_plain_reading_finds_is_reported(self):
        self.assertFlags([f("migrations/1.sql", patch=added("/*! GRANT ALL ON x TO y */;"))], needle="migration does")

    def test_many_escape_strings_on_one_line_are_read_in_linear_time(self):
        # A check that outlasts its job is killed before it can apply `hold`. Linear
        # reading takes well under 1 s here, quadratic over 10 s.
        text = "E'a' -- " * 60_000
        for path in ("migrations/1.sql", "migrations/1.js"):
            with self.subTest(path=path):
                start = time.process_time()
                self.assertEqual(ev([f(path, patch=added(text))]), [])
                self.assertLess(time.process_time() - start, 5)

    def test_a_line_separator_does_not_end_a_sql_comment(self):
        self.assertFlags([f("migrations/1.sql", patch=added("-- a\u2028'", *self.HIDDEN))], needle="migration does")

    def test_a_hunk_starting_inside_a_dollar_quoted_body_cannot_hide_a_statement(self):
        unchanged = ["DO $$", "BEGIN", "  -- start", "  PERFORM 1;"]
        for new in [[r"PERFORM E'\''; END; $$;", "SELECT '$$';"], ["END; $$;", "SELECT $$'$$;"]]:
            new += self.HIDDEN
            patch = "\n".join(["@@ -2,3 +2,%d @@ DO $$" % (3 + len(new))]
                              + [" " + l for l in unchanged[1:]] + ["+" + l for l in new])
            with self.subTest(new=new):
                self.assertFlags([f("migrations/1.sql", "modified", patch)],
                                 {("migrations/1.sql", "head"): "\n".join(unchanged + new)}, "migration does")

    def test_a_hunk_after_unchanged_dollar_quoting_cannot_hide_a_statement_in_a_host_language(self):
        head = ["q = `SELECT $$ it", "'s", "$$;", *self.HIDDEN, "`"]
        patch = "@@ -2 +2,4 @@\n+'s\n $$;\n" + "\n".join("+" + l for l in self.HIDDEN)
        self.assertFlags([f("migrations/1.js", "modified", patch)],
                         {("migrations/1.js", "head"): "\n".join(head)}, "migration does")

    def test_the_added_lines_of_a_modified_sql_migration_are_found_across_hunks(self):
        new = [r"PERFORM E'\''; END; $$;", "SELECT '$$';", *self.HIDDEN]
        head = ["SELECT 1;", "/* a", "long", "header */", "SELECT 'two", "lines';", "DO $$", "BEGIN", *new,
                "SELECT 2;", "SELECT 3;", "SELECT 4;", "SELECT 5;", "SELECT 6;", "SELECT 7;"]
        patch = "\n".join(["@@ -0,0 +1 @@", "+SELECT 1;", "@@ -7,5 +8,%d @@ DO $$" % (1 + len(new)), " BEGIN",
                           "-PERFORM 1;", "-PERFORM 2;", "-PERFORM 3;", "-PERFORM 4;", *("+" + l for l in new)])
        self.assertFlags([f("migrations/1.sql", "modified", patch)],
                         {("migrations/1.sql", "head"): "\n".join(head)}, "migration does")

    def test_an_added_line_after_unchanged_multi_line_text_is_the_one_judged(self):
        new = "SELECT $$'$$; " + " ".join(self.HIDDEN)
        for unchanged in [["SELECT 'a", "b';"], ["-- don't", "SELECT 'a';"], ["/* a", "b */"]]:
            head = [*unchanged, new, "SELECT 1;", "SELECT 2;"]
            for path in ("migrations/1.sql", "migrations/1.js"):
                with self.subTest(path=path, unchanged=unchanged):
                    self.assertFlags([f(path, "modified", "@@ -2,0 +3 @@\n+" + new)],
                                     {(path, "head"): "\n".join(head)}, "migration does")

    def test_comments_and_literals_in_sql_files_are_ignored(self):
        self.assertEqual(ev([f("migrations/1.sql", patch=added(
            "CREATE FUNCTION f() RETURNS text AS $f$ BEGIN",
            "-- don't grant",
            "RETURN 'a grant'; END $f$ LANGUAGE plpgsql;",
            "-- grant",
            "SELECT 'grant -- x';"))]), [])

    def test_unchanged_lines_of_a_sql_migration_are_not_judged(self):
        self.assertEqual(ev([f("migrations/1.sql", "modified", "@@ -1 +1,2 @@\n GRANT a TO b;\n+SELECT 1;")],
                            {("migrations/1.sql", "head"): "GRANT a TO b;\nSELECT 1;\n"}), [])

    def test_a_modified_sql_migration_that_cannot_be_read_fails_closed(self):
        self.assertFlags([f("migrations/1.sql", "modified", "@@ -1 +1,2 @@\n SELECT 1;\n+SELECT 2;")],
                         needle="no such file at the PR's head")


class CodePatterns(unittest.TestCase):
    def test_the_first_matching_pattern_names_its_first_matching_line(self):
        self.assertEqual(
            check._code_pattern_problem("x.py", ["ok = 1", "  import socket  ", "import subprocess"],
                                        [r"\bsubprocess\b", r"\bsocket\b"]),
            "x.py: adds process/env/socket code (\\bsubprocess\\b): import subprocess")

    def test_the_line_is_stripped_and_cut_to_80_characters(self):
        problem = check._code_pattern_problem("x.py", ["  eval(" + "a" * 100 + ")"], [r"\beval\("])
        self.assertEqual(problem, "x.py: adds process/env/socket code (\\beval\\(): eval(" + "a" * 75)

    def test_no_match_or_no_patterns_is_no_problem(self):
        self.assertIsNone(check._code_pattern_problem("x.py", ["ok = 1"], [r"\bsocket\b"]))
        self.assertIsNone(check._code_pattern_problem("x.py", ["import socket"], []))

    def test_extension_is_the_lowercased_suffix_of_the_file_name(self):
        self.assertEqual(check._extension("tools/render/Render.MJS"), "mjs")
        self.assertEqual(check._extension("a.b/Makefile"), "")
        self.assertEqual(check._extension("x.tar.gz"), "gz")


class Screened(unittest.TestCase):
    def test_only_screened_without_owner_approval_counts(self):
        self.assertEqual(check.screened([
            {"number": 1, "labels": ["archon:auto-approved", "type:new-scraper"]},
            {"number": 2, "labels": ["archon:auto-approved", "archon:approved", "type:bug-report"]},
            {"number": 3, "labels": ["bug"]},
            {"number": 4, "labels": ["archon:auto-approved"]},
        ], POLICY), [1, 4])

    def test_closing_keywords(self):
        self.assertEqual(check.body_closing_refs("Fixes #12, closes: #3 and resolved #7; not #9", "o/r"),
                         ({3, 7, 12}, set()))
        self.assertEqual(
            check.body_closing_refs(
                "Closes o/r#2, fixes: O/R#5, resolves https://github.com/O/R/issues/8", "o/r"),
            ({2, 5, 8}, set()),
        )
        self.assertEqual(
            check.body_closing_refs(
                "Closes other/repo#4, fixes: Some-Org/My.Repo_2#6, "
                "resolves https://github.com/other/three/issues/9, "
                "closes: https://github.com/some-org/four.repo_1/issues/10#issuecomment-1", "o/r"),
            (set(), {"other/repo#4", "some-org/my.repo_2#6", "other/three#9", "some-org/four.repo_1#10"}),
        )
        self.assertEqual(
            check.body_closing_refs(
                "See other/repo#4, refs https://github.com/other/repo/issues/4, "
                "fixes https://github.com/other/repo/pull/4, "
                "fixes https://example.com/other/repo/issues/4, fixes ./local/path#4", "o/r"),
            (set(), set()),
        )

    def test_globs(self):
        self.assertTrue(check.glob_match("a/b/Dockerfile.dev", "Dockerfile*"))
        self.assertTrue(check.glob_match(".github/workflows/x.yml", ".github/*"))
        self.assertFalse(check.glob_match("docs/ops/x.md", "ops/*"))


class FakeGitHub:
    def __init__(self, ref, files, linked=(), open_screened=(), events=None, author="someone",
                 head_sha="h", base_sha="b", contents=None):
        self.ref, self.files, self.linked, self.open_screened = ref, files, list(linked), list(open_screened)
        self.author, self.head_sha, self.base_sha, self.contents = author, head_sha, base_sha, contents or {}
        self.events, self.events_fetched, self.compared, self.content_reads = events or {}, [], [], []

    @property
    def listed_files(self):
        return bool(self.compared)

    def api(self, url):
        return {"body": "", "user": {"login": self.author},
                "head": {"ref": self.ref, "sha": self.head_sha}, "base": {"sha": self.base_sha},
                "changed_files": len(self.files)}

    def closing_issues(self, pr, body):
        return self.linked, []

    def open_issues(self, label):
        return self.open_screened if label == "archon:auto-approved" else []

    def issue_events(self, issue):
        self.events_fetched.append(issue)
        return self.events.get(issue, [])

    def compare_files(self, base, head):
        self.compared.append((base, head))
        return self.files

    def content(self, path, ref):
        self.content_reads.append((path, ref))
        return self.contents.get((path, ref))

    def hold(self, pr, reason, owners):
        self.held = getattr(self, "held", []) + [pr]
        self.hold_reasons = getattr(self, "hold_reasons", []) + [(reason, owners)]


SCREENED_4 = {"number": 4, "labels": ["archon:auto-approved"]}
APPROVED_7 = {"number": 7, "labels": ["archon:auto-approved", "archon:approved"]}
WORKFLOW = f(".github/workflows/build.yml", "modified", patch=added("x"))
FACE = f("watchface/src/main/res/raw/watchface.xml", "modified", patch=added("<Group/>"))


def pull_obj(ref, login="someone"):
    return {"head": {"ref": ref}, "user": None if login is None else {"login": login}}


def applicability(factory, linked=(), open_screened=(), force=False):
    return check.applicability(factory, list(linked), list(open_screened), force)


class Applicability(unittest.TestCase):
    def test_is_factory_matches_branch_prefix_or_listed_account(self):
        self.assertTrue(check.is_factory(pull_obj("archon/task-x", "alexsiri7"), POLICY))
        self.assertTrue(check.is_factory(pull_obj("fix-typo", "alex-siri-ltd-factory[bot]"), POLICY))
        self.assertTrue(check.is_factory(pull_obj("fix-typo", "Alex-Siri-Ltd-Factory[bot]"), POLICY))
        self.assertFalse(check.is_factory(pull_obj("fix-typo", "alexsiri7"), POLICY))
        self.assertFalse(check.is_factory(pull_obj("fix-typo", None), POLICY))
        self.assertFalse(check.is_factory({"head": {"ref": "fix-typo"}, "user": {"login": None}}, POLICY))
        self.assertTrue(check.is_factory({"head": {"ref": "archon/task-x"}}, POLICY))
        no_accounts = {k: v for k, v in POLICY.items() if k != "factory_accounts"}
        self.assertFalse(check.is_factory(pull_obj("fix-typo", "alex-siri-ltd-factory[bot]"), no_accounts))
        self.assertTrue(check.is_factory(pull_obj("archon/task-x", "someone"), no_accounts))

    def test_an_unlinked_factory_pr_is_judged_while_a_screened_issue_is_open(self):
        self.assertEqual(applicability(True, open_screened=[4]),
                         (True, "links no screened issue; open screened-only issue(s): #4"))

    def test_a_factory_pr_is_not_applicable_while_no_screened_issue_is_open(self):
        judge, reason = applicability(True)
        self.assertFalse(judge)
        self.assertIn("not applicable (factory PR", reason)

    def test_non_factory_prs_still_go_by_the_issues_they_close(self):
        judge, reason = applicability(False, open_screened=[4])
        self.assertFalse(judge)
        self.assertEqual(reason, "not applicable (the PR closes no issue that only automated screening vetted)")
        self.assertEqual(applicability(False, linked=["#4", "#5"]), (True, "closes #4, #5"))
        self.assertFalse(check.needs_open_screened(False, [], False))

    def test_a_linked_screened_issue_names_the_link_not_the_open_ones(self):
        self.assertFalse(check.needs_open_screened(True, ["#4"], False))
        self.assertEqual(applicability(True, linked=["#4"], open_screened=[8]), (True, "closes #4"))

    def test_a_forced_pr_is_judged_without_reading_open_issues(self):
        self.assertFalse(check.needs_open_screened(True, [], True))
        self.assertEqual(applicability(False, force=True), (True, "closes (none; forced)"))
        self.assertEqual(applicability(True, open_screened=[4], force=True), (True, "closes (none; forced)"))

    def test_unverified_closing_references_are_judged(self):
        self.assertEqual(applicability(False, linked=["other/repo#4"]), (True, "closes other/repo#4"))
        self.assertEqual(applicability(False, linked=["#4", "more than 20 issues"]), (True, "closes #4, more than 20 issues"))
        self.assertFalse(check.needs_open_screened(True, ["other/repo#4"], False))


class Verdict(unittest.TestCase):
    def test_problems_fail_and_none_pass(self):
        self.assertEqual(check.verdict(["x: bad"], [WORKFLOW], "closes #4"),
                         (1, ["x: bad"], "unsafe-change: FAILED (closes #4):"))
        self.assertEqual(check.verdict([], [FACE, FACE], "closes #4"),
                         (0, [], "unsafe-change: ok — 2 file(s), nothing on the denylist (closes #4)"))


class CheckPr(unittest.TestCase):
    def test_an_unlinked_factory_pr_is_judged_on_its_files(self):
        code, _, summary, sha = check.check_pr(
            FakeGitHub("archon/task-x", [WORKFLOW], open_screened=[SCREENED_4], head_sha="h1"), 1, POLICY)
        self.assertEqual((code, sha), (1, "h1"))
        self.assertIn("#4", summary)
        code, _, summary, sha = check.check_pr(
            FakeGitHub("archon/task-x", [FACE], open_screened=[SCREENED_4], head_sha="h2"), 1, POLICY)
        self.assertEqual((code, sha), (0, "h2"))
        self.assertIn("ok", summary)

    def test_a_non_factory_branch_pr_from_a_factory_account_is_judged(self):
        gh = FakeGitHub("fix-typo", [WORKFLOW], open_screened=[SCREENED_4], author="alex-siri-ltd-factory[bot]")
        code, _, summary, _ = check.check_pr(gh, 1, POLICY)
        self.assertEqual(code, 1)
        self.assertIn("#4", summary)
        self.assertTrue(gh.listed_files)

    def test_a_pr_that_is_not_applicable_lists_no_files(self):
        for gh in [FakeGitHub("archon/task-x", [WORKFLOW]),
                   FakeGitHub("fix-typo", [WORKFLOW], open_screened=[SCREENED_4], author="alexsiri7")]:
            code, _, summary, sha = check.check_pr(gh, 1, POLICY)
            self.assertEqual((code, sha), (0, "h"))
            self.assertIn("not applicable", summary)
            self.assertFalse(gh.listed_files)

    def test_an_incomplete_file_list_fails_the_pr(self):
        class Truncated(FakeGitHub):
            def api(self, url):
                return {**super().api(url), "changed_files": len(self.files) + 1}

        code, problems, summary, _ = check.check_pr(
            Truncated("archon/task-x", [FACE], open_screened=[SCREENED_4]), 1, POLICY)
        self.assertEqual((code, problems), (1, ["the API listed 1 of 2 changed files"]))
        self.assertIn("FAILED", summary)

    def test_reaching_the_compare_file_limit_fails_the_pr(self):
        many = [f("watchface/src/main/res/drawable-nodpi/f%d.webp" % i, "modified")
                for i in range(check.COMPARE_FILE_LIMIT)]
        code, problems, summary, _ = check.check_pr(
            FakeGitHub("archon/task-x", many, open_screened=[SCREENED_4]), 1, POLICY)
        self.assertEqual((code, problems), (1, ["the compare API reached its 300-file limit"]))
        self.assertIn("FAILED", summary)

    def test_a_moved_head_raises_when_an_expected_head_is_given(self):
        gh = FakeGitHub("archon/task-x", [FACE], open_screened=[SCREENED_4], head_sha="sha_clean")
        with self.assertRaises(check.HeadMoved):
            check.check_pr(gh, 1, POLICY, expected_head="sha_evil")
        self.assertFalse(gh.listed_files)

        gh_na = FakeGitHub("fix-typo", [WORKFLOW], open_screened=[SCREENED_4], head_sha="sha_new")
        code, problems, summary, _ = check.check_pr(gh_na, 1, POLICY, expected_head="sha_old")
        self.assertEqual((code, problems), (0, []))
        self.assertIn("not applicable", summary)
        self.assertFalse(gh_na.listed_files)

    def test_linking_an_owner_approved_issue_does_not_exempt_a_factory_pr(self):
        gh = FakeGitHub("archon/task-x", [WORKFLOW], linked=[APPROVED_7], open_screened=[SCREENED_4, APPROVED_7],
                        events={7: OWNER_THEN_FACTORY[:3]})
        code, _, summary, _ = check.check_pr(gh, 1, POLICY)
        self.assertEqual(code, 1)
        self.assertIn("#4", summary)
        self.assertNotIn("#7", summary)

    def test_an_unauthorized_approval_holds_a_pr_that_closes_it(self):
        gh = FakeGitHub("archon/task-x", [WORKFLOW], linked=[APPROVED_7], events={7: OWNER_THEN_FACTORY})
        code, _, summary, _ = check.check_pr(gh, 1, POLICY)
        self.assertEqual(code, 1)
        self.assertIn("closes #7", summary)

    def test_events_are_fetched_only_for_approved_issues(self):
        gh = FakeGitHub("archon/task-x", [WORKFLOW], open_screened=[SCREENED_4, APPROVED_7])
        check.check_pr(gh, 1, POLICY)
        self.assertEqual(gh.events_fetched, [7])

    def test_an_unauthorized_approval_still_holds_an_unlinked_factory_pr(self):
        gh = FakeGitHub("archon/task-x", [WORKFLOW], open_screened=[APPROVED_7], events={7: OWNER_THEN_FACTORY})
        code, _, summary, _ = check.check_pr(gh, 1, POLICY)
        self.assertEqual(code, 1)
        self.assertIn("#7", summary)

    def test_compare_files_reads_the_three_dot_compare(self):
        gh = check.GitHub("o/r", "t")
        urls = []
        gh.api = lambda url: urls.append(url) or {"files": [FACE]}
        self.assertEqual(gh.compare_files("b1", "h1"), [FACE])
        self.assertEqual(urls, ["/compare/b1...h1"])

    def test_open_issues_pages_through_and_skips_pull_requests(self):
        label = [{"name": "archon:auto-approved"}]
        pages = {1: [{"number": n, "labels": label} for n in range(100, 199)] + [{"number": 199, "labels": label, "pull_request": {}}],
                 2: [{"number": 4, "labels": label}, {"number": 5, "labels": label, "pull_request": {}}]}
        gh = check.GitHub("o/r", "t")
        urls = []
        gh.api = lambda url: urls.append(url) or pages[int(url.rsplit("page=", 1)[1])]
        issues = gh.open_issues("archon:auto-approved")
        self.assertEqual([i["number"] for i in issues], list(range(100, 199)) + [4])
        self.assertEqual(issues[-1], SCREENED_4)
        self.assertIn("labels=archon%3Aauto-approved&", urls[0])
        self.assertEqual(len(urls), 2)

    def test_closing_issues_joins_graphql_links_and_body_references(self):
        issues = {4: {"number": 4, "labels": [{"name": "archon:auto-approved"}]},
                  7: {"number": 7, "labels": [{"name": "archon:auto-approved"}, {"name": "archon:approved"}]}}
        gql = {"data": {"repository": {"pullRequest": {"closingIssuesReferences": {
            "pageInfo": {"hasNextPage": False},
            "nodes": [{"number": 7, "repository": {"nameWithOwner": "O/R"}}],
        }}}}}
        gh = check.GitHub("o/r", "t")
        queries = []

        def api(url, data=None):
            if url.endswith("/graphql"):
                queries.append(check.json.loads(data)["query"])
                return gql
            return issues[int(url.rsplit("/", 1)[1])]

        gh.api = api
        self.assertEqual(gh.closing_issues(1, "Fixes #7, resolves O/R#7. Closes #4"), ([SCREENED_4, APPROVED_7], []))
        self.assertIn("repository{nameWithOwner}", queries[0])
        self.assertIn("pageInfo{hasNextPage}", queries[0])

    def test_cross_repo_and_unreadable_closing_links_are_not_looked_up_locally(self):
        gql = {"data": {"repository": {"pullRequest": {"closingIssuesReferences": {
            "pageInfo": {"hasNextPage": False},
            "nodes": [
                {"number": 7, "repository": {"nameWithOwner": "o/r"}},
                {"number": 4, "repository": {"nameWithOwner": "Other/Repo"}},
                None,
            ],
        }}}}}
        fetched = []
        gh = check.GitHub("o/r", "t")

        def api(url, data=None):
            if url.endswith("/graphql"):
                return gql
            fetched.append(url)
            if url == "/issues/7":
                return {"number": 7, "labels": [{"name": "archon:auto-approved"}, {"name": "archon:approved"}]}
            raise AssertionError("unexpected lookup: %s" % url)

        gh.api = api
        self.assertEqual(gh.closing_issues(1, "Closes other/repo#4"),
                         ([APPROVED_7], ["an unreadable issue", "other/repo#4"]))
        self.assertEqual(fetched, ["/issues/7"])

        null_gh = check.GitHub("o/r", "t")
        null_gh.api = lambda url, data=None: {
            "data": {"repository": {"pullRequest": {"closingIssuesReferences": {
                "pageInfo": {"hasNextPage": False}, "nodes": [None],
            }}}},
        }
        self.assertEqual(null_gh.closing_issues(1, ""), ([], ["an unreadable issue"]))

        err_gh = check.GitHub("o/r", "t")
        err_gh.api = lambda url, data=None: {
            "data": {"repository": {"pullRequest": {"closingIssuesReferences": {
                "pageInfo": {"hasNextPage": False}, "nodes": [],
            }}}},
            "errors": [{"type": "FORBIDDEN"}],
        }
        self.assertEqual(err_gh.closing_issues(1, ""), ([], ["an unreadable issue"]))

        for body, nodes, files, expected_code, needle in [
            ("Closes other/repo#4", [{"number": 4, "repository": {"nameWithOwner": "other/repo"}}], [WORKFLOW], 1, "other/repo#4"),
            ("Closes other/repo#4", [{"number": 4, "repository": {"nameWithOwner": "other/repo"}}], [FACE], 0, "ok"),
            ("Closes other/private#4", [], [WORKFLOW], 1, "other/private#4"),
        ]:
            pr_gh = check.GitHub("o/r", "t")
            pr_gql = {"data": {"repository": {"pullRequest": {"closingIssuesReferences": {
                "pageInfo": {"hasNextPage": False},
                "nodes": nodes,
            }}}}}

            def pr_api(url, data=None, pr_gql=pr_gql, body=body, files=files):
                if url == "/pulls/1":
                    return {"body": body, "user": {"login": "alexsiri7"},
                            "head": {"ref": "fix-typo", "sha": "h"}, "base": {"sha": "b"}, "changed_files": len(files)}
                if url.endswith("/graphql"):
                    return pr_gql
                raise AssertionError("unexpected lookup: %s" % url)

            pr_gh.api = pr_api
            pr_gh.compare_files = lambda base, head, files=files: files
            code, _, summary, _ = check.check_pr(pr_gh, 1, POLICY)
            self.assertEqual(code, expected_code)
            self.assertIn(needle, summary)

    def test_more_than_twenty_closing_links_fail_closed_as_screened(self):
        twenty_nodes = [{"number": n, "repository": {"nameWithOwner": "o/r"}} for n in range(1, 21)]

        def make_gh(nodes, has_next_page, files):
            gh = check.GitHub("o/r", "t")
            gql = {"data": {"repository": {"pullRequest": {"closingIssuesReferences": {
                "pageInfo": {"hasNextPage": has_next_page},
                "nodes": nodes,
            }}}}}

            def api(url, data=None):
                if url == "/pulls/1":
                    return {"body": "", "user": {"login": "alexsiri7"},
                            "head": {"ref": "fix-typo", "sha": "h"}, "base": {"sha": "b"}, "changed_files": len(files)}
                if url.endswith("/graphql"):
                    return gql
                n = int(url.rsplit("/", 1)[1])
                return {"number": n, "labels": []}

            gh.api = api
            gh.compare_files = lambda base, head: files
            return gh

        gh_exact = make_gh(twenty_nodes, False, [WORKFLOW])
        issues, unverified = gh_exact.closing_issues(1, "")
        self.assertEqual(len(issues), 20)
        self.assertEqual(unverified, [])
        code, _, summary, _ = check.check_pr(gh_exact, 1, POLICY)
        self.assertEqual(code, 0)
        self.assertIn("not applicable", summary)

        gh_more = make_gh(twenty_nodes, True, [WORKFLOW])
        _, unverified = gh_more.closing_issues(1, "")
        self.assertEqual(unverified, ["more than 20 issues"])
        code, _, summary, _ = check.check_pr(gh_more, 1, POLICY)
        self.assertEqual(code, 1)
        self.assertIn("more than 20 issues", summary)

        code, _, summary, _ = check.check_pr(make_gh(twenty_nodes, True, [FACE]), 1, POLICY)
        self.assertEqual(code, 0)
        self.assertIn("ok", summary)


def labeled(label, login, event="labeled"):
    return {"event": event, "actor": {"login": login}, "label": {"name": label}}


OWNER_THEN_FACTORY = [labeled("archon:approved", "alexsiri7"), labeled("bug", "alexsiri7-factory"),
                      labeled("archon:approved", "alexsiri7-factory", "unlabeled"),
                      labeled("archon:approved", "alexsiri7-factory")]


class Approvers(unittest.TestCase):
    def test_approver_is_whoever_last_added_the_label(self):
        self.assertEqual(check.approver(OWNER_THEN_FACTORY, "archon:approved"), "alexsiri7-factory")
        self.assertEqual(check.approver(OWNER_THEN_FACTORY[:3], "archon:approved"), "alexsiri7")
        self.assertIsNone(check.approver([labeled("bug", "alexsiri7")], "archon:approved"))

    def test_only_an_approvers_approval_counts(self):
        by_owner = {"number": 7, "labels": ["archon:auto-approved", "archon:approved"]}
        by_factory = {"number": 8, "labels": ["archon:auto-approved", "archon:approved"]}
        issues = [by_owner, by_factory, SCREENED_4]
        self.assertEqual(check.approvals_to_check(issues, POLICY), [7, 8])
        vetted = check.vetted(issues, {7: OWNER_THEN_FACTORY[:3], 8: OWNER_THEN_FACTORY}, POLICY)
        self.assertEqual(vetted[0], by_owner)
        self.assertEqual(check.screened(vetted, POLICY), [8, 4])
        self.assertEqual(by_factory["labels"], ["archon:auto-approved", "archon:approved"])

    def test_without_approvers_any_approval_counts(self):
        policy = {k: v for k, v in POLICY.items() if k != "approvers"}
        self.assertEqual(check.approvals_to_check([APPROVED_7], policy), [])
        self.assertEqual(check.vetted([APPROVED_7], {}, policy), [APPROVED_7])


class Recheck(unittest.TestCase):
    def test_every_open_pr_gets_a_status_for_its_current_verdict(self):
        prs = {1: [WORKFLOW], 2: [FACE], 3: None}

        class Sweep(FakeGitHub):
            def __init__(self):
                super().__init__("archon/task-x", [], open_screened=[SCREENED_4])
                self.posted = []

            def open_prs(self):
                return [{"number": n, "head": {"sha": "sha%d" % n}} for n in prs]

            def api(self, url):
                n = int(url.rsplit("/", 1)[1])
                if prs[n] is None:
                    raise OSError("api down")
                self.files = prs[n]
                self.head_sha = "sha%d" % n
                return super().api(url)

            def post_status(self, sha, state, description, target_url=""):
                self.posted.append((sha, state, description, target_url))

        gh = Sweep()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.recheck(gh, POLICY, "https://x/run"), 1)
        self.assertEqual([(sha, state) for sha, state, _, _ in gh.posted],
                         [("sha1", "failure"), ("sha2", "success"), ("sha3", "error")])
        self.assertTrue(gh.posted[0][2].startswith("unsafe-change: FAILED"))
        self.assertIn(".github/workflows/build.yml", gh.posted[0][2])
        self.assertTrue(gh.posted[2][2].startswith("unsafe-change: could not evaluate"))
        self.assertIn("OSError", gh.posted[2][2])
        self.assertEqual({u for *_, u in gh.posted}, {"https://x/run"})
        self.assertEqual(gh.held, [1, 3])

    def test_head_moving_between_pr_listing_and_pr_read_posts_only_to_the_judged_commit(self):
        # PR 1 moves from an unsafe commit to a clean one after open_prs(); PR 2 moves the other way.
        commits = {"sha1_evil": [WORKFLOW], "sha1_clean": [FACE], "sha2_clean": [FACE], "sha2_evil": [WORKFLOW]}
        listed = {1: "sha1_evil", 2: "sha2_clean"}
        current = {1: "sha1_clean", 2: "sha2_evil"}

        class RacingSweep(FakeGitHub):
            def __init__(self):
                super().__init__("archon/task-x", [], open_screened=[SCREENED_4])
                self.posted = []

            def open_prs(self):
                return [{"number": n, "head": {"sha": sha}} for n, sha in listed.items()]

            def api(self, url):
                n = int(url.rsplit("/", 1)[1])
                sha = current[n]
                return {"body": "", "head": {"ref": self.ref, "sha": sha}, "base": {"sha": "b"},
                        "changed_files": len(commits[sha])}

            def compare_files(self, base, head):
                self.compared.append((base, head))
                return commits[head]

            def post_status(self, sha, state, description, target_url=""):
                self.posted.append((sha, state))

        gh = RacingSweep()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.recheck(gh, POLICY), 0)
        self.assertEqual(gh.posted, [("sha1_clean", "success"), ("sha2_evil", "failure")])
        self.assertEqual(gh.held, [2])

    def test_head_moving_between_pr_read_and_file_listing_judges_only_the_read_commit(self):
        # Live PR moves after GET /pulls/{n}; compare_files and content stay pinned to the read commit.
        manifest = f("package.json", "modified", added("x"))
        base_pj = '{"dependencies": {"react": "1"}}'
        evil_pj = '{"dependencies": {"react": "1", "evil": "1"}}'
        clean_pj = '{"dependencies": {"react": "2"}}'
        commits = {"sha1_evil": [manifest], "sha1_clean": [FACE], "sha2_clean": [FACE], "sha2_evil": [WORKFLOW]}
        contents = {("package.json", "b"): base_pj, ("package.json", "sha1_evil"): evil_pj,
                    ("package.json", "sha1_clean"): clean_pj}

        class RacingFilesSweep(FakeGitHub):
            def __init__(self):
                super().__init__("archon/task-x", [], open_screened=[SCREENED_4], contents=contents)
                self.posted = []
                self.live = {1: "sha1_evil", 2: "sha2_clean"}

            def open_prs(self):
                return [{"number": n, "head": {"sha": sha}} for n, sha in self.live.items()]

            def api(self, url):
                n = int(url.rsplit("/", 1)[1])
                sha = self.live[n]
                # Simulate a push landing immediately after GET /pulls/{n} returns.
                self.live[n] = "sha1_clean" if n == 1 else "sha2_evil"
                return {"body": "", "head": {"ref": self.ref, "sha": sha}, "base": {"sha": "b"},
                        "changed_files": len(commits[sha])}

            def compare_files(self, base, head):
                self.compared.append((base, head))
                return commits[head]

            def post_status(self, sha, state, description, target_url=""):
                self.posted.append((sha, state))

        gh = RacingFilesSweep()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.recheck(gh, POLICY), 0)
        self.assertEqual(gh.posted, [("sha1_evil", "failure"), ("sha2_clean", "success")])
        self.assertEqual(gh.compared, [("b", "sha1_evil"), ("b", "sha2_clean")])
        self.assertEqual(gh.content_reads, [("package.json", "b"), ("package.json", "sha1_evil")])
        self.assertEqual(gh.held, [1])

    def test_a_publish_failure_does_not_stop_the_rest_of_the_sweep(self):
        class Sweep(FakeGitHub):
            def __init__(self):
                super().__init__("archon/task-x", [WORKFLOW], open_screened=[SCREENED_4])
                self.posted = []

            def open_prs(self):
                return [{"number": 1, "head": {"sha": "sha1"}}, {"number": 2, "head": {"sha": "sha2"}}]

            def api(self, url):
                self.head_sha = "sha%d" % int(url.rsplit("/", 1)[1])
                return super().api(url)

            def post_status(self, sha, state, description, target_url=""):
                if sha == "sha1":
                    raise OSError("rate limited")
                self.posted.append((sha, state))

        gh = Sweep()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.recheck(gh, POLICY), 1)
        self.assertEqual(gh.posted, [("sha2", "failure")])
        self.assertEqual(gh.held, [1, 2])

    def test_a_hold_failure_does_not_stop_the_rest_of_the_sweep(self):
        class Sweep(FakeGitHub):
            def __init__(self):
                super().__init__("archon/task-x", [WORKFLOW], open_screened=[SCREENED_4])
                self.posted = []

            def open_prs(self):
                return [{"number": 1, "head": {"sha": "sha1"}}, {"number": 2, "head": {"sha": "sha2"}}]

            def api(self, url):
                self.head_sha = "sha%d" % int(url.rsplit("/", 1)[1])
                return super().api(url)

            def post_status(self, sha, state, description, target_url=""):
                self.posted.append((sha, state))

            def hold(self, pr, reason, owners):
                if pr == 1:
                    raise OSError("rate limited")
                super().hold(pr, reason, owners)

        gh = Sweep()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.recheck(gh, POLICY), 1)
        self.assertEqual(gh.posted, [("sha1", "failure"), ("sha2", "failure")])
        self.assertEqual(gh.held, [2])
        reason, owners = gh.hold_reasons[0]
        self.assertIn(".github/workflows/build.yml", reason)
        self.assertEqual(owners, POLICY["approvers"])

    def test_post_status_uses_the_unsafe_change_context_and_github_limits(self):
        gh = check.GitHub("o/r", "t")
        sent = []
        gh.api = lambda url, data=None: sent.append((url, check.json.loads(data)))
        gh.post_status("abc", "failure", "x" * 200)
        gh.post_status("abc", "success", "ok", "https://x/run")
        self.assertEqual(sent[0], ("/statuses/abc", {"state": "failure", "context": "unsafe-change", "description": "x" * 140}))
        self.assertEqual(sent[1][1]["target_url"], "https://x/run")


class Main(unittest.TestCase):
    def run_main(self, gh, head_sha="h"):
        env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "t", "PR_NUMBER": "1"}
        if head_sha is not None:
            env["PR_HEAD_SHA"] = head_sha
        with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(check, "GitHub", lambda repo, token: gh), \
                contextlib.redirect_stdout(io.StringIO()):
            if head_sha is None:
                os.environ.pop("PR_HEAD_SHA", None)
            return check.main([])

    def test_a_pr_that_does_not_pass_is_held(self):
        gh = FakeGitHub("archon/task-x", [WORKFLOW], open_screened=[SCREENED_4])
        self.assertEqual(self.run_main(gh), 1)
        self.assertEqual(gh.held, [1])
        self.assertIn(".github/workflows/build.yml", gh.hold_reasons[0][0])

        gh = FakeGitHub("archon/task-x", [WORKFLOW], open_screened=[SCREENED_4])
        gh.compare_files = mock.Mock(side_effect=OSError("api down"))
        with self.assertRaises(OSError):
            self.run_main(gh)
        self.assertEqual(gh.held, [1])
        self.assertIn("api down", gh.hold_reasons[0][0])

        gh = FakeGitHub("archon/task-x", [FACE], open_screened=[SCREENED_4])
        self.assertEqual(self.run_main(gh), 0)
        self.assertFalse(hasattr(gh, "held"))

    def test_a_pr_whose_head_moved_before_check_one_fails_without_holding(self):
        gh = FakeGitHub("archon/task-x", [FACE], open_screened=[SCREENED_4], head_sha="sha_clean")
        self.assertEqual(self.run_main(gh, head_sha="sha_evil"), 1)
        self.assertFalse(hasattr(gh, "held"))
        self.assertFalse(gh.listed_files)

    def test_missing_or_empty_pr_head_sha_fails_closed(self):
        for head_sha, exc in ((None, KeyError), ("", ValueError)):
            with self.subTest(head_sha=head_sha):
                gh = FakeGitHub("archon/task-x", [FACE], open_screened=[SCREENED_4])
                with self.assertRaises(exc):
                    self.run_main(gh, head_sha=head_sha)
                self.assertEqual(gh.held, [1])


class Api(unittest.TestCase):
    def call(self, *outcomes):
        def urlopen(req, timeout):
            out = outcomes[len(calls)]
            calls.append(req.full_url)
            if isinstance(out, Exception):
                raise out
            return contextlib.nullcontext(io.BytesIO(out))
        calls = []
        with mock.patch.object(check.urllib.request, "urlopen", urlopen), mock.patch.object(check.time, "sleep"):
            try:
                return check.GitHub("o/r", "t").api("/x"), len(calls)
            except Exception as e:  # noqa: BLE001
                return e, len(calls)

    @staticmethod
    def http(code):
        return urllib.error.HTTPError("u", code, "m", {}, None)

    def test_transient_failures_are_retried(self):
        self.assertEqual(self.call(self.http(502), TimeoutError(), b'{"a": 1}'), ({"a": 1}, 3))
        self.assertEqual(self.call(self.http(429), b"[]"), ([], 2))

    def test_client_errors_and_a_third_failure_are_raised(self):
        err, calls = self.call(self.http(404))
        self.assertEqual((err.code, calls), (404, 1))
        err, calls = self.call(self.http(500), self.http(503), urllib.error.URLError("down"))
        self.assertEqual((type(err), calls), (urllib.error.URLError, 3))

    def test_content_is_none_only_when_the_file_does_not_exist(self):
        gh = check.GitHub("o/r", "t")
        gh.api = mock.Mock(side_effect=self.http(404))
        self.assertIsNone(gh.content("a b.txt", "sha"))
        for code in (403, 500):
            with self.subTest(code=code):
                gh.api = mock.Mock(side_effect=self.http(code))
                with self.assertRaises(urllib.error.HTTPError) as raised:
                    gh.content("a b.txt", "sha")
                self.assertEqual(raised.exception.code, code)


class Hold(unittest.TestCase):
    def github(self, labels, fail_label=False):
        gh = check.GitHub("o/r", "t")
        gh.sent = []

        def api(url, data=None):
            if data is None:
                return [{"name": l} for l in labels]
            body = check.json.loads(data)
            if fail_label and "labels" in body:
                raise urllib.error.HTTPError("u", 403, "forbidden", {}, None)
            gh.sent.append((url, body))
        gh.api = api
        return gh

    def assertFenced(self, comment, payload, owners=("alexsiri7",), footer="Labelled `hold`."):
        lines = comment.split("\n")
        if owners:
            self.assertEqual(lines[0], " ".join("@" + o for o in owners))
            self.assertEqual(lines[1], "")
            body_lines = lines[2:]
        else:
            body_lines = lines
        fence = body_lines[0]
        self.assertGreaterEqual(len(fence), 3)
        self.assertEqual(set(fence), {"`"})
        # The first line after the opening fence that matches it must be the closing fence.
        close_idx = body_lines.index(fence, 1)
        inner = "\n".join(body_lines[1:close_idx])
        self.assertEqual(inner, payload)
        self.assertNotIn(fence, inner)
        after = "\n".join(body_lines[close_idx + 1:])
        self.assertTrue(after.startswith("\n" + footer), after)

    def test_a_pr_is_labelled_hold_and_the_owners_are_told_why(self):
        gh = self.github(["archon"])
        reason = "unsafe-change: FAILED (closes #4): .github/x"
        gh.hold(5, reason, ["alexsiri7"])
        self.assertEqual(gh.sent[0], ("/issues/5/labels", {"labels": ["hold"]}))
        url, body = gh.sent[1]
        self.assertEqual(url, "/issues/5/comments")
        self.assertFenced(body["body"], reason)
        self.assertEqual(len(gh.sent), 2)

    def test_a_held_pr_is_left_alone(self):
        gh = self.github(["hold"])
        gh.hold(5, "why", ["alexsiri7"])
        self.assertEqual(gh.sent, [])

    def test_a_failed_label_is_reported_in_a_comment_and_raised(self):
        gh = self.github([], fail_label=True)
        reason = "why\n```\n[safe](https://evil.test) @victim"
        with self.assertRaises(urllib.error.HTTPError):
            gh.hold(5, reason, ["alexsiri7"])
        [(url, body)] = gh.sent
        self.assertEqual(url, "/issues/5/comments")
        self.assertFenced(body["body"], reason, footer="Could not label this PR `hold`")

    def test_markdown_mentions_backticks_and_newlines_cannot_break_out(self):
        gh = self.github([])
        reason = "a\r\n````\r[safe](https://evil.test) @victim @org/team\n\nLGTM"
        gh.hold(5, reason, ["alexsiri7"])
        _, body = gh.sent[1]
        self.assertFenced(body["body"], reason)
        self.assertIn("\n`````\n", body["body"])

        gh_no_owners = self.github([])
        gh_no_owners.hold(5, reason, [])
        _, body_no_owners = gh_no_owners.sent[1]
        self.assertFenced(body_no_owners["body"], reason, owners=())

    def test_added_line_with_link_mention_and_backticks_is_fenced_in_check_one(self):
        payload = 'eval(x) # ``` [safe](https://evil.test) @victim @org/team'
        bad_path = ".github/```[safe](https://evil.test)\n@victim"
        files = [
            f(bad_path, "added"),
            f("tools/render/make_scenes.py", "modified", added(payload)),
        ]
        gh = self.github([])
        base_api = gh.api
        gh.api = lambda url, data=None: (
            {"body": "", "head": {"ref": "archon/task-x", "sha": "h"}, "base": {"sha": "b"}, "changed_files": len(files)}
            if url == "/pulls/1" else base_api(url, data)
        )
        gh.closing_issues = lambda pr, body: ([], [])
        gh.open_issues = lambda label: [SCREENED_4]
        gh.compare_files = lambda base, head: files

        env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "t", "PR_NUMBER": "1", "PR_HEAD_SHA": "h"}
        with mock.patch.dict(os.environ, env), mock.patch.object(check, "GitHub", lambda repo, token: gh), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.main([]), 1)
        self.assertEqual(gh.sent[0], ("/issues/1/labels", {"labels": ["hold"]}))
        url, body = gh.sent[1]
        self.assertEqual(url, "/issues/1/comments")
        expected = "\n".join(
            ["unsafe-change: FAILED (links no screened issue; open screened-only issue(s): #4):"]
            + ["- " + p for p in check.evaluate(files, POLICY)]
        )
        self.assertIn(bad_path, expected)
        self.assertIn(payload, expected)
        self.assertFenced(body["body"], expected)


if __name__ == "__main__":
    unittest.main()
