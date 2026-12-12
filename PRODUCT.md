# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

React + TypeScript + Vite (from `docs/tasks/SENTRA_M4_Frontend_Product_Tasks.md`). 3D map: three.js via @react-three/fiber, bundled locally. No CDN at runtime.

## Users

Event supervisors and command-center operators at a large music festival, working a laptop in a staff HQ during the event. Their job: see every open incident and every responder, confirm AI proposals, dispatch the right team, and escalate — often while the public internet is down.

## Product Purpose

SENTRA is offline-first emergency coordination for event staff. Phones relay messages over a BLE mesh to a local Edge Hub; the web command center shows incidents, staff, crowd and network state and lets a human accept or override AI triage and dispatch. Success: the supervisor can follow, confirm and coordinate an incident from the dashboard without a terminal and without public internet.

## Positioning

Works when the network does not: a local hub fed by a Bluetooth mesh, with AI that only proposes and a human who always decides.

## Operating Context

- Demo venue: Beach Please festival, Costinești (Black Sea coast, Romania). Layout is an approximation authored for the demo, not an official site plan.
- Hackathon prototype, 48 hours; contracts in `shared/contracts/`, synthetic mocks in `shared/mocks/`, events in `shared/protocols/signalr-events.md`.
- Departments: medical, security, fire/safety, logistics/technical. Incident lifecycle: reported → classified → assigned → acknowledged → in progress → resolved.

## Capabilities and Constraints

- Must run fully offline: map and assets stored locally, no tile servers, no CDN fonts.
- Simulated or synthetic data must be labelled as such; measured metrics are never invented.
- Critical alerts must never be hidden by filters; stale/unknown data is distinct from healthy.
- AI output shows uncertainty and missing information and always requires human review.
- UI language: English.

## Evidence on Hand

Only synthetic fixtures (`shared/mocks/`). No real telemetry, customers or benchmarks exist; none may be fabricated.

## Product Principles

1. The human decides; AI proposes with visible uncertainty.
2. Unknown is never shown as healthy.
3. Critical alerts survive every filter until acknowledged.
4. Offline is the normal case, not an error.

## Accessibility & Inclusion

Accessible contrast for status colors; status never conveyed by color alone.
