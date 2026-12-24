/**
 * scripts/test-skills.sh, driven as a black box.
 *
 * Every case builds a throwaway git repository under the system temporary
 * directory, writes skill test files into it, and runs the runner with that
 * repository as its root. The files stay untracked: the runner reads tracked
 * files and new files that git does not ignore.
 */

import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { basename, dirname, join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const RUNNER = fileURLToPath(new URL("../../test-skills.sh", import.meta.url));

const PASSING = {
  "skills/a/scripts/ok.test.mjs":
    'import test from "node:test";\ntest("ok", () => {});\n',
  "skills/a/tests/ok.test.sh": "exit 0\n",
  "skills/a/tests/test-ok.sh": "exit 0\n",
  "skills/a/tests/ok-test.sh": "exit 0\n",
  "skills/a/scripts/test_ok.py":
    "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): pass\n",
  "skills/a/tests/ok_test.py":
    "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): pass\n",
};

const FAILING = {
  node: [
    "skills/b/scripts/bad.test.mjs",
    'import test from "node:test";\ntest("bad", () => { throw new Error("x"); });\n',
  ],
  bash: ["skills/b/tests/bad.test.sh", "exit 3\n"],
  python: [
    "skills/b/tests/test_bad.py",
    "import unittest\nclass T(unittest.TestCase):\n    def test_bad(self): self.fail('x')\n",
  ],
};

function makeRepo(t, files) {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "test-skills-")));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  execFileSync("git", ["init", "-q", root]);
  const top = execFileSync(
    "git",
    ["-C", root, "rev-parse", "--show-toplevel"],
    {
      encoding: "utf8",
    },
  ).trim();
  assert.equal(
    realpathSync(top),
    root,
    "the fixture must be its own repository",
  );
  for (const [path, body] of Object.entries(files)) {
    mkdirSync(dirname(join(root, path)), { recursive: true });
    writeFileSync(join(root, path), body);
  }
  return root;
}

function run(root, cwd, env = {}) {
  const result = spawnSync("bash", [RUNNER, root], {
    cwd,
    encoding: "utf8",
    env: { ...process.env, ...env },
  });
  return { status: result.status, out: result.stdout + result.stderr };
}

const PY_OK =
  "import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): pass\n";
const PY_BAD =
  "import unittest\nclass T(unittest.TestCase):\n    def test_bad(self): self.fail('x')\n";

test("a repository with no skill tests passes and names each empty kind", (t) => {
  const { status, out } = run(makeRepo(t, { "skills/a/SKILL.md": "x\n" }));
  assert.equal(status, 0, out);
  assert.match(out, /no \*\.test\.mjs files/);
  assert.match(out, /no \*\.test\.sh, \*-test\.sh or test-\*\.sh files/);
  assert.match(out, /no test_\*\.py or \*_test\.py files/);
});

test("passing files of every kind and name pattern all run and pass", (t) => {
  const { status, out } = run(makeRepo(t, PASSING));
  assert.equal(status, 0, out);
  assert.match(out, /node --test: 1 file\(s\)/);
  for (const name of [
    "ok.test.sh",
    "test-ok.sh",
    "ok-test.sh",
    "test_ok.py",
    "ok_test.py",
  ]) {
    assert.match(out, new RegExp(`== .*${name.replace(".", "\\.")}`));
  }
  assert.match(out, /test-skills: 6 run\(s\) passed/);
});

for (const [kind, [path, body]] of Object.entries(FAILING)) {
  test(`a failing ${kind} test fails the run`, (t) => {
    const { status, out } = run(makeRepo(t, { ...PASSING, [path]: body }));
    assert.equal(status, 1, out);
    const label = kind === "node" ? "node --test" : path;
    assert.ok(
      out.includes(
        `  FAIL ${kind === "bash" ? "bash " : kind === "python" ? "python3 " : ""}${label}`,
      ),
      out,
    );
    // The node files run as one run, so a failing one also takes the passing one.
    const passed = kind === "node" ? 5 : 6;
    assert.ok(out.includes(`test-skills: 1 failed, ${passed} passed`), out);
  });
}

// Each file appends its start and end to order.log in the root, where every
// runner starts. The serial file sorts last, so it would also run last if the
// runner put it in the shared run.
const timed = (name, extra = "") =>
  `import test from "node:test";\nimport { appendFileSync } from "node:fs";\n` +
  `test("${name}", async () => {\n` +
  `  appendFileSync("order.log", "${name} start\\n");\n` +
  `  await new Promise((done) => setTimeout(done, 300));\n` +
  `  appendFileSync("order.log", "${name} end\\n");\n${extra}});\n`;

test("a node file marked '# check: serial' runs alone, before the others", (t) => {
  const root = makeRepo(t, {
    "skills/a/scripts/one.test.mjs": timed("one"),
    "skills/a/scripts/two.test.mjs": timed("two"),
    "skills/z/scripts/serial.test.mjs": `/*\n# check: serial\n*/\n${timed("serial")}`,
  });
  const { status, out } = run(root);
  assert.equal(status, 0, out);
  const order = readFileSync(join(root, "order.log"), "utf8").split("\n");
  assert.deepEqual(order.slice(0, 2), ["serial start", "serial end"], out);
  assert.match(
    out,
    /== node --test skills\/z\/scripts\/serial\.test\.mjs \(alone\)/,
  );
  assert.match(out, /node --test: 2 file\(s\)/);
  assert.match(out, /test-skills: 2 run\(s\) passed/);
});

