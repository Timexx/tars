# Reading and judging automations: the contract

`docs/takeover.md` says what TARS has to do. This file says how it is tested. The cases are written by hand from the
concept, never from the code. Where code and case disagree, the concept decides, and a case is only changed with a reason.

## What is tested

```python
from custom_components.tars.takeover.find import async_find

result = async_find(hass, settings, history)  # -> {"found": [...], "learned": [...]}
```

- `settings`: the TARS settings (ids are entity registry ids, see `docs/architecture.md`), only read
- `history`: what really happened in the last ten days, or `None` if nothing is known
- `found`: entries as `Found` in `frontend/src/core/model.ts`, plus `entity_id`, `fingerprint` and `enabled`
- `learned`: entries as `Learned` in `frontend/src/core/model.ts`, plus `entity_id` of the automation they come from

`history` is a list of `{"lamp": entity_id, "by": entity_id or None, "at": ISO time, "on": bool, "user": bool}`. `by` is
the automation or script at the origin. `None` with `user: false` is something unknown, `user: true` a person.

## A case

One YAML file per topic in `cases/`, each a list:

```yaml
- name: motion turns the hallway light on and off
  why: the plain case, everything is written down          # which sentence of the concept it proves
  automation:                                              # as in automations.yaml. A list for several
    id: a1
    alias: Hallway light
    triggers: [...]
    actions: [...]
  scripts: {}            # optional, as in scripts.yaml
  scenes: []             # optional, as in scenes.yaml
  blueprint: {}          # optional: {path: ..., config: ...}, for automations with use_blueprint
  disabled: [a1]         # optional: switched off before reading
  history: []            # optional, `at` may be "-2d 22:00" relative to the test's now
  settings: {}           # optional: changes to the settings of the home, as a nested dictionary
  expect:
    - entity: automation.hallway_light       # or `outside: light.terrace_wall` for something unknown
      verdict: clash                         # clash, more, unsure, hand, safety, off, other
      lamps: [light.hallway_ceiling]         # certain ones only
      match: {by: motion}                    # or {by: wake}, {by: curve}, {by: phase, phase: evening, until: night, sun: true}, or null
      also: 0                                # how many other things would stop
      returns: false                         # comes back after a restart
      learned: [{what: after, minutes: 2}]   # without `from`
    # an automation that has nothing to do with light: `verdict: none`, it must not appear at all
```

Only fields named in `expect` are compared, `entity` and `verdict` are required. Every automation of the case must be in
`expect`.

## The home of the cases

`home.yaml` lists every entity the cases may use, with area, device, platform and attributes. All lamps are in rooms of
the TARS settings, except where a case says otherwise. `tests/takeover/test_cases.py` builds this home with real
registries and real integrations (`automation`, `script`, `scene`, `group`), then runs every case.

`cases/decided.yaml` holds what the concept left open and how it was decided. The docstring of `test_cases.py` lists the
less common keys of a case (`copies`, `package`, `missing`, `with`, `ran`, `broken`).
