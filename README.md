# VoIP Manager

A management application that turns a vintage rotary phone (or any analog phone) into a parent-controlled home phone for kids — no screens, no apps, no smartphones.

Parents get a guided setup experience, parental controls that no other home phone solution offers, and full visibility into their child's phone activity. Kids get a real phone with real character that they can answer independently.

## Why This Exists

The home landline is dead, but the need for one isn't. Kids aged 5-14 need a way for friends and family to reach them directly, and parents need that to happen without handing over a screen. Setting up a VoIP-based home phone is the most affordable and capable option (~$3-4/month for the underlying service), but the process demands days of research, SIP configuration, and telecom knowledge.

This project wraps the [VoIP.ms](https://voip.ms) API to make that setup accessible to any parent who can plug in a router.

## What It Does

- **Guided setup wizard** — from hardware sourcing through first test call
- **Parental controls** — contact whitelisting, time-of-day restrictions, call filtering
- **Spam & robocall protection** — VoIP.ms filtering, Do Not Call guidance, Nomorobo integration
- **Call log dashboard** — incoming/outgoing history, caller identification, missed calls
- **Balance visibility** — account balance, usage summary, low-balance alerts

## How It Works

```
┌─────────────────┐       ┌─────────────────┐       ┌─────────────┐
│   React SPA     │──────▶│   FastAPI        │──────▶│  PostgreSQL │
│   (Vite)        │  API  │   (Python)       │  ORM  │             │
│                 │◀──────│                  │◀──────│             │
└─────────────────┘       │   ┌───────────┐  │       └─────────────┘
                          │   │ VoIP.ms   │  │
                          │   │ API Client │  │
                          │   └───────────┘  │
                          └─────────────────┘
```

**Two deployment models:**

- **Self-hosted (open source)**: Bring your own VoIP.ms account. Single `docker-compose up` deployment.
- **Hosted service** (future): Bring your own device, we handle the VoIP. Managed accounts via VoIP.ms reseller API.

## Tech Stack

| Layer | Choice |
|-------|--------|
| Frontend | React + Vite + Tailwind CSS + TanStack Query |
| Backend | FastAPI (Python 3.12+) + Pydantic v2 |
| Database | PostgreSQL + SQLModel + Alembic |
| Type sharing | Pydantic → OpenAPI → orval → TypeScript |
| Auth | Auth.js (Google, Facebook, Apple OAuth) |

Full details in [TECH_STACK.md](TECH_STACK.md).

## Hardware

The minimum setup is:

| Component | Example | Approx. Cost |
|-----------|---------|-------------|
| ATA (analog telephone adapter) | Grandstream HT801 | ~$35 |
| Analog phone | Any corded phone, rotary or touchtone | $10-50 |
| Ethernet cable | Cat5e or better | ~$5 |

Total hardware cost: **~$50-90**. No proprietary devices, no vendor lock-in.

## Project Status

**Phase**: Planning — architecture and roadmap defined, implementation not yet started.

See [ROADMAP.md](ROADMAP.md) for the full release plan.

## Documentation

- [MISSION.md](MISSION.md) — Product mission and competitive positioning
- [TECH_STACK.md](TECH_STACK.md) — Architecture and technology choices
- [ROADMAP.md](ROADMAP.md) — Release milestones and feature backlog
- [docs/voipms/](docs/voipms/) — VoIP.ms API reference
- [docs/market-analysis/](docs/market-analysis/) — Competitive landscape research

## License

TBD
