---
name: sox
description: Run a SocratexAI action by name or phrase (/sox spec, /sox jira export, /sox list). Use on /sox or when a compiled trigger line says to run /sox <action>.
---

# sox

The one SocratexAI skill. All other SocratexAI skills are actions in a registry; this skill finds the right one and runs it.

## Steps
1. Take the text after `/sox` (or the action named by the trigger line). Empty text means `list`.
2. Resolve it. `SOCRATEX_HOME` is named in `~/.claude/CLAUDE.md`; `--project` is the current project folder.
   `python3 "$SOCRATEX_HOME/core/sox" actions resolve "<text>" --project "$PWD"`
3. Exit 0 and the output starts with `ACTION`: Read the `FILE` it names, then do what that file says. `ARGS` is what the owner added after the alias.
4. Exit 0 and no `ACTION` line (`list`): show the output to the owner as it is.
   `configure`: run `python3 "$SOCRATEX_HOME/core/sox" configure --project "$PWD"` as a background command (it serves the page until the owner closes it), read its first lines and give the owner the address it prints (it also opens the browser). Do not wait for it.
5. Exit not 0 (2 unknown, 3 ambiguous, 4 disabled in this project, 1 broken registry): show the message, run nothing and do not guess another action. For 3 ask which one was meant.

## Rules
- Never run an action the resolver did not return. A disabled action stays disabled until the project config enables it.
- The instruction file is the source of truth for the action; do not work from memory of an old skill of the same name.
- Reply to the owner in the language of their request.
