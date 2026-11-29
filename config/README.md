# Config

Everything here is safe to read and holds no secret. Each file has a typed model in the code, so a typo fails when the service starts, not halfway through a request.

| File | Holds | Read by |
|---|---|---|
| `models.yaml` | Providers, models with prices, and which model does which role. The only place a model ID appears | `vedic.llm.config` |
| `pipeline.yaml` | Search sizes, fusion, selection, read budget, the support check. A change needs evaluation numbers | `vedic.core.config.PipelineConfig` |
| `app.yaml` | Searched languages, spend cap, stream mode, limits, logging, operating modes | `vedic.core.config.AppConfig` |
| `library.yaml` | How the Excel export maps to tables: mantra columns, commentary column roles, exceptions, cell rules | `vedic.library.config` |

A note on YAML: `on`, `off`, `yes` and `no` are read as true and false. Quote them when you mean the word.
