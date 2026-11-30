---
domain: architecture
weight: core
---
# Compliance-Aware Architecture

## Statement

HowdyBox processes sensitive information about children's communications and parental controls. All architectural decisions must consider future compliance requirements (SOC 2, NIST, FERPA, COPPA) even when full compliance is not yet implemented.

Speed is prioritized over compliance complexity in early development, but any decision that defers compliance must be explicitly documented with a remediation plan.

## Principles

1. **Never store what you don't need.** Minimize data collection and retention from the start — it's easier to never collect than to delete later.
2. **Secrets never touch code.** All credentials, tokens, and sensitive config via environment variables. No secrets in logs, error messages, or API responses.
3. **Audit trail by default.** Prefer patterns that are naturally auditable (structured logging, explicit state transitions) over those that aren't.
4. **Encrypt at rest and in transit.** TLS everywhere, encrypted database connections. Plan for field-level encryption of PII.
5. **Least privilege.** Services and users get minimum required access. API keys scoped to what they need.

## Implications

- Logging must never include PII, credentials, or call content
- Database design should separate PII from operational data where practical
- Auth must support RBAC from the start (even if only one role initially)
- Data retention policies should be designed early, even if not enforced yet
- VoIP.ms credentials must be stored securely (not plaintext in DB — environment variables or a secrets manager)

## COPPA/FERPA Posture

<!-- DRAFT (2026-11-30, openCoreManagedService WS5): pending owner and legal review. Not legal advice. -->
_Draft, pending owner and legal review._

The posture depends on who operates HowdyBox:

- **Self-hosted**: the parent runs the software on their own infrastructure with their own VoIP.ms account. HowdyBox (the project) collects nothing and is not an operator holding children's data. The design aims to follow COPPA/FERPA-friendly practice (minimal data, no call audio, and, once built, deletion and export; see CD-005) so self-hosters inherit good defaults.
- **Managed service**: HowdyBox is the operator. It holds a household's telephony configuration and call metadata for a phone used by children, so COPPA's expectations for data about children (parental notice and consent, data minimization, retention limits, parental access and deletion) are treated as applying, and the service is designed to meet them before launch. The adult account holder is the parent; HowdyBox does not collect information directly from children. FERPA is not expected to apply (HowdyBox serves families, not schools or education records), but it stays on the list so that any future school-facing use triggers a review.
- **Commitments in both modes**: no recording of call audio and no call audio passing through HowdyBox (true today). Minimal call-metadata retention and data export and deletion are commitments not yet implemented (CD-005, CD-020). The gaps that remain before a managed launch (data-processing agreement, terms of service, privacy policy, retention/deletion, per-tenant keys, shared provider credential) are tracked in `compliance-debt.md`.

## Compliance Debt Register

When a decision defers compliance, it must be logged in `product-knowledge/compliance-debt.md` with:
- What was deferred
- Why (speed, complexity, blocked by dependency)
- What compliance frameworks it affects
- Remediation plan
- Priority (P1: must fix before launch, P2: must fix before paid users, P3: address during compliance effort)

## Exceptions

None. This philosophy applies to all code, infrastructure, and operational decisions.
