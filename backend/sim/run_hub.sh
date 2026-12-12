#!/usr/bin/env bash
# Start the SENTRA hub in Demo mode with local test credentials (no Supabase needed).
# Test-only secrets: never use these for a real event.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
[ -f "$HERE/gateway.key" ] || openssl rand -base64 32 > "$HERE/gateway.key"
cd "$HERE/.."
exec env \
  ASPNETCORE_ENVIRONMENT=Demo \
  Supabase__JwtSecret="$(cat "$HOME/.config/sentra/simulation.secret" 2>/dev/null || echo sentra-local-simulation-secret-0123456789abcdef)" \
  Gateway__Keys__pi1="$(cat "$HERE/gateway.key")" \
  Gateway__KeyEvents__pi1=00000000-0000-0000-0000-000000000001 \
  ConnectionStrings__Sentra="Data Source=$HERE/sentra-sim.db" \
  dotnet run --project src/Sentra.Api
