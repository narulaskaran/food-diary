#!/bin/sh
# Build the image, start an empty diary, log a meal, restart, and read it back.
# Uses its own project name, port and volume, and removes them afterwards.
set -eu
cd "$(dirname "$0")/.."
export PORT="${CHECK_PORT:-18084}" COMPOSE_PROJECT_NAME=food-diary-check
unset DATA_DIR BIND_ADDRESS DIARY_USER ALLOWED_HOSTS
trap 'docker compose --env-file /dev/null down --volumes >/dev/null 2>&1' EXIT
run() { docker compose --env-file /dev/null "$@"; }

run up --build --detach --wait food-diary
food() { FOOD_DIARY_URL="http://127.0.0.1:$PORT" python3 cli/food "$@"; }
food setup --timezone America/Chicago --cal 2000 --protein 120 --fiber 30
food log "Oatmeal, 1 cup" --cal 150 --protein 5 --fiber 4
run exec -T food-diary food-diary backup
run restart food-diary
run up --detach --wait food-diary
food day | grep "Oatmeal, 1 cup"
curl -fsS "http://127.0.0.1:$PORT/" | grep -q "<title>Food diary</title>"
echo "Docker check passed."
