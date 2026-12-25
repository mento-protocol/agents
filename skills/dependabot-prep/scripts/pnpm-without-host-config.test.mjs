// Runs the wrapper as a command against a fake `pnpm`. Every case has its own
// TMPDIR, so "nothing left behind" is a plain directory listing.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, test as nodeTest } from "node:test";
import { fileURLToPath } from "node:url";

const WRAPPER = fileURLToPath(
  new URL("./pnpm-without-host-config.mjs", import.meta.url),
);

function fixture(t, { pnpm = "exit 0", tmpName = "tmp" } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "pnpm-wrapper-test."));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const tmp = path.join(root, tmpName);
  const bin = path.join(root, "bin");
  fs.mkdirSync(tmp);
  fs.mkdirSync(bin);
  fs.writeFileSync(path.join(bin, "pnpm"), `#!/bin/sh\n${pnpm}\n`, {
    mode: 0o755,
  });
  const env = {
    ...process.env,
    PATH: `${bin}:${process.env.PATH}`,
    ROOT: root,
    TMPDIR: tmp,
    XDG_CONFIG_HOME: path.join(root, "host-config"),
  };
  return { root, tmp, env };
}

// A wrapper that never ends fails its case instead of stopping the whole run.
const test = (name, body) => nodeTest(name, { timeout: 20_000 }, body);

const running = new Set();
// A failed case must not leave a wrapper or its command behind. Each wrapper
// leads its own process group, so KILL reaches the command as well.
afterEach(() => {
  for (const child of running) {
    try {
      process.kill(-child.pid, "SIGKILL");
    } catch (error) {
      if (error.code !== "ESRCH") throw error;
    }
  }
});

function start({ env }, args = ["pnpm", "install"], nodeArgs = []) {
  const child = spawn(process.execPath, [...nodeArgs, WRAPPER, ...args], {
    detached: true,
    env,
    stdio: ["ignore", "pipe", "pipe"],
  });
  running.add(child);
  const result = { stdout: "", stderr: "" };
  child.stderr.on("data", (data) => (result.stderr += data));
  const done = new Promise((resolve) => {
    child.on("close", (code, signal) => {
      running.delete(child);
      resolve({ ...result, code, signal });
    });
  });
  const ready = new Promise((resolve, reject) => {
    child.stdout.on("data", (data) => {
      result.stdout += data;
      if (result.stdout.includes("ready")) resolve();
    });
    child.on("close", () => reject(new Error(`not ready: ${result.stderr}`)));
  });
  ready.catch(() => {}); // Only some cases wait for it.
  return { child, done, ready };
}

const run = (...args) => start(...args).done;

test("the command gets an empty config directory that is gone afterwards", async (t) => {
  const f = fixture(t, {
    pnpm: 'ls -A "$XDG_CONFIG_HOME" | wc -l; echo "$XDG_CONFIG_HOME|$*"; mkdir "$XDG_CONFIG_HOME/pnpm"; echo x >"$XDG_CONFIG_HOME/pnpm/rc"',
  });
  const result = await run(f, ["--", "pnpm", "install", "--ignore-scripts"]);
  assert.equal(result.code, 0, result.stderr);
  const [entries, line] = result.stdout.trim().split("\n");
  assert.equal(Number(entries), 0);
  const [directory, args] = line.split("|");
  assert.equal(path.dirname(directory), f.tmp);
  assert.equal(args, "install --ignore-scripts");
  assert.deepEqual(fs.readdirSync(f.tmp), []);
});

test("a failing command keeps its exit status", async (t) => {
  const f = fixture(t, { pnpm: "exit 42" });
  assert.equal((await run(f)).code, 42);
  assert.deepEqual(fs.readdirSync(f.tmp), []);
});

test("a command that cannot start exits 127", async (t) => {
  const f = fixture(t);
  const result = await run(f, [path.join(f.root, "missing", "pnpm")]);
  assert.equal(result.code, 127);
  assert.deepEqual(fs.readdirSync(f.tmp), []);
});

for (const signal of ["SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT"]) {
  test(`${signal} reaches the command and ends the wrapper the same way`, async (t) => {
    const f = fixture(t, { pnpm: "echo ready; exec sleep 60" });
    const { child, done, ready } = start(f);
    await ready;
    assert.equal(fs.readdirSync(f.tmp).length, 1);
    child.kill(signal);
    assert.equal((await done).signal, signal);
    assert.deepEqual(fs.readdirSync(f.tmp), []);
  });
}

