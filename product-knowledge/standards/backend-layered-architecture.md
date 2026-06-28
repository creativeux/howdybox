---
scope: [backend]
severity: must
keywords: [service, repository, client, architecture, layer, voipms, api]
---
# Backend Layered Architecture: Service → Repository → Client

## Standard

All backend external integrations must follow the layered pattern:

```
Router → Service → Repository → Client
```

The layers describe responsibilities and direction of dependency, not a strict call chain: the **service** is the orchestrator and owns I/O. In the deployed code it calls the `VoipMsClient` directly to perform the request, then hands the raw response to a **stateless repository translator** (`to_domain()`) to convert it into a domain model. The repository is the **translator + DB persistence** layer, not the I/O gateway.

### Client (`app/clients/`)
- Handles raw API communication only
- Returns Pydantic models that mirror the external API's response shape
- No business logic, no translation to domain models
- One client per external service (e.g., `voipms.py`)

### Repository (`app/repositories/`)
- **Translator + DB persistence**, not the external-I/O gateway
- Exposes stateless `to_domain()`-style translators that map raw client response shapes into app-owned domain models
- Handles database reads/writes when a feature persists state
- No business logic, no outbound API calls of its own

### Service (`app/services/`)
- Contains all business logic and **owns I/O**: it calls the `VoipMsClient` directly for external requests
- Passes raw client responses through the repository translator to obtain domain models
- Orchestrates, applies rules, composes responses
- The only layer that routers call directly

## Rules

- Routers never call repositories or clients directly
- Client response models never appear in router response schemas
- Each layer is independently testable via dependency injection
- **Leak rule**: external API response shapes must not reach routers or API response schemas. A raw client response may transit the service as `raw` before translation, but it must be converted to a domain model (via the repository translator) before it is returned or composed into a response schema.
