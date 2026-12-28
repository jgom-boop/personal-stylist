# Personal Stylist Concierge Agent (ADK-Python)

A root-level **Google ADK-Python** multi-agent concierge built for the **AI in 5 Days (Concierge Agents)** assessment using 100% synthetic data.

- **Synthetic Persona**: Alex Mercer, a product consultant based in Denver, CO who runs cold (60°F is light sweater weather).
- **Scope**: **User Journey #1 only** — start-of-work-week Monday–Friday outfit planning (staying home in Denver vs. travel capsules, plus optional anchor-item cooldown overrides). End-of-week wear logging and Gmail receipt scanning are intentionally out of scope.
- **Privacy Guarantee**: Contains zero real names, zero real Google Sheet IDs, zero retail order numbers, zero corporate emails, and zero committed credentials.

---

## Architecture

```mermaid
flowchart TD
    User["User Request"] --> Guardrails["StylistPolicyGuardrailPlugin + PII Redactor"]
    Guardrails --> Coordinator["personal_stylist_coordinator (Flash)"]
    Coordinator --> Sequential["weekly_outfit_pipeline (SequentialAgent)"]
    Sequential --> Parallel["context_gathering_stage (ParallelAgent)"]
    Parallel --> Climate["climate_analyst (Flash, include_contents='none')"]
    Parallel --> Wardrobe["wardrobe_analyst (Flash, include_contents='none')"]
    Climate --> Loop["outfit_design_and_audit_loop (LoopAgent, max_iterations=3)"]
    Wardrobe --> Loop
    Loop --> Composer["outfit_composer (Pro)"]
    Composer --> DetCheck["deterministic_rule_checker (BaseAgent)"]
    DetCheck --> Critic["style_policy_critic (Flash, StyleAuditVerdict, no tools)"]
    Critic --> Escalation["audit_escalation_checker (BaseAgent)"]
    Escalation -->|"Revise"| Composer
    Escalation -->|"Pass (Both)"| Presenter["plan_presenter (Flash)"]
    Presenter --> HITL["HITL Confirmation Tools (confirm_and_lock_weekly_plan / override)"]
    HITL --> Memory["Async Background Memory Consolidation + Cloud Trace"]
```

### Key Domain Rules (Constitution + Deterministic Python Checks)
- **Aesthetic**: Heritage menswear (elevated casual, rugged workwear, unstructured tailoring). Blocks formal suits, black tie, tuxedos, and women's fashion.
- **Rotation & Cooldowns**: 28-day buffer on tops (shirts/sweaters), 14-day buffer on trousers, and **never repeat the same trousers on successive days** (including Monday vs. the most recently logged workday).
- **Thermal Profile (runs cold)**: `>75F` breathable cotton/linen; `65-75F` midweight shirts/fine knit; `55-65F` light sweater weather (merino/waffle); `<55F` heavy wool, flannel, or waxed outerwear.
- **Layering & Silhouette**: Untucked by default; no crewneck sweaters over button-down collars; no textural redundancy (e.g., moleskin jacket + moleskin trousers); match trouser cut to footwear (`straight_leg` for boots, `slim_taper` for low-profile sneakers).
- **Trip Pant Packing Matrix**: Home week → 5 distinct outfits; `0–4` nights → max 3 pants (max 2 wears each); `5–9` nights → max 3 pants (max 3 wears each); `10–16` nights → max 4 pants (max 4 wears each).
- **Output Format**: 6 parts per day (Trouser, Top Layer, Outerwear, Footwear, Accessories, Belt) + Rationale (*Why it works*, *Weather fit*, *Context fit*).

---

## AgentOps Code Review Matrix (19 Criteria Evidence Index)

