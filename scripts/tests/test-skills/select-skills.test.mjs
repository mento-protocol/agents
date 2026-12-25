/**
 * scripts/lib/test-skills/select-skills.mjs and TEST_SKILLS_BASE of the runner,
 * driven as commands over a throwaway git repository.
 */

import assert from "node:assert/strict";
import { execFileSync, spawnSync } from "node:child_process";
import {
  appendFileSync,
  copyFileSync,
  mkdirSync,
  mkdtempSync,
  realpathSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const path = (relative) => fileURLToPath(new URL(relative, import.meta.url));
const REPO = path("../../..");
const RUNNER = path("../../test-skills.sh");
const SELECTOR = path("../../lib/test-skills/select-skills.mjs");

const git = (root, ...args) =>
  execFileSync(
    "git",
    [
      "-C",
      root,
      "-c",
      "user.name=F",
      "-c",
      "user.email=f@example.com",
      ...args,
    ],
    { encoding: "utf8" },
  );

function write(root, file, body) {
  mkdirSync(dirname(join(root, file)), { recursive: true });
  writeFileSync(join(root, file), body);
}

function commit(root) {
  git(root, "add", "-A");
  git(root, "commit", "-q", "--no-verify", "-m", "x");
}

function emptyRepo(t) {
  const root = realpathSync(mkdtempSync(join(tmpdir(), "select-skills-")));
  t.after(() => rmSync(root, { recursive: true, force: true }));
  execFileSync("git", ["init", "-q", "-b", "main", root]);
  return root;
}

/**
 * Four skills. `far` uses `near` and `near` uses `used`, so `far` uses `used`
 * at one remove. `alone` names `used` in Markdown only.
 */
function makeRepo(t) {
  const root = emptyRepo(t);
  for (const name of ["used", "near", "far", "alone"]) {
    write(root, `skills/${name}/SKILL.md`, "x\n");
    write(root, `skills/${name}/tests/${name}.test.sh`, "exit 0\n");
  }
  write(root, "skills/near/scripts/run.sh", ". ../used/lib.sh\n");
  write(root, "skills/far/scripts/run.mjs", 'join(root, "near", "x")\n');
  write(root, "skills/alone/references/a.md", "See ../used/SKILL.md\n");
  write(root, "docs/a.md", "x\n");
  commit(root);
  return root;
}

const select = (root, base = "HEAD") =>
  execFileSync("node", [SELECTOR, root, base], { encoding: "utf8" }).trim();

function run(root, base) {
  const result = spawnSync("bash", [RUNNER, root], {
    encoding: "utf8",
    env: { ...process.env, TEST_SKILLS_BASE: base },
  });
  return { status: result.status, out: result.stdout + result.stderr };
}

test("a change selects its skill and every skill that uses it, at any remove", (t) => {
  const root = makeRepo(t);
  appendFileSync(join(root, "skills/used/SKILL.md"), "y\n");
  assert.equal(select(root), "only: far near used");
});

for (const [name, line] of [
  ["a glob", "for f in skills/*/lib.sh; do :; done"],
  ["a bracket glob", "for f in skills/[a-z]sed/lib.sh; do :; done"],
  ["a brace list", "for f in skills/{far,used}/lib.sh; do :; done"],
  ["a glob after a letter", "for f in ../u?ed/lib.sh; do :; done"],
  ["a variable", 'for s in alone used; do . "../$s/lib.sh"; done'],
])
  test(`a path that names skills by ${name} uses every skill`, (t) => {
    const root = makeRepo(t);
    write(root, "skills/alone/run.sh", `${line}\n`);
    commit(root);
    appendFileSync(join(root, "skills/far/SKILL.md"), "y\n");
    assert.equal(select(root), "only: alone far");
  });

test("a link to a file of another skill is a use", (t) => {
  const root = makeRepo(t);
  write(root, "skills/used/lib.sh", "x\n");
  symlinkSync("../used/lib.sh", join(root, "skills/alone/lib.sh"));
  commit(root);
  appendFileSync(join(root, "skills/used/lib.sh"), "y\n");
  assert.equal(select(root), "only: alone far near used");
  // The change can also remove the target and leave the link dangling.
  rmSync(join(root, "skills/used/lib.sh"));
  assert.equal(select(root), "only: alone far near used");
});

test("a changed requirements.txt selects every skill", (t) => {
  const root = makeRepo(t);
  write(root, "skills/alone/requirements.txt", "x==1\n");
  assert.match(select(root), /^all: "skills\/alone\/requirements\.txt" /);
});

test("a skill nothing uses is selected alone, and Markdown makes no use", (t) => {
  const root = makeRepo(t);
  appendFileSync(join(root, "skills/alone/SKILL.md"), "y\n");
  assert.equal(select(root), "only: alone");
});

test("committed, uncommitted, untracked, deleted and renamed files all count", (t) => {
  const root = makeRepo(t);
  const base = git(root, "rev-parse", "HEAD").trim();
  assert.equal(select(root, base), "only:");
  write(root, "skills/alone/new.txt", "x\n");
  assert.equal(select(root, base), "only: alone");
  commit(root);
  assert.equal(select(root, base), "only: alone");
  // A file that moves to another skill changes both.
  const beforeMove = git(root, "rev-parse", "HEAD").trim();
  git(root, "mv", "skills/alone/new.txt", "skills/far/new.txt");
  commit(root);
  assert.equal(select(root, beforeMove), "only: alone far");
  rmSync(join(root, "skills/near/scripts/run.sh"));
  assert.equal(select(root), "only: far near");
});

test("a path that ends with the name of a skill is a use", (t) => {
  const root = makeRepo(t);
  write(root, "skills/alone/run.sh", 'cp -R "$repo/skills/used" "$tmp"\n');
  commit(root);
  appendFileSync(join(root, "skills/used/SKILL.md"), "y\n");
  assert.equal(select(root), "only: alone far near used");
});

for (const left of ["/skills/near/", "/docs/"])
  test(`a sparse checkout without ${left} selects every skill`, (t) => {
    const root = makeRepo(t);
    const base = git(root, "rev-parse", "HEAD").trim();
    // Also when the change itself touches what the checkout leaves out.
    appendFileSync(join(root, "skills/near/SKILL.md"), "y\n");
    commit(root);
    git(root, "sparse-checkout", "set", "--no-cone", "/*", `!${left}`);
    assert.match(select(root, base), /^all: ".*" is not checked out$/);
  });

test("a scoped run in a sparse checkout reports the test file it cannot run", (t) => {
  const root = makeRepo(t);
  git(root, "sparse-checkout", "set", "--no-cone", "/*", "!/skills/near/");
  appendFileSync(join(root, "skills/alone/SKILL.md"), "y\n");
  assert.equal(run(root, "HEAD").status, 2);
});

test("a change on the base after the branch point does not count", (t) => {
  const root = makeRepo(t);
  git(root, "checkout", "-q", "-b", "topic");
  appendFileSync(join(root, "skills/alone/SKILL.md"), "y\n");
  commit(root);
  git(root, "checkout", "-q", "main");
  appendFileSync(join(root, "skills/used/SKILL.md"), "y\n");
  commit(root);
  git(root, "checkout", "-q", "topic");
  assert.equal(select(root, "main"), "only: alone");
});

for (const [name, change] of [
  ["a document", (root) => appendFileSync(join(root, "docs/a.md"), "y\n")],
  ["a file directly under skills/", (root) => write(root, "skills/x", "x\n")],
  ["a folder with no SKILL.md", (root) => write(root, "skills/n/a.sh", "x\n")],
  ["a removed skill", (root) => git(root, "rm", "-rq", "skills/alone")],
  [
    "an unusual skill name",
    (root) => write(root, "skills/a b/SKILL.md", "x\n"),
  ],
])
  test(`${name} selects every skill`, (t) => {
    const root = makeRepo(t);
    change(root);
    assert.match(select(root), /^all: ".*" is not inside a skill$/);
  });

test("the runner tests only the selected skills and names them", (t) => {
  const root = makeRepo(t);
  // A failing test in a skill the change cannot affect does not run.
  write(root, "skills/alone/tests/bad.test.sh", "exit 3\n");
  commit(root);
  appendFileSync(join(root, "skills/near/SKILL.md"), "y\n");
  const { status, out } = run(root, "HEAD");
  assert.equal(status, 0, out);
  assert.match(out, /^test-skills: testing only .* can affect: far near$/m);
  assert.match(out, /test-skills: 2 run\(s\) passed/);
  assert.doesNotMatch(out, /skills\/(alone|used)\//);
});

test("the runner tests every skill without a base, with an unknown one and on a shared change", (t) => {
  const root = makeRepo(t);
  assert.match(run(root, "").out, /test-skills: 4 run\(s\) passed/);
  const unknown = run(root, "no-such-commit");
  assert.equal(unknown.status, 0, unknown.out);
  assert.match(unknown.out, /testing every skill: the changed files since/);
  assert.match(unknown.out, /test-skills: 4 run\(s\) passed/);
  appendFileSync(join(root, "docs/a.md"), "y\n");
  const shared = run(root, "HEAD");
  assert.match(shared.out, /testing every skill: "docs\/a\.md" is not inside/);
  assert.match(shared.out, /test-skills: 4 run\(s\) passed/);
});

test("the merge commit of a pull request, cloned at depth 2, has its base as the first parent", (t) => {
  const root = makeRepo(t);
  git(root, "checkout", "-q", "-b", "topic");
  appendFileSync(join(root, "skills/alone/SKILL.md"), "y\n");
  commit(root);
  git(root, "checkout", "-q", "main");
  appendFileSync(join(root, "skills/used/SKILL.md"), "y\n");
  commit(root);
  git(root, "merge", "-q", "--no-ff", "--no-verify", "-m", "merge", "topic");
  const clone = join(emptyRepo(t), "clone");
  execFileSync("git", ["clone", "-q", "--depth=2", `file://${root}`, clone]);
  assert.equal(select(clone, "HEAD^1"), "only: alone");
});

// The rule has to find the uses that the suites of this repository rely on: a
// ship-pr suite sources a babysit-pr fixture, for example.
test("a change in this repository reaches the skills known to use it", (t) => {
  const root = emptyRepo(t);
  for (const file of git(REPO, "ls-files", "-z", "--", "skills/").split("\0")) {
    if (!file) continue;
    mkdirSync(dirname(join(root, file)), { recursive: true });
    copyFileSync(join(REPO, file), join(root, file));
  }
  commit(root);
  for (const [changed, users] of [
    ["babysit-pr", ["babysit-pr", "ship-pr"]],
    ["address-feedback", ["address-feedback", "babysit-pr"]],
    ["review", ["red-team", "review"]],
  ]) {
    writeFileSync(join(root, "skills", changed, "changed.txt"), "x\n");
    const selected = select(root).replace("only: ", "").split(" ");
    for (const user of users)
      assert.ok(selected.includes(user), `${changed}: ${selected}`);
    rmSync(join(root, "skills", changed, "changed.txt"));
  }
});
