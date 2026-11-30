# Security Policy

> **DRAFT: pending owner review.** Before this notice is removed, private
> vulnerability reporting must be turned on for this repository (Settings →
> Code security → Private vulnerability reporting). The reporting channel
> below does not work until it is.

HowdyBox manages home phone lines used by children, including parental
controls, provider credentials, and call records, so security reports are
taken seriously.

## Reporting a vulnerability

**Do not open a public issue, pull request, or discussion for a security
problem.**

Report it privately through GitHub: open this repository's **Security** tab
and choose **Report a vulnerability**. This creates a private security
advisory that only you and the maintainers can see.

Please include:

- what the problem is and what an attacker could do with it,
- steps to reproduce, or a proof of concept,
- the version or commit you tested, and whether you used a self-hosted
  deployment,
- any suggested fix.

Do not include real phone numbers, provider credentials, or anyone's call
records in a report. Use placeholders.

## What to expect

- An acknowledgement of your report, and a first assessment once the problem
  is reproduced.
- Updates in the private advisory while a fix is prepared.
- Credit in the published advisory when the fix is released, if you want it.

This is a small project, so no response times are guaranteed.

## Scope

In scope: the code in this repository (backend, frontend, database
migrations, Docker Compose setup).

Out of scope:

- Problems in VoIP.ms or other third-party services. Report those to the
  service.
- Self-hosted deployments that are misconfigured contrary to the setup
  instructions (for example, a missing or weak `ENCRYPTION_KEY` or
  `JWT_SECRET`, or cookies served over plain HTTP).
- Denial of service through traffic volume alone.

Please do not test against deployments or phone lines you do not own.

## Supported versions

Security fixes are made on the `main` branch and included in the next
release. Older releases do not receive backported fixes.
