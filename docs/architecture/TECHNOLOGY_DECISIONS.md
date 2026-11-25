# Technology decisions

## ADR-001 — Stateless separated runtime (accepted)

Next.js App Router and FastAPI keep browser workflow separate from Python CV dependencies. No database because no confirmed retention requirement exists. HMAC tokens preserve server result integrity during corrections. Tradeoff: stateless corrections cannot provide a durable audit history or operator identity attribution. A future multi-tenant product requires identity, authorization, tenant isolation and explicit retention design.

## ADR-002 — PaddleOCR baseline (accepted, requires measured evaluation)

Use the official 3.x prediction interface through one adapter, with fixed dependency versions and explicit models. Paddle can run locally on CPU, avoiding third-party identity-data transfer. Tradeoff: native runtime and model downloads are substantial and platform dependent. Neither engine selection nor package pinning establishes nationwide accuracy. See `docs/ai/AI_MODEL_SELECTION.md` and actual test report.

## ADR-003 — Evidence-first deterministic extraction (accepted)

Combine label aliases, boxes, relative position and type checks; generic fallback plus versioned profile registry. Keep missing/ambiguous fields unresolved. Tradeoff: more review on unfamiliar layouts; justified until representative authorized data exists. No LLM/VLM call or proprietary MiniAiLive dependency.

## ADR-004 — Service key and local binding (accepted for development)

Backend uses a non-public service key held by Next.js. Bind local development to loopback; Compose exposes frontend only on 127.0.0.1. This does not authenticate individual users. Public access is blocked by deployment policy until an authenticating TLS gateway and operational review exist.

## ADR-005 — Conservative support claims (accepted)

51-entry registry and synthetic fixtures are infrastructure. A jurisdiction/layout becomes validated only with authorized sample counts, documented split, executed metrics and acceptance signoff. Avoid invented state templates and synthetic-to-real extrapolation.