test("a command that handles the signal chooses the exit status", async (t) => {
  const f = fixture(t, {
    pnpm: `trap 'test -d "$XDG_CONFIG_HOME" && exit 7' TERM; echo ready; while :; do sleep 0.1; done`,
  });
  const { child, done, ready } = start(f);
  await ready;
  child.kill("SIGTERM");
  assert.equal((await done).code, 7);
  assert.deepEqual(fs.readdirSync(f.tmp), []);
});

test("without a usable temp folder the command does not run", async (t) => {
  const f = fixture(t, { pnpm: 'touch "$ROOT/ran"' });
  f.env.TMPDIR = path.join(f.root, "missing");
  assert.equal((await run(f)).code, 1);
  assert.equal(fs.existsSync(path.join(f.root, "ran")), false);
});

// A mkdtemp that returns nothing, or a path that is not a new directory,
// must stop the run before the recursive removal can see that path.
for (const [name, returned] of [
  ["nothing", () => undefined],
  ["an empty string", () => ""],
  ["the temp folder itself", (f) => f.tmp],
  ["the bare prefix", (f) => path.join(f.tmp, "pnpm-empty-config.")],
]) {
  test(`mkdtemp returning ${name} deletes nothing`, async (t) => {
    const f = fixture(t, { pnpm: 'touch "$ROOT/ran"' });
    const bait = path.join(f.tmp, "pnpm-empty-config.");
    fs.mkdirSync(bait);
    fs.writeFileSync(path.join(bait, "keep"), "x");
    const stub = `import fs from "node:fs"; fs.mkdtempSync = () => (${JSON.stringify(returned(f))});`;
    const preload = `data:text/javascript,${encodeURIComponent(stub)}`;
    const result = await run(f, undefined, ["--import", preload]);
    assert.equal(result.code, 1, result.stderr);
    assert.equal(fs.existsSync(path.join(f.root, "ran")), false);
    assert.equal(fs.existsSync(path.join(bait, "keep")), true);
  });
}

test("a symlink inside the directory goes, its target stays", async (t) => {
  const f = fixture(t, {
    pnpm: 'ln -s "$ROOT/target" "$XDG_CONFIG_HOME/link"',
  });
  const target = path.join(f.root, "target");
  fs.mkdirSync(target);
  fs.writeFileSync(path.join(target, "keep"), "x");
  assert.equal((await run(f)).code, 0);
  assert.deepEqual(fs.readdirSync(f.tmp), []);
  assert.deepEqual(fs.readdirSync(target), ["keep"]);
});

test("a TMPDIR with spaces and a glob character works", async (t) => {
  const f = fixture(t, { tmpName: "my temp * folder" });
  const neighbour = path.join(f.root, "my temp");
  fs.mkdirSync(neighbour);
  assert.equal((await run(f)).code, 0);
  assert.deepEqual(fs.readdirSync(f.tmp), []);
  assert.equal(fs.existsSync(neighbour), true);
});

test("two runs side by side remove only their own directory", async (t) => {
  const f = fixture(t, {
    pnpm: `echo ready; while [ ! -e "$ROOT/$1" ]; do sleep 0.05; done; test -d "$XDG_CONFIG_HOME"`,
  });
  const first = start(f, ["pnpm", "one"]);
  const second = start(f, ["pnpm", "two"]);
  await Promise.all([first.ready, second.ready]);
  assert.equal(fs.readdirSync(f.tmp).length, 2);
  fs.writeFileSync(path.join(f.root, "one"), "");
  assert.equal((await first.done).code, 0);
  assert.equal(fs.readdirSync(f.tmp).length, 1);
  fs.writeFileSync(path.join(f.root, "two"), "");
  assert.equal((await second.done).code, 0);
  assert.deepEqual(fs.readdirSync(f.tmp), []);
});

test("corepack pnpm is accepted, with or without a version", async (t) => {
  const f = fixture(t);
  fs.renameSync(
    path.join(f.root, "bin", "pnpm"),
    path.join(f.root, "bin", "corepack"),
  );
  for (const name of ["pnpm", "pnpm@11.9.0"]) {
    assert.equal((await run(f, ["corepack", name, "install"])).code, 0, name);
  }
  assert.deepEqual(fs.readdirSync(f.tmp), []);
});

test("other commands and a private cache are refused", async (t) => {
  const f = fixture(t, { pnpm: 'touch "$ROOT/ran"' });
  for (const args of [
    [],
    ["gh", "pr", "list"],
    ["corepack", "yarn", "install"],
    ["pnpm", "install", "--config.cache-dir=/tmp/x"],
    ["pnpm", "install", "--cache-dir", "/tmp/x"],
  ]) {
    assert.equal((await run(f, args)).code, 2, args.join(" "));
  }
  assert.equal(fs.existsSync(path.join(f.root, "ran")), false);
});
