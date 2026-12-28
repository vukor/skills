// Adds, checks or removes the search-sessions entries in Claude Code's settings.json.
//
// Usage: node settings.mjs check|plan|apply <install|uninstall> <settings.json> [<out-or-backup>]
//   check  print what is missing or wrong, exit 1 if anything is
//   plan   write the would-be file to <out>; exit 0 if it differs, 3 if not
//   apply  copy the current file to <backup>, then write in place (through a symlink)
import fs from 'node:fs';
import os from 'node:os';

const [mode, action, path, extra] = process.argv.slice(2);
const HOOK = {
  matcher: 'startup|resume|clear',
  hooks: [{
    type: 'command',
    // Summaries cost one model call per session and search does not use them.
    // No wrapper (a new machine, an uninstall): do nothing. Stdout is dropped
    // because Claude Code adds it to the model's context.
    command: '[ ! -x ~/.claude/bin/episodic-memory ] || EPISODIC_MEMORY_SKIP_SUMMARIES=1 ~/.claude/bin/episodic-memory sync --background >/dev/null',
    timeout: 10,
  }],
};
const WRAPPER = '~/.claude/bin/episodic-memory';
const ABSOLUTE_WRAPPER = os.homedir() + '/.claude/bin/episodic-memory';
const searchAndRead = (w) => ['Bash(' + w + ' search *)', 'Bash(' + w + ' read *)'];
// The only commands the skill and the agent use. Others, like `index --cleanup`, delete data.
const PERMISSIONS = searchAndRead(WRAPPER);
// From earlier versions of this script.
const OLD_PERMISSIONS = [
  'Bash(' + WRAPPER + ' *)',
  'Bash(' + ABSOLUTE_WRAPPER + ' *)',
  ...searchAndRead(ABSOLUTE_WRAPPER),
];
const isOurs = (h) => /\.claude\/bin\/episodic-memory sync\b/.test(h.command ?? '');

const before = fs.existsSync(path) ? fs.readFileSync(path, 'utf8') : '{}\n';
const settings = JSON.parse(before);
const groups = settings.hooks?.SessionStart ?? [];
const ours = groups.flatMap((g) => (g.hooks ?? []).filter(isOurs).map((hook) => ({ matcher: g.matcher, hook })));
const hookOk = ours.length === 1 && ours[0].matcher === HOOK.matcher
  && ours[0].hook.type === 'command' && ours[0].hook.command === HOOK.hooks[0].command;
const withoutOurs = groups.flatMap((g) => {
  if (!g.hooks?.some(isOurs)) return [g];
  const hooks = g.hooks.filter((h) => !isOurs(h));
  return hooks.length ? [{ ...g, hooks }] : [];
});
const allow = settings.permissions?.allow ?? [];
const hasOld = allow.some((p) => OLD_PERMISSIONS.includes(p));

if (mode === 'check') {
  let bad = 0;
  const report = (ok, found, what) => {
    console.log((ok ? 'OK       ' : found ? 'WRONG    ' : 'MISSING  ') + what);
    if (!ok) bad = 1;
  };
  report(hookOk, ours.length, 'SessionStart sync hook');
  report(!hasOld && PERMISSIONS.every((p) => allow.includes(p)), hasOld, 'permissions to search and read (only)');
  for (const [name, on] of Object.entries(settings.enabledPlugins ?? {})) {
    if (on && name.startsWith('episodic-memory@')) {
      console.log('WARNING  plugin ' + name + ' is enabled too: it adds an MCP server, a second skill and a second sync hook');
    }
  }
  process.exit(bad);
}

if (action === 'install') {
  if (!hookOk) {
    // In a group of its own: the matcher of a shared group is not ours to change.
    const { type, command } = HOOK.hooks[0];
    const hook = { ...HOOK.hooks[0], ...ours[0]?.hook, type, command };
    const at = groups.findIndex((g) => g.hooks?.some(isOurs));
    settings.hooks ??= {};
    settings.hooks.SessionStart = [...withoutOurs];
    settings.hooks.SessionStart.splice(at < 0 ? groups.length : at, 0, { ...HOOK, hooks: [hook] });
  }
  const missing = PERMISSIONS.filter((p) => !allow.includes(p));
  if (missing.length || hasOld) {
    settings.permissions ??= {};
    settings.permissions.allow = [...allow.filter((p) => !OLD_PERMISSIONS.includes(p)), ...missing];
  }
} else {
  if (ours.length) {
    if (withoutOurs.length) settings.hooks.SessionStart = withoutOurs;
    else delete settings.hooks.SessionStart;
  }
  const granted = [...PERMISSIONS, ...OLD_PERMISSIONS];
  if (allow.some((p) => granted.includes(p))) {
    settings.permissions.allow = allow.filter((p) => !granted.includes(p));
  }
}

const changed = JSON.stringify(settings) !== JSON.stringify(JSON.parse(before));
const indent = before.match(/\n([ \t]+)"/)?.[1] ?? '  ';
const after = JSON.stringify(settings, null, indent) + (before.endsWith('\n') ? '\n' : '');

if (mode === 'plan') {
  if (!changed) process.exit(3);
  fs.writeFileSync(extra, after, { mode: 0o600 });
} else if (mode === 'apply' && changed) {
  if (fs.existsSync(path)) fs.writeFileSync(extra, before, { mode: 0o600 });
  fs.writeFileSync(path, after); // follows a symlink and keeps it
}
