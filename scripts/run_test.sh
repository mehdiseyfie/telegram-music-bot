#!/usr/bin/env bash
# Run the suite against a throwaway postgres.
#
# The container is deleted at the end, so durability is pure cost: the settings
# below trade crash safety for speed, which is exactly the right trade for a
# database that is not meant to survive the run. Never point these at anything
# you care about.
set -uo pipefail

CONTAINER="telegram-music-bot-test-db"
REDIS_CONTAINER="telegram-music-bot-test-redis"
PORT="${TEST_DB_PORT:-64217}"
REDIS_PORT="${TEST_REDIS_PORT:-64218}"
DB_NAME="music_bot_test"
DB_USER="postgres"
IMAGE="postgres:16-alpine"

# --fsync=off               do not wait for the disk on commit
# --synchronous_commit=off  acknowledge before the WAL is flushed
# --full_page_writes=off    skip torn-page protection
# --wal_level=minimal       no WAL detail beyond crash recovery we will never do
# --autovacuum=off          nothing lives long enough to need vacuuming
TUNING=(
  --fsync=off
  --synchronous_commit=off
  --full_page_writes=off
  --wal_level=minimal
  --max_wal_senders=0
  --autovacuum=off
)

cleanup() { docker rm --force "$CONTAINER" "$REDIS_CONTAINER" >/dev/null 2>&1 || true; }
trap cleanup EXIT

cleanup
docker run --detach --rm \
  --name "$CONTAINER" \
  --publish "127.0.0.1:$PORT":5432 \
  --env POSTGRES_HOST_AUTH_METHOD=trust \
  --env POSTGRES_USER="$DB_USER" \
  --env POSTGRES_DB="$DB_NAME" \
  --mount type=tmpfs,destination=/var/lib/postgresql/data \
  "$IMAGE" postgres "${TUNING[@]}" >/dev/null || exit 1

# Redis for the rate limiter's own tests; nothing persists, nothing to tune.
docker run --detach --rm \
  --name "$REDIS_CONTAINER" \
  --publish "127.0.0.1:$REDIS_PORT":6379 \
  redis:7-alpine redis-server --save "" --appendonly no >/dev/null || exit 1

printf 'waiting for postgres'
for _ in $(seq 1 30); do
  if docker exec "$CONTAINER" pg_isready --quiet --username "$DB_USER" --dbname "$DB_NAME"; then
    printf ' ready\n'
    break
  fi
  printf '.'
  sleep 1
done

if ! docker exec "$CONTAINER" pg_isready --quiet --username "$DB_USER" --dbname "$DB_NAME"; then
  printf '\npostgres never became ready\n'
  docker logs "$CONTAINER"
  exit 1
fi

if [ -n "${TEST_FILTER:-}" ]; then
  poetry run pytest -vv -k "$TEST_FILTER" -l --tb=short
else
  make pytest
fi