test("a failing serial node file fails the run under its own name", (t) => {
  const { status, out } = run(
    makeRepo(t, {
      ...PASSING,
      "skills/z/scripts/serial.test.mjs":
        '/*\n# check: serial\n*/\nimport test from "node:test";\ntest("bad", () => { throw new Error("x"); });\n',
    }),
  );
  assert.equal(status, 1, out);
  assert.ok(
    out.includes("  FAIL node --test skills/z/scripts/serial.test.mjs"),
    out,
  );
  assert.ok(out.includes("test-skills: 1 failed, 6 passed"), out);
});

test("an index git cannot read stops the run with exit 2", (t) => {
  const root = makeRepo(t, PASSING);
  writeFileSync(join(root, ".git", "index"), "not an index");
  const { status, out } = run(root);
  assert.equal(status, 2, out);
  assert.match(out, /git cannot list the files/);
});

test("a Python file runs by its exact path, also with a hyphen in its name", (t) => {
  const { status, out } = run(
    makeRepo(t, {
      "skills/a/tests/test_multi-chain.py": PY_OK,
      ".gitignore": "skills/a/tests/nested/\n",
      "skills/a/tests/__init__.py": "",
      "skills/a/tests/nested/__init__.py": "",
      "skills/a/tests/nested/test_multi-chain.py": PY_BAD,
    }),
  );
  assert.equal(status, 0, out);
  assert.match(out, /Ran 1 test/);
  assert.match(out, /test-skills: 1 run\(s\) passed/);
});

test("a Python file with no test case fails", (t) => {
  const { status, out } = run(
    makeRepo(t, { "skills/a/tests/test_empty.py": "x = 1\n" }),
  );
  assert.equal(status, 1, out);
  assert.match(out, /no test cases in/);
});

test("a relative root resolves before the runners start", (t) => {
  const root = makeRepo(t, { "skills/a/tests/test_ok.py": PY_OK });
  const { status, out } = run(basename(root), dirname(root));
  assert.equal(status, 0, out);
  assert.match(out, /test-skills: 1 run\(s\) passed/);
});

test("a tracked test that is not on disk stops the run with exit 2", (t) => {
  const root = makeRepo(t, { "skills/a/tests/test_ok.py": PY_OK });
  const git = [
    "-C",
    root,
    "-c",
    "user.name=F",
    "-c",
    "user.email=f@example.com",
  ];
  execFileSync("git", [...git, "add", "."]);
  execFileSync("git", [...git, "commit", "-q", "--no-verify", "-m", "x"]);
  rmSync(join(root, "skills/a/tests/test_ok.py"));
  const { status, out } = run(root);
  assert.equal(status, 2, out);
  assert.match(out, /skills\/a\/tests\/test_ok\.py is tracked but not on disk/);
});

test("a subdirectory of the work tree is refused as the root", (t) => {
  const root = makeRepo(t, { ...PASSING, "docs/x.md": "x\n" });
  const { status, out } = run(join(root, "docs"));
  assert.equal(status, 2, out);
  assert.match(out, /is not the top of a git work tree/);
});

test("a Python module that skips itself passes and writes no bytecode", (t) => {
  const root = makeRepo(t, {
    "skills/a/tests/test_skip.py":
      "import unittest\nraise unittest.SkipTest('optional dependency missing')\n",
    "skills/a/tests/test_skip_class.py":
      "import unittest\nclass T(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls): raise unittest.SkipTest('no')\n    def test_x(self): pass\n",
    "skills/a/tests/test_ok.py": PY_OK,
  });
  const { status, out } = run(root);
  assert.equal(status, 0, out);
  assert.equal(existsSync(join(root, "skills/a/tests/__pycache__")), false);
});

test("an exported CDPATH does not change the resolved root", (t) => {
  const root = makeRepo(t, { "skills/a/tests/test_ok.py": PY_OK });
  const result = spawnSync("bash", [RUNNER, basename(root)], {
    cwd: dirname(root),
    encoding: "utf8",
    env: { ...process.env, CDPATH: "." },
  });
  assert.equal(result.status, 0, result.stdout + result.stderr);
});

test("a test file outside skills/ does not run", (t) => {
  const { status, out } = run(
    makeRepo(t, { "scripts/bad.test.sh": "exit 3\n" }),
  );
  assert.equal(status, 0, out);
  assert.doesNotMatch(out, /scripts\/bad\.test\.sh/);
});

// A shell file that logs its start and end to order.log and takes a moment.
const timedShell = (name, extra = "") =>
  `${extra}echo "${name} start" >>order.log\nsleep 1\necho "${name} end" >>order.log\n`;

