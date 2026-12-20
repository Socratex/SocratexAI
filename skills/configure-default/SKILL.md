---
name: configure-default
description: Edit the SocratexAI defaults (rule levels, editable flags, action defaults) in defaults/configurator.json through the configurator page. Only in the SocratexAI project.
---

# Configure defaults (SocratexAI project only)

Goal: change what is the default for every project, with the history in git (`defaults/configurator.json`).

## Steps
- Run `python3 "$SOCRATEX_HOME/core/sox" configure --defaults` (it opens the page with a red banner; it refuses in any other project).
- The owner flips defaults and `editable` flags, then presses Apply. Apply backs up the file and writes only `default` and `editable` of existing entries. Nothing is recompiled.
- Show `git diff defaults/configurator.json` and leave the commit to the owner's go.
- Projects with no choice of their own get the new default at their next `sox compile`; a project that chose the id keeps its choice.
