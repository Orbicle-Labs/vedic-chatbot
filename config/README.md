# Config

Everything here is safe to read and holds no secret. Every change here needs the other developer's approval, even in a file that a session owns. Save it in a commit of its own, and `uv run poe status` will flag the pull request.

| File | Holds | Owned by |
|---|---|---|
| `models.yaml` | Model IDs, prices and which model does which job. The only place a model ID may appear | Session D |
| `pipeline.yaml` | Which search arms are on, their weights and sizes. A change needs test numbers | Session B |
| `app.yaml` | Scope, limits, spend cap, logging | Session D |
| `tables.yaml` | The commentary columns of every work. Created from `legacy/c2/c2_config.yaml` in task A0.1 | Session A |
| `taxonomy/` | The topic list, one file per version. Added in task A2.3 | Session A |

A note on YAML: do not use `on`, `off`, `yes` or `no` as keys. YAML reads them as true and false. That is why arms use `enabled`.