// Waits up to 20 s for the other file's marker, so it passes only when both run
// at the same time.
const meet = (own, other) =>
  `touch ${own}.here; i=0; while [ ! -e ${other}.here ]; do i=$((i+1)); [ $i -le 200 ] || exit 7; sleep 0.1; done`;

test("a bash and a Python file run at the same time", (t) => {
  const root = makeRepo(t, {
    "skills/a/tests/one.test.sh": `${meet("one", "two")}\n`,
    "skills/a/tests/test_two.py":
      "import subprocess, unittest\nclass T(unittest.TestCase):\n    def test_two(self):\n" +
      `        subprocess.run(['sh', '-c', '${meet("two", "one")}'], check=True)\n`,
  });
  const { status, out } = run(root, undefined, { TEST_SKILLS_JOBS: "2" });
  assert.equal(status, 0, out);
  assert.match(out, /test-skills: 2 run\(s\) passed/);
});

test("TEST_SKILLS_JOBS=1 runs one file at a time", (t) => {
  const root = makeRepo(t, {
    "skills/a/tests/one.test.sh": timedShell("one"),
    "skills/a/tests/test_two.py":
      "import subprocess, unittest\nclass T(unittest.TestCase):\n    def test_two(self):\n" +
      "        subprocess.run(['sh', '-c', 'echo two start >>order.log; echo two end >>order.log'], check=True)\n",
  });
  const { status, out } = run(root, undefined, { TEST_SKILLS_JOBS: "1" });
  assert.equal(status, 0, out);
  const order = readFileSync(join(root, "order.log"), "utf8").trim();
  assert.equal(order, "one start\none end\ntwo start\ntwo end");
});

test("a relative TMPDIR works from another directory", (t) => {
  const root = makeRepo(t, {
    "skills/a/tests/ok.test.sh":
      '[ "$TMPDIR" -ef tmp ] && echo "$TMPDIR" | grep -q "^/"\n',
  });
  mkdirSync(join(root, "tmp"));
  const { status, out } = run(basename(root), dirname(root), {
    TMPDIR: join(basename(root), "tmp"),
  });
  assert.equal(status, 0, out);
});

test("a bash or Python file marked '# check: serial' runs alone, first", (t) => {
  const root = makeRepo(t, {
    "skills/a/tests/one.test.sh": timedShell("one"),
    "skills/a/tests/two.test.sh": timedShell("two"),
    "skills/z/tests/serial.test.sh": timedShell("serial", "# check: serial\n"),
    "skills/z/tests/test_serial.py": `# check: serial\n${PY_OK}`,
  });
  const { status, out } = run(root, undefined, { TEST_SKILLS_JOBS: "3" });
  assert.equal(status, 0, out);
  const order = readFileSync(join(root, "order.log"), "utf8").split("\n");
  assert.deepEqual(order.slice(0, 2), ["serial start", "serial end"], out);
  assert.match(out, /== bash skills\/z\/tests\/serial\.test\.sh \(alone\)/);
  assert.match(out, /== python3 skills\/z\/tests\/test_serial\.py \(alone\)/);
  assert.match(out, /test-skills: 4 run\(s\) passed/);
});

test("the output of parallel files is not mixed", (t) => {
  const chatty = (name) =>
    `for i in 1 2 3 4 5; do echo "${name} $i"; sleep 0.1; done\n`;
  const root = makeRepo(t, {
    "skills/a/tests/aa.test.sh": chatty("aa"),
    "skills/a/tests/bb.test.sh": chatty("bb"),
  });
  const { status, out } = run(root, undefined, { TEST_SKILLS_JOBS: "2" });
  assert.equal(status, 0, out);
  for (const name of ["aa", "bb"]) {
    const block = [1, 2, 3, 4, 5].map((i) => `${name} ${i}\n`).join("");
    assert.ok(
      out.includes(`== bash skills/a/tests/${name}.test.sh\n${block}`),
      out,
    );
  }
});

test("a parallel file whose runner is killed fails, and the queue goes on", (t) => {
  const { status, out } = run(
    makeRepo(t, {
      "skills/a/tests/aa-killed.test.sh": "kill -9 $PPID\n",
      "skills/a/tests/ok.test.sh": "exit 0\n",
      "skills/a/tests/test_ok.py": PY_OK,
    }),
    undefined,
    { TEST_SKILLS_JOBS: "1" },
  );
  assert.equal(status, 1, out);
  assert.match(
    out,
    /FAIL bash skills\/a\/tests\/aa-killed\.test\.sh \(exit none: it did not finish\)/,
  );
  assert.match(out, /test-skills: 1 failed, 2 passed/);
});

test("a TEST_SKILLS_JOBS that is not a positive number stops with exit 2", (t) => {
  const root = makeRepo(t, PASSING);
  for (const jobs of ["0", "x", "-1", "1.5"]) {
    const { status, out } = run(root, undefined, { TEST_SKILLS_JOBS: jobs });
    assert.equal(status, 2, `${jobs}: ${out}`);
    assert.match(out, /TEST_SKILLS_JOBS must be a whole number/);
  }
});