| # | Criterion | Concrete Implementation | Primary File(s) |
|---|---|---|---|
| 1.1 | Comprehensive tool docstrings | Google-style docstrings with purpose, when to use, Args (no `tool_context`), Returns | [weather_tools.py](app/tools/weather_tools.py), [wardrobe_tools.py](app/tools/wardrobe_tools.py), [validation_tools.py](app/tools/validation_tools.py), [hitl_tools.py](app/tools/hitl_tools.py) |
| 1.2 | Descriptive naming | Domain-specific verb-object tool names and role-specific sub-agent names | [app/tools/](app/tools/), [app/sub_agents/](app/sub_agents/) |
| 1.3 | Explicit JSON schemas | Pydantic v2 models with `Field` bounds, `StrEnum`/`Literal`, `StyleAuditVerdict` | [schemas.py](app/schemas.py) |
| 1.4 | Guided error handling | Structured error dicts with `recovery_action` (no bare `raise`) + `ReflectAndRetryToolPlugin` | [app/tools/](app/tools/), [agent.py](app/agent.py) |
| 2.1 | Robust system instructions | Dedicated constitution + `GlobalInstructionPlugin` + per-agent prompts | [prompts.py](app/prompts.py), [agent.py](app/agent.py) |
| 2.2 | History compaction | `EventsCompactionConfig`, `ContextCacheConfig`, `include_contents="none"` on analysts | [agent.py](app/agent.py), [climate_analyst.py](app/sub_agents/climate_analyst.py), [wardrobe_analyst.py](app/sub_agents/wardrobe_analyst.py) |
| 2.3 | Persistent session state | `VertexAiSessionService` on Agent Runtime, SQLite `DatabaseSessionService` locally, Firestore/SQLite `WardrobeStore` | [services.py](app/app_utils/services.py), [wardrobe_store.py](app/storage/wardrobe_store.py) |
| 2.4 | Async memory operations | `PreloadMemoryTool`, `SqliteMemoryService`, `after_agent_callback` via `create_task` | [async_memory.py](app/memory/async_memory.py), [agent.py](app/agent.py) |
| 3.1 | Multi-agent patterns | Coordinator + `SequentialAgent`, `ParallelAgent`, `LoopAgent`, custom `BaseAgent` checkers | [agent.py](app/agent.py), [policy_critic.py](app/sub_agents/policy_critic.py) |
| 3.2 | Strategic model routing | Env-driven `STYLIST_FAST_MODEL` (Flash) vs `STYLIST_PRO_MODEL` (Pro on `outfit_composer`) | [config.py](app/config.py), [outfit_composer.py](app/sub_agents/outfit_composer.py) |
| 3.3 | Guardrails and policy plugins | `StylistPolicyGuardrailPlugin` + `SafetySettings` + deterministic Python rule checker | [guardrails.py](app/plugins/guardrails.py), [validation_tools.py](app/tools/validation_tools.py) |
| 3.4 | Human-in-the-loop hooks | `FunctionTool(..., require_confirmation=True)` and conditional predicate `requires_cooldown_override_approval` | [hitl_tools.py](app/tools/hitl_tools.py) |
| 4.1 | Structured JSON logging | JSON formatter + Cloud Logging handler + `LoggingPlugin`; zero `print(` in `app/` | [logging.py](app/observability/logging.py) |
| 4.2 | Intent vs. outcome capture | `IntentOutcomePlugin` logging correlated `INTENT` / `OUTCOME` records with `latency_ms` | [intent_outcome.py](app/observability/intent_outcome.py) |
| 4.3 | Distributed tracing | OpenTelemetry `TracerProvider` + `CloudTraceSpanExporter` + `traced_span` wrappers | [tracing.py](app/observability/tracing.py) |
| 4.4 | PII redaction | Optional Cloud DLP `deidentify_content` + regex scrubber across logs, model inputs, memory | [pii_redactor.py](app/observability/pii_redactor.py) |
| 5.1 | Automated evaluation suites | Deterministic `pytest` unit suite + 8-case golden ADK evalset + `AgentEvaluator` runner | [tests/unit/](tests/unit/), [tests/eval/](tests/eval/) |
| 5.2 | Infrastructure as Code | Terraform for Agent Runtime, Firestore, IAM, Secret Manager, telemetry + GitHub Actions CI | [deployment/terraform/single-project/](deployment/terraform/single-project/), [ci.yml](.github/workflows/ci.yml) |
| 5.3 | Secure secret management | Secret Manager ADC loader with env fallback, gitignored `.env`, `.env.example`, zero keys | [config.py](app/config.py), [.env.example](.env.example), [.gitignore](.gitignore) |

---

## Local Quickstart

```bash
cp .env.example .env
uv sync --extra eval --extra lint

# Deterministic unit tests
uv run pytest tests/unit -v

# Lint, format, and type check
agents-cli lint
uv run mypy app --ignore-missing-imports

# Validate Terraform (when terraform CLI is installed)
terraform -chdir=deployment/terraform/single-project init -backend=false
terraform -chdir=deployment/terraform/single-project validate
```

### Smoke Tests & Playground
```bash
agents-cli run "I'm staying home in Denver next week starting 2026-12-28. Plan my Monday through Friday work outfits."
agents-cli run "Plan a 3-night winter work trip capsule for New York next week starting 2026-12-28."
agents-cli playground
```

### Golden Evaluations
```bash
uv run python tests/eval/run_evals.py
# Or via agents-cli:
agents-cli eval run --dataset tests/eval/datasets/personal_stylist_dataset.json
```

---

## Argolis Deployment (Terraform First)

```bash
# 1. Authenticate with your Argolis identity
gcloud auth login
gcloud auth application-default login
gcloud config set project five-days-of-ai-projectbox

# 2. Provision Firestore, IAM, Secret Manager, telemetry, and Agent Runtime
agents-cli infra single-project --project five-days-of-ai-projectbox --apply

# 3. Seed synthetic wardrobe, wear log, and weather data into Firestore
WARDROBE_BACKEND=firestore GOOGLE_CLOUD_PROJECT=five-days-of-ai-projectbox \
  uv run python scripts/seed_firestore.py

# 4. Add a non-sensitive synthetic config version in Secret Manager
printf '%s' 'synthetic-demo-config' | \
  gcloud secrets versions add personal-stylist-config \
    --data-file=- --project=five-days-of-ai-projectbox

# 5. Deploy to Agent Runtime with Secret Manager & Cloud Trace
APP_SA=$(terraform -chdir=deployment/terraform/single-project output -raw app_sa_email)
agents-cli deploy \
  --project five-days-of-ai-projectbox \
  --region us-central1 \
  --service-account "$APP_SA" \
  --secrets STYLIST_CONFIG=personal-stylist-config:latest \
  --update-env-vars WARDROBE_BACKEND=firestore,ENABLE_CLOUD_DLP=true,GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true
```
