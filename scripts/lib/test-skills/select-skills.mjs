/**
 * Name the skills whose own tests a change can affect.
 *
 *   node select-skills.mjs <repo-root> <base-commit>
 *
 * scripts/test-skills.sh runs this when TEST_SKILLS_BASE is set. It prints one
 * line: `only: <skill> ...`, where the list can be empty, or `all: <reason>`.
 * The changed files are those that differ between the merge base with
 * <base-commit> and the working tree, plus the untracked ones.
 *
 * A changed skill is selected, and so is every skill that uses a selected one.
 * Skill A uses skill B when a file of A that is not Markdown names B, as a path
 * segment (`../B/`, `skills/B`) or as a quoted word, or when it is a link to
 * a file of B. A path with a glob or a variable in the place of the name
 * (`skills/<glob>/`, `../$name/`) uses every skill. Markdown is prose, which
 * a test reads only in its own skill. The rule reads the files on every run, so
 * there is no list to keep in step, and a name that means something else only
 * adds tests.
 *
 * Any changed path that is not inside a skill selects everything: the runner,
 * the workflow, a document or a deleted skill can affect any test. So does a
 * tracked file that a sparse checkout left out, because it can hold a use.
 *
 * Exit 0 with the line; any other exit means no answer, and the caller then
 * tests every skill.
 */

import { execFileSync } from "node:child_process";
import { existsSync, lstatSync, readFileSync, readlinkSync } from "node:fs";
import { join } from "node:path";

const [root, base] = process.argv.slice(2);

const git = (...args) =>
  execFileSync("git", ["-C", root, ...args], {
    encoding: "utf8",
    maxBuffer: 1 << 28,
  });
const paths = (...args) =>
  git(...args)
    .split("\0")
    .filter(Boolean);

const mergeBase = git("merge-base", base, "HEAD").trim();
const untracked = paths("ls-files", "-z", "--others", "--exclude-standard");
const changed = [
  ...paths("diff", "--name-only", "--no-renames", "-z", mergeBase, "--"),
  ...untracked,
];
const files = [...paths("ls-files", "-z", "--", "skills/"), ...untracked];

const isSkill = (name) =>
  /^[a-z0-9-]+$/.test(name) &&
  existsSync(join(root, "skills", name, "SKILL.md"));
/** The skill that holds a path, or undefined for a path outside every skill. */
const skillOf = (path) => {
  const [top, name, rest] = path.split("/");
  return top === "skills" && rest && isSkill(name) ? name : undefined;
};

/** The names in `skills` that a file of skill `owner` uses. */
function namesIn(path, owner, skills) {
  const full = join(root, path);
  if (path.endsWith(".md")) return [];
  const stat = lstatSync(full, { throwIfNoEntry: false });
  if (!stat) return [];
  // A link counts by its target, which can be gone, and by the text it leads to.
  let text = stat.isSymbolicLink() ? `${readlinkSync(full)}\n` : "";
  if (existsSync(full)) text += readFileSync(full, "utf8");
  // `skills/*/` and `../$name/` can be any skill.
  const any = /(?:skills|\.\.)\/[^/\s]*[*?${[]/.test(text);
  return skills.filter(
    (name) =>
      name !== owner &&
      (any ||
        new RegExp(
          `(?<![\\w-])${name}/|/${name}(?![\\w-])|(["'\`])${name}\\1`,
        ).test(text)),
  );
}

/** Map of each skill to the skills that use it. */
function findUsers() {
  const users = new Map();
  for (const path of files) {
    const owner = skillOf(path);
    if (owner && !users.has(owner)) users.set(owner, new Set());
  }
  const skills = [...users.keys()];
  for (const path of files) {
    const owner = skillOf(path);
    if (!owner) continue;
    for (const used of namesIn(path, owner, skills)) users.get(used).add(owner);
  }
  return users;
}

function select() {
  // `git ls-files -t` marks a file that a sparse checkout left out with "S".
  const absent = paths("ls-files", "-z", "-t").find((l) => l.startsWith("S "));
  if (absent !== undefined)
    return `all: ${JSON.stringify(absent.slice(2))} is not checked out`;
  const outside = changed.find((path) => !skillOf(path));
  if (outside !== undefined)
    return `all: ${JSON.stringify(outside)} is not inside a skill`;
  // CI installs every requirements.txt into one environment for all suites.
  const shared = changed.find((path) =>
    /^skills\/[^/]+\/requirements\.txt$/.test(path),
  );
  if (shared !== undefined)
    return `all: ${JSON.stringify(shared)} sets packages for all suites`;
  const users = findUsers();
  // A Set visits the members added while it is walked, so this follows users
  // of users.
  const selected = new Set(changed.map(skillOf));
  for (const name of selected)
    for (const user of users.get(name) ?? []) selected.add(user);
  return `only: ${[...selected].sort().join(" ")}`;
}

console.log(select());
