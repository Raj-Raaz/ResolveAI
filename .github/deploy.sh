#!/usr/bin/env bash
set +x
set -euo pipefail
umask 077

fail() { echo "$1" >&2; exit "${2:-1}"; }
for tool in bash docker flock curl timeout ss awk grep df mktemp rm rmdir sleep; do
    command -v "$tool" >/dev/null || fail "Missing utility: $tool" 60
done
timeout --version >/dev/null || fail "GNU timeout required" 60

exec 9>"$HOME/.resolveai-deploy.lock"
flock -n 9 || exit 1
IFS= read -r registry_token
IFS= read -r database_url
IFS= read -r groq_key
IFS= read -r jwt_key

name=resolveai
owner=io.resolveai.deployment
old=
rollback=
candidate=
discard=
export DOCKER_CONFIG
DOCKER_CONFIG=$(mktemp -d)

wait_healthy() {
    for attempt in {1..30}; do
        if [[ $(docker inspect -f '{{.State.Health.Status}}' "$1") == healthy ]] &&
            curl --noproxy '*' -fsS --max-time 2 http://127.0.0.1:8001/health |
                grep -Eq '"status"[[:space:]]*:[[:space:]]*"healthy"'; then
            return 0
        fi
        sleep 3
    done
    return 1
}

cleanup() {
    rm -f -- "$DOCKER_CONFIG/config.json"
    rmdir "$DOCKER_CONFIG" 2>/dev/null || true
    if [[ -n "$candidate" ]]; then
        echo "Health check or startup failed. Removing the new ResolveAI container."
        docker rm -f "$candidate" || true
    fi
    if [[ -n "$rollback" ]]; then
        docker rename "$rollback" "$name" && docker start "$rollback" &&
            wait_healthy "$rollback" || exit 70
    fi
    if [[ -n "$discard" ]]; then
        docker image rm "$discard" || true
    fi
}
trap cleanup EXIT
trap 'exit 1' TERM INT HUP

check_host() {
    local available containers current listeners port_users state binding
    available=$(awk '$1 == "MemAvailable:" && $3 == "kB" {print $2}' /proc/meminfo) ||
        fail "Cannot read available memory." 61
    [[ "$available" =~ ^[0-9]+$ ]] && (( available >= 4194304 )) ||
        fail "Need at least 4 GiB available RAM." 61

    # Docker can publish a port via NAT without a listener visible to ss.
    containers=$(docker ps -a --no-trunc --format '{{.ID}} {{.Names}} {{.Ports}}') ||
        fail "Cannot list containers." 62
    current=$(awk '$2 == "resolveai" {print $1}' <<< "$containers")
    if grep -qE '^[^ ]+ resolveai-previous( |$)' <<< "$containers"; then
        fail "Previous deployment needs inspection." 62
    fi
    if [[ "$1" == initial ]]; then
        old=$current
    elif [[ "$current" != "$old" ]]; then
        fail "ResolveAI changed during the pull." 62
    fi
    listeners=$(ss -H -ltn 'sport = :8001' | awk 'NF < 4 {exit 1} {print $4}') ||
        fail "Cannot inspect TCP port 8001." 63
    port_users=$(awk '{
        for (i=3; i<=NF; i++) if ($i ~ /->.*\/tcp/) {
            sub(/->.*/, "", $i)
            sub(/^.*:/, "", $i)
            n=split($i, p, "-")
            if (p[1]+0 <= 8001 && p[n]+0 >= 8001) print $1
        }
    }' <<< "$containers")
    if [[ -z "$old" ]]; then
        [[ -z "$listeners" && -z "$port_users" ]] || fail "Port 8001 is occupied." 63
        return
    fi
    # Only replace the same running, labelled container with our exact binding.
    state=$(docker inspect -f "{{.State.Status}}:{{index .Config.Labels \"$owner\"}}" "$old") ||
        fail "Cannot inspect ResolveAI." 62
    [[ "$state" == "running:$GITHUB_REPOSITORY" ]] || fail "Unexpected owner or state." 62
    binding=$(docker port "$old" 8000/tcp) || fail "Cannot read port binding." 63
    [[ "$port_users" == "$old" && "$binding" == 127.0.0.1:8001 &&
        ( -z "$listeners" || "$listeners" == "$binding" ) ]] ||
        fail "Cannot verify ResolveAI port binding." 63
}

check_host initial
if [[ -n "$old" ]]; then
    previous_image=$(docker inspect -f '{{.Config.Image}}' "$old")
fi

# Reserve extra space on the first pull for compressed and extracted layers.
check_disk() {
    local free
    free=$(df -Pm / | awk 'NR==2 {print $4}') || fail "Cannot read disk space." 64
    [[ "$free" =~ ^[0-9]+$ ]] && (( free >= $1 )) || fail "Insufficient disk space." 64
}
required=6656
if [[ -n "$old" ]]; then required=4096; fi
check_disk "$required"
printf '%s\n' "$registry_token" | timeout 30 docker login ghcr.io -u "$GITHUB_ACTOR" --password-stdin
unset registry_token
timeout 300 docker pull -q "$IMAGE"
rm -f -- "$DOCKER_CONFIG/config.json"
if [[ "${previous_image:-}" != "$IMAGE" ]]; then
    discard=$IMAGE
fi
check_disk 2048

check_host recheck
if [[ -n "$old" ]]; then
    docker rename "$old" "$name-previous"
    rollback=$old
    docker stop "$old"
fi
candidate=$(DATABASE_URL="$database_url" GROQ_API_KEY="$groq_key" JWT_SECRET_KEY="$jwt_key" \
    docker create --name "$name" --label "$owner=$GITHUB_REPOSITORY" \
    --cpus=1 --memory=2g --memory-swap=2g --restart unless-stopped \
    --log-opt max-size=5m --log-opt max-file=2 \
    -p 127.0.0.1:8001:8000 -e OMP_NUM_THREADS=1 \
    -e DATABASE_URL -e GROQ_API_KEY -e JWT_SECRET_KEY \
    --health-cmd="python -c 'import urllib.request; urllib.request.urlopen(\"http://127.0.0.1:8000/health\", timeout=3)'" \
    --health-interval=15s --health-timeout=5s --health-start-period=60s "$IMAGE")
unset database_url groq_key jwt_key
docker start "$candidate"
wait_healthy "$candidate"
candidate=
rollback=
discard=
if [[ -n "$old" ]]; then
    docker rm "$old"
    if [[ "$previous_image" == "${IMAGE%@*}@sha256:"* && "$previous_image" != "$IMAGE" ]]; then
        docker image rm "$previous_image" || true
    fi
fi
