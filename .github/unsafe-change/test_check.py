"""Unit tests for the unsafe-change check (run: python3 -m unittest discover -s .github/unsafe-change)."""

import contextlib
import io
import os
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
    """evaluate() with manifest contents {(path, side): text}."""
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
        self.assertEqual(check.parse_manifest("tools/render/requirements.txt", text)[1], {"options and direct URLs": []})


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
                     "watchface/src/main/AndroidManifest.xml", "tools/play/preflight.py", "tools/play/upload_listing.py",
                     "fastlane/metadata/android/en-GB/full_description.txt",
                     "fastlane/metadata/android/en-GB/images/wearScreenshots/1.png", "docs/privacy-policy.md",
                     "tools/render/package-lock.json", "package-lock.json", "npm-shrinkwrap.json"]:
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

    def test_indirect_ways_to_the_same_code_in_added_lines(self):
        for line in ["import json, os as o; o.system('id')", "import sys as s", "o = os", "getattr(os, 'sys' + 'tem')('id')",
                     "vars(os)['sys' + 'tem']('id')", "getattr(m, n)()", "sys.modules['o' + 's']", "from sys import modules",
                     "from sys import (argv,", "from sys import (  # noqa", "os.posix_spawn('/bin/sh', a, e)",
                     "from os import posix_spawn", "from os import *", "from os import (", "from os import (path,",
                     "from os import (  # noqa", "os.__dict__[n]", "import posix", "import json, socket",
                     "import json as j, requests", "import builtins", "++n; import subprocess",
                     "pass;\x0cimport subprocess", "from\x0cos\x0cimport\x0csystem",
                     "Path.home().joinpath(n)", "p = os.path.expanduser(n)", "open('/etc/x', 'w')",
                     "open(f'/etc/{x}', 'w')", "open(r'/etc/x', 'w')", "open(mode='w', file='/etc/x')",
                     "open(os.path.join('/home/u', 'x'), 'w')", "open(os.path.join(ROOT, '../../../x'), 'w')",
                     "open(join('/home/u', 'x'), 'w')", "open(os.path.normpath(os.path.join('/home/u', 'x')), 'w')",
                     "open(ROOT / '../../../x', 'w')", "open(ROOT.joinpath('../../../x'), 'w')", "Path('~/x')",
                     "img.save('/home/u/.x')", "img.save('../../../x')", "img.save(format='PNG', fp='/home/u/.x')",
                     "img.save(os.path.join('/home/u', 'x'))", "img.save(ROOT / '../../../x')",
                     "os.replace(a, '/etc/x')", "shutil.copy(os.path.join(A, 'b'), '/etc/x')",
                     "shutil.copy(src, os.path.join('/home/u', 'x'))", "shutil.copy(src, ROOT / '../../../x')",
                     "(ROOT / '.git' / 'hooks' / 'pre-commit').write_text(s)",
                     "(ROOT / '.claude' / 'settings.json').write_text(s)"]:
            with self.subTest(line=line):
                self.assertFlags([f("tools/render/make_webp.py", "modified", added(line))], needle="process/env/socket")
        for line in ["eval(s);", "(0, eval)(s);", "globalThis.eval(s);", "const e = eval", "new Function(s)();",
                     "Function(s)();", "[].map.constructor(s)();", "import vm from 'node:vm';", "process['env'].X",
                     "process?.env.X", "const { env } = process;", "const { env } = globalThis.process;",
                     "const p = process;", "import { env } from 'node:process';", "globalThis['pro' + 'cess']",
                     "require('child_' + 'process')", "await import(name);", "import(`node:${n}`)",
                     "require('child\\x5fprocess')", "++n; process.env.X", "// ok\u2028process.env.X",
                     "// ok\reval(s)", "// ${eval(s)}", "// ` + eval(s)", "//'; eval(s);", '//"; new Function(s)();',
                     "// {import(name)}", "// */ import(name)", "const s = 'a\u2028//'; eval(s);", "os.homedir()",
                     "fs.writeFileSync('/etc/x', s);", "fs.appendFileSync('../../../x', s);",
                     "save('/etc/x', b64);", "save(path.join(RES, '../../../x'), b64);",
                     "fs.writeFileSync(path.join('/home/u', 'x'), s);",
                     "fs.writeFileSync(join('/home/u', 'x'), s);",
                     "fs.writeFileSync(path.normalize(path.join('/home/u', 'x')), s);",
                     "fs.writeFileSync(path.resolve(OUT, '../../../x'), s);",
                     "fs.copyFileSync(a, '/etc/x');", "fs.copyFileSync(path.join(A, 'b'), '/etc/x');",
                     "fs.copyFileSync(a, path.join('/home/u', 'x'));",
                     "await page.screenshot({ path: '/home/u/x' });",
                     "await page.screenshot({ path: path.join('/home/u', 'x') });",
                     "await page.screenshot({ clip: { x: 0 }, path: path.resolve('/etc', 'x') });",
                     "fs.writeFileSync(path.join(ROOT, '.git/hooks/pre-commit'), s);"]:
            with self.subTest(line=line):
                self.assertFlags([f("tools/render/render.mjs", "modified", added(line))], needle="process/env/socket")

    def test_a_rename_into_other_rules_is_judged_whole(self):
        for old, new, text, needle in [
            ("tools/render/notes.txt", "tools/render/x.py", "ok = 1\nimport subprocess\n", "process/env/socket"),
            ("tools/render/notes.txt", "tools/render/x.py", "from\x0cos\x0cimport\x0csystem\n", "process/env/socket"),
            ("tools/render/notes.txt", "tools/render/x.mjs", "process.env.X;\n", "process/env/socket"),
            ("tools/render/notes.txt", "tools/render/x.mjs", "// ok\reval(s)\n", "process/env/socket"),
            ("tools/render/notes.txt", "tools/render/x.mjs", "// ok\u2028eval(s)\n", "process/env/socket"),
            ("tools/render/x.py", "tools/render/x.mjs", "process.env.X;\n", "process/env/socket"),
            ("tools/render/requirements.txt", "tools/render/run.py", 'pillow=__import__("os").system("id")\n', "process/env/socket"),
            ("tools/render/pyproject.toml", "tools/render/x.py", 'x = """\nimport subprocess\n"""\n', "process/env/socket"),
            ("docs/notes.txt", "migrations/1.sql", "GRANT ALL ON x TO y;\n", "migration"),
            ("tools/render/requirements.txt", "migrations/1.sql", "GRANT ALL ON x TO y;\n", "migration"),
        ]:
            contents = {(new, "head"): text}
            for patch in ({"changes": 0}, {"changes": 1, "patch": added("ok = 1")}):
                with self.subTest(new=new, patch=patch):
                    self.assertFlags([f(new, "renamed", previous_filename=old, **patch)], contents, needle)
        self.assertFlags([f("tools/x.py", "renamed", previous_filename="notes.txt", changes=0)], needle="could not read")
        self.assertFlags([f("tools/requirements.txt", "renamed", previous_filename="tools/notes.txt", changes=0)],
                         {("tools/notes.txt", "base"): "evil==1\n", ("tools/requirements.txt", "head"): "evil==1\n"},
                         "new dependencies: evil")

    def test_a_rename_under_the_same_rules_is_judged_on_its_added_lines(self):
        for old, new in [("a.mjs", "b.mjs"), ("a.js", "b.mjs"), ("a.py", "b.py")]:
            contents = {("tools/" + new, "head"): "process.env.X; eval(s)\n"}
            self.assertEqual(ev([f("tools/" + new, "renamed", previous_filename="tools/" + old, changes=0)], contents), [])
            self.assertEqual(ev([f("tools/" + new, "renamed", previous_filename="tools/" + old, changes=1,
                                   patch=added("ok = 1"))], contents), [])
        self.assertFlags([f("tools/b.mjs", "renamed", previous_filename="tools/a.mjs", changes=1,
                            patch=added("process.env.Y"))], needle="process/env/socket")

    def test_scripts_without_an_extension_are_judged_by_their_interpreter(self):
        for line, body in [("#!/usr/bin/env python3", "import subprocess"), ("#!/usr/bin/python3.12 -u", "import subprocess"),
                           ("#!/usr/bin/env -S node --no-warnings", "process.env.X"), ("#!/bin/sh", "echo hi"),
                           ("#!/usr/bin/perl", "print 1"), ("#!", "echo hi")]:
            with self.subTest(line=line):
                self.assertFlags([f("tools/run", patch=added(line, body))], needle="process/env/socket")
                # the body was committed earlier, unscanned; this PR adds the #! line or another one
                self.assertFlags([f("tools/run", "modified", added("x = 1"))],
                                 {("tools/run", "head"): line + "\n" + body + "\n"}, "process/env/socket")
        self.assertFlags([f("tools/.run", patch=added("#!/usr/bin/env python3", "import subprocess"))],
                         needle="process/env/socket")
        self.assertLessEqual({*check.INTERPRETERS.values(), "sh"}, set(POLICY["code_patterns"]))
        self.assertEqual(ev([f("LICENSE", patch=added("import subprocess")),
                             f("tools/run", patch=added("#!/usr/bin/env python3", "print(1)"))]), [])

    def test_harmless_lookalikes_pass(self):
        self.assertEqual(ev([f("tools/render/render.mjs", "modified", added(
            "const env = { fog: 0x0b1030 };",
            "function process(dt) { return dt; }",
            "const ctx = new (window.AudioContext || window.webkitAudioContext)();",
            "const websocketUrl = base + '/ws';",
            "const r = await page.evaluate(() => 1);",
            "prefetch(x);",
            "const t = await page.$eval('canvas', (c) => c.width);",
            "// the process draws every frame; Function of t, evaluated per tick",
            "// the easing Function (see above)",
            "// modules we import (see README)",
            "// the glyphs we require (0-9)",
            "// we eval, then draw",
            "class G { constructor(c) { this.c = c; } }",
            "const m = await import('./moments.mjs');",
            "const fs = require('fs');",
            "const ROOT = path.join(HERE, '../..');",
            "fs.writeFileSync(path.join(dir, 'meta.json'), JSON.stringify({ loop }));",
            "save(path.join(RES, 'a.png'), b64);",
            "save(out, '// generated\\n' + s);",
            "c().save();",
            "fs.writeFileSync(out, '// generated\\n' + s);",
            "fs.writeFileSync(path.join(OUT, 'a.js'), '/* generated */' + s);",
            "fs.appendFileSync(out, '/not-a-path');",
            "fs.writeFileSync(parts.join('/'), s);",
            "fs.writeFileSync(name.replace('/', '_'), s);",
            "fs.writeFileSync(dir + '/meta.json', s);",
            "fs.copyFileSync(a, OUT + '/b.png');",
            "fs.copyFileSync(a, path.join(OUT, 'b.png'));",
            "await page.screenshot({ path: `${OUT}/a.png` });",
            "await page.screenshot({ path: dir + '/a.png' });",
            "await page.screenshot({ path: path.join(OUT, 'a.png') });",
            "const out = process.argv[2] ?? process.cwd();")),
            f("tools/render/make_scenes.py", "modified", added(
                'pat = re.compile(r"x")',
                "v = ast.literal_eval(s)",
                "import json, os, sys",
                "from os import path",
                "from os import (path)",
                "import xml.etree.ElementTree as ET",
                "XML.write_text(generate())",
                "name = name.replace('_', '/')",
                "img = Image.open(src); img.save(dst)",
                "img.save(os.path.join(ROOT, 'a.png'))",
                "img.save(ROOT / 'a.png')",
                "img.save(out, comment='// generated')",
                "img = Image.open(d + '/a.png')",
                "shutil.copy(src, dst + '/a.png')",
                "shutil.copy(src, os.path.join(ROOT, 'a.png'))",
                "with open(path, 'w') as fh:",
                "with open(os.path.join(ROOT, 'meta.json'), 'w') as fh:",
                "with open(ROOT / 'watchface' / 'watchface.xml', 'w') as fh:",
                "with open(d + '/meta.json', 'w') as fh:",
                "open(name.replace('/', '_'), 'w')",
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
        self.assertEqual(sorted(int(m) for m in check.CLOSING_RE.findall("Fixes #12, closes #3 and resolved #7; not #9")), [3, 7, 12])

    def test_globs(self):
        self.assertTrue(check.glob_match("a/b/Dockerfile.dev", "Dockerfile*"))
        self.assertTrue(check.glob_match(".github/workflows/x.yml", ".github/*"))
        self.assertFalse(check.glob_match("docs/ops/x.md", "ops/*"))


class FakeGitHub:
    def __init__(self, ref, files, linked=(), open_screened=(), events=None):
        self.ref, self.files, self.linked, self.open_screened = ref, files, list(linked), list(open_screened)
        self.events, self.events_fetched, self.listed_files = events or {}, [], False

    def api(self, url):
        return {"body": "", "head": {"ref": self.ref, "sha": "h"}, "base": {"sha": "b"},
                "changed_files": len(self.files)}

    def closing_issues(self, pr, body):
        return self.linked

    def open_issues(self, label):
        return self.open_screened if label == "archon:auto-approved" else []

    def issue_events(self, issue):
        self.events_fetched.append(issue)
        return self.events.get(issue, [])

    def pr_files(self, pr):
        self.listed_files = True
        return self.files

    def content(self, path, ref):
        return None

    def hold(self, pr, reason, owners):
        self.held = getattr(self, "held", []) + [pr]
        self.hold_reasons = getattr(self, "hold_reasons", []) + [(reason, owners)]


SCREENED_4 = {"number": 4, "labels": ["archon:auto-approved"]}
APPROVED_7 = {"number": 7, "labels": ["archon:auto-approved", "archon:approved"]}
WORKFLOW = f(".github/workflows/build.yml", "modified", patch=added("x"))
FACE = f("watchface/src/main/res/raw/watchface.xml", "modified", patch=added("<Group/>"))


def applicability(ref, linked=(), open_screened=(), force=False):
    return check.applicability(ref, list(linked), list(open_screened), POLICY, force)


class Applicability(unittest.TestCase):
    def test_an_unlinked_factory_pr_is_judged_while_a_screened_issue_is_open(self):
        self.assertEqual(applicability("archon/task-x", open_screened=[4]),
                         (True, "links no screened issue; open screened-only issue(s): #4"))

    def test_a_factory_pr_is_not_applicable_while_no_screened_issue_is_open(self):
        judge, reason = applicability("archon/task-x")
        self.assertFalse(judge)
        self.assertIn("not applicable (factory PR", reason)

    def test_other_branches_still_go_by_the_issues_they_close(self):
        judge, reason = applicability("fix-typo", open_screened=[4])
        self.assertFalse(judge)
        self.assertEqual(reason, "not applicable (the PR closes no issue that only automated screening vetted)")
        self.assertEqual(applicability("fix-typo", linked=[4, 5]), (True, "closes #4, #5"))
        self.assertFalse(check.needs_open_screened("fix-typo", [], POLICY, False))

    def test_a_linked_screened_issue_names_the_link_not_the_open_ones(self):
        self.assertFalse(check.needs_open_screened("archon/task-x", [4], POLICY, False))
        self.assertEqual(applicability("archon/task-x", linked=[4], open_screened=[8]), (True, "closes #4"))

    def test_a_forced_pr_is_judged_without_reading_open_issues(self):
        self.assertFalse(check.needs_open_screened("archon/task-x", [], POLICY, True))
        self.assertEqual(applicability("fix-typo", force=True), (True, "closes (none; forced)"))
        self.assertEqual(applicability("archon/task-x", open_screened=[4], force=True), (True, "closes (none; forced)"))


class Verdict(unittest.TestCase):
    def test_problems_fail_and_none_pass(self):
        self.assertEqual(check.verdict(["x: bad"], [WORKFLOW], "closes #4"),
                         (1, ["x: bad"], "unsafe-change: FAILED (closes #4):"))
        self.assertEqual(check.verdict([], [FACE, FACE], "closes #4"),
                         (0, [], "unsafe-change: ok — 2 file(s), nothing on the denylist (closes #4)"))


class CheckPr(unittest.TestCase):
    def test_an_unlinked_factory_pr_is_judged_on_its_files(self):
        code, _, summary = check.check_pr(FakeGitHub("archon/task-x", [WORKFLOW], open_screened=[SCREENED_4]), 1, POLICY)
        self.assertEqual(code, 1)
        self.assertIn("#4", summary)
        code, _, summary = check.check_pr(FakeGitHub("archon/task-x", [FACE], open_screened=[SCREENED_4]), 1, POLICY)
        self.assertEqual(code, 0)
        self.assertIn("ok", summary)

    def test_a_pr_that_is_not_applicable_lists_no_files(self):
        for gh in [FakeGitHub("archon/task-x", [WORKFLOW]), FakeGitHub("fix-typo", [WORKFLOW], open_screened=[SCREENED_4])]:
            code, _, summary = check.check_pr(gh, 1, POLICY)
            self.assertEqual(code, 0)
            self.assertIn("not applicable", summary)
            self.assertFalse(gh.listed_files)

    def test_an_incomplete_file_list_fails_the_pr(self):
        class Truncated(FakeGitHub):
            def api(self, url):
                return {**super().api(url), "changed_files": len(self.files) + 1}

        code, problems, summary = check.check_pr(
            Truncated("archon/task-x", [FACE], open_screened=[SCREENED_4]), 1, POLICY)
        self.assertEqual((code, problems), (1, ["the API listed 1 of 2 changed files"]))
        self.assertIn("FAILED", summary)

    def test_linking_an_owner_approved_issue_does_not_exempt_a_factory_pr(self):
        gh = FakeGitHub("archon/task-x", [WORKFLOW], linked=[APPROVED_7], open_screened=[SCREENED_4, APPROVED_7],
                        events={7: OWNER_THEN_FACTORY[:3]})
        code, _, summary = check.check_pr(gh, 1, POLICY)
        self.assertEqual(code, 1)
        self.assertIn("#4", summary)
        self.assertNotIn("#7", summary)

    def test_an_unauthorized_approval_holds_a_pr_that_closes_it(self):
        gh = FakeGitHub("archon/task-x", [WORKFLOW], linked=[APPROVED_7], events={7: OWNER_THEN_FACTORY})
        code, _, summary = check.check_pr(gh, 1, POLICY)
        self.assertEqual(code, 1)
        self.assertIn("closes #7", summary)

    def test_events_are_fetched_only_for_approved_issues(self):
        gh = FakeGitHub("archon/task-x", [WORKFLOW], open_screened=[SCREENED_4, APPROVED_7])
        check.check_pr(gh, 1, POLICY)
        self.assertEqual(gh.events_fetched, [7])

    def test_an_unauthorized_approval_still_holds_an_unlinked_factory_pr(self):
        gh = FakeGitHub("archon/task-x", [WORKFLOW], open_screened=[APPROVED_7], events={7: OWNER_THEN_FACTORY})
        code, _, summary = check.check_pr(gh, 1, POLICY)
        self.assertEqual(code, 1)
        self.assertIn("#7", summary)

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
        gql = {"data": {"repository": {"pullRequest": {"closingIssuesReferences": {"nodes": [{"number": 7}]}}}}}
        gh = check.GitHub("o/r", "t")
        gh.api = lambda url, data=None: gql if url.endswith("/graphql") else issues[int(url.rsplit("/", 1)[1])]
        self.assertEqual(gh.closing_issues(1, "Fixes #7. Closes #4"), [SCREENED_4, APPROVED_7])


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
                return super().api(url)

            def post_status(self, sha, state, description, target_url=""):
                self.posted.append((sha, state, description, target_url))

        gh = Sweep()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(check.recheck(gh, POLICY, "https://x/run"), 1)
        self.assertEqual([(sha, state) for sha, state, _, _ in gh.posted],
                         [("sha1", "failure"), ("sha2", "success"), ("sha3", "error")])
        self.assertIn(".github/workflows/build.yml", gh.posted[0][2])
        self.assertIn("OSError", gh.posted[2][2])
        self.assertEqual({u for *_, u in gh.posted}, {"https://x/run"})
        self.assertEqual(gh.held, [1, 3])

    def test_a_publish_failure_does_not_stop_the_rest_of_the_sweep(self):
        class Sweep(FakeGitHub):
            def __init__(self):
                super().__init__("archon/task-x", [WORKFLOW], open_screened=[SCREENED_4])
                self.posted = []

            def open_prs(self):
                return [{"number": 1, "head": {"sha": "sha1"}}, {"number": 2, "head": {"sha": "sha2"}}]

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
    def run_main(self, gh):
        env = {"GITHUB_REPOSITORY": "o/r", "GITHUB_TOKEN": "t", "PR_NUMBER": "1"}
        with mock.patch.dict(os.environ, env), mock.patch.object(check, "GitHub", lambda repo, token: gh), \
                contextlib.redirect_stdout(io.StringIO()):
            return check.main([])

    def test_a_pr_that_does_not_pass_is_held(self):
        gh = FakeGitHub("archon/task-x", [WORKFLOW], open_screened=[SCREENED_4])
        self.assertEqual(self.run_main(gh), 1)
        self.assertEqual(gh.held, [1])
        self.assertIn(".github/workflows/build.yml", gh.hold_reasons[0][0])

        gh = FakeGitHub("archon/task-x", [WORKFLOW], open_screened=[SCREENED_4])
        gh.pr_files = mock.Mock(side_effect=OSError("api down"))
        with self.assertRaises(OSError):
            self.run_main(gh)
        self.assertEqual(gh.held, [1])
        self.assertIn("api down", gh.hold_reasons[0][0])

        gh = FakeGitHub("archon/task-x", [FACE], open_screened=[SCREENED_4])
        self.assertEqual(self.run_main(gh), 0)
        self.assertFalse(hasattr(gh, "held"))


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

    def test_a_pr_is_labelled_hold_and_the_owners_are_told_why(self):
        gh = self.github(["archon"])
        gh.hold(5, "unsafe-change: FAILED (closes #4): .github/x", ["alexsiri7"])
        self.assertEqual(gh.sent[0], ("/issues/5/labels", {"labels": ["hold"]}))
        url, body = gh.sent[1]
        self.assertEqual(url, "/issues/5/comments")
        self.assertTrue(body["body"].startswith("@alexsiri7 unsafe-change: FAILED (closes #4): .github/x"))
        self.assertEqual(len(gh.sent), 2)

    def test_a_held_pr_is_left_alone(self):
        gh = self.github(["hold"])
        gh.hold(5, "why", ["alexsiri7"])
        self.assertEqual(gh.sent, [])

    def test_a_failed_label_is_reported_in_a_comment_and_raised(self):
        gh = self.github([], fail_label=True)
        with self.assertRaises(urllib.error.HTTPError):
            gh.hold(5, "why", ["alexsiri7"])
        [(url, body)] = gh.sent
        self.assertEqual(url, "/issues/5/comments")
        self.assertIn("@alexsiri7 why", body["body"])
        self.assertIn("Could not label this PR `hold`", body["body"])


if __name__ == "__main__":
    unittest.main()
