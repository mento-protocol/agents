#!/usr/bin/env node
// Run one pnpm command without the host's global pnpm config, and leave no
// temp folder behind. references/release-age.md says when to use it.
//
//   node pnpm-without-host-config.mjs [--] pnpm install --lockfile-only …
//
// pnpm reads its global config.yaml below XDG_CONFIG_HOME. This script points
// that variable, for the one command only, at a new empty directory and
// removes the directory when the command ends, also after a failure or an
// interruption. SIGKILL, or a fatal signal not in FORWARDED, can leave it
// behind; it then holds no cache. A hangup ends the command even under nohup,
// because Node replaces the inherited "ignore" when it handles SIGHUP.
//
// Exit status: the command's own; the same signal when a signal ended it;
// 1 when no directory could be created and 127 when the command could not
// start; 2 for a wrong call.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const FORWARDED = ["SIGHUP", "SIGINT", "SIGQUIT", "SIGTERM"];

function fail(status, message) {
  console.error(`pnpm-without-host-config: ${message}`);
  process.exit(status);
}

function parseCommand(argv) {
  const command = argv[0] === "--" ? argv.slice(1) : argv;
  const [program, first] = command;
  const isPnpm =
    path.basename(program ?? "") === "pnpm" ||
    (path.basename(program ?? "") === "corepack" &&
      /^pnpm(@|$)/.test(first ?? ""));
  // Other tools would lose their login or identity under an empty config.
  if (!isPnpm) fail(2, "the command must be `pnpm …` or `corepack pnpm …`");
  // A cache per command cost 100-900 MB each and was never removed.
  if (command.some((arg) => /^--(config\.)?cache-?dir(=|$)/i.test(arg))) {
    fail(
      2,
      "keep pnpm's shared cache; for a stale entry run `pnpm cache delete <package>`",
    );
  }
  return command;
}

function createEmptyDirectory() {
  const prefix = path.join(path.resolve(os.tmpdir()), "pnpm-empty-config.");
  const directory = fs.mkdtempSync(prefix);
  // Cleanup deletes this path recursively, so accept only a new directory.
  if (!directory?.startsWith(prefix) || directory.length <= prefix.length) {
    throw new Error("mkdtemp returned no new directory");
  }
  return directory;
}

const [program, ...args] = parseCommand(process.argv.slice(2));

let child;
// Installed before the directory exists. Node runs a handler only after this
// synchronous code, so the command has started by then.
for (const signal of FORWARDED) process.on(signal, () => child?.kill(signal));

let directory;
try {
  directory = createEmptyDirectory();
} catch (error) {
  fail(1, `no temp directory, command not run: ${error.message}`);
}

function removeDirectory() {
  try {
    // Removes a symlink inside the directory, never its target.
    fs.rmSync(directory, { recursive: true, force: true, maxRetries: 3 });
  } catch (error) {
    console.error(
      `pnpm-without-host-config: could not remove ${directory}: ${error.message}`,
    );
  }
}
process.on("exit", removeDirectory);

child = spawn(program, args, {
  stdio: "inherit",
  env: { ...process.env, XDG_CONFIG_HOME: directory },
});
child.on("error", (error) => {
  if (child.pid === undefined) fail(127, `cannot start: ${error.message}`);
});
child.on("exit", (code, signal) => {
  if (signal === null) process.exit(code);
  // End by the same signal, so the caller sees an interrupted command. No
  // "exit" event fires for a signal death, so clean up first.
  removeDirectory();
  for (const name of FORWARDED) process.removeAllListeners(name);
  process.kill(process.pid, signal);
  // The signal may be blocked or ignored by the caller.
  setTimeout(() => process.exit(128 + os.constants.signals[signal]), 1000);
});
