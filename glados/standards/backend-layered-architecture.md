---
scope: [backend]
severity: must
keywords: [service, repository, client, architecture, layer, voipms, api]
---
# Backend Layered Architecture: Service → Repository → Client

## Standard

All backend external integrations must follow the three-layer pattern:

```
Router → Service → Repository → Client
```

### Client (`app/clients/`)
- Handles raw API communication only
- Returns Pydantic models that mirror the external API's response shape
- No business logic, no translation to domain models
- One client per external service (e.g., `voipms.py`)

### Repository (`app/repositories/`)
- Translates between external response shapes and domain models
- Maps client responses into app-owned Pydantic models
- Also handles database reads/writes when a feature touches both external APIs and Postgres
- No business logic

### Service (`app/services/`)
- Contains all business logic
- Orchestrates repository calls, applies rules, composes responses
- The only layer that routers call directly

## Rules

- Routers never call repositories or clients directly
- Client response models never appear in router response schemas
- Each layer is independently testable via dependency injection
- External API response shapes must not leak past the repository layer
