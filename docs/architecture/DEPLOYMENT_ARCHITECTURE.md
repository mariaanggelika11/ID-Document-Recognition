# Deployment architecture

```mermaid
flowchart LR
 U[Authorized operator] --> G[TLS and authenticating gateway: required for shared hosting]
 G --> N[Next.js frontend container]
 subgraph private[Private service network]
 N --> F[FastAPI container: service API key]
 F --> W[Bounded CPU inference]
 W --> M[Model-only cache volume]
 end
```

Local Compose publishes Next.js on loopback only. Backend has no host port; use `docker compose exec backend` for diagnostics. Do not add a public port just to simplify troubleshooting. Docker configuration is a development baseline until executed on a supported Docker host.

CPU is the default. GPU requires a compatible Linux CUDA/Paddle image, device runtime, separately pinned packages and benchmark evidence; setting `OCR_DEVICE=gpu:0` alone does not provide GPU support. Model cache must contain only trusted weights, never documents.

Release: build immutable images and record source SHA, dependency lock, model identifiers/checksums and evaluation report. Run core and transport tests, staging synthetic inference, capacity and timeout checks. Promote only after approval under the host's normal process. Roll back image and model-cache revision together. In-flight requests may finish during drain; no durable job queue is implemented.
