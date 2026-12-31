#!/usr/bin/env bash
# Run from the repository root. All host probes and Docker operations are fakes.
set -euo pipefail
export HOME
HOME=$(mktemp -d)
trap 'rm -rf -- "$HOME"' EXIT
export IMAGE=ghcr.io/test/resolveai@sha256:new GITHUB_ACTOR=test GITHUB_REPOSITORY=test/resolveai

flock() { :; }
sleep() { :; }
df() {
    [[ $mode != diskError ]] || return 1
    if [[ $mode == lateDisk && $pulled == yes ]]; then echo header; else printf 'header\nroot 0 0 8100\n'; fi
}
curl() { echo '{"status":"healthy"}'; }
timeout() { [[ $1 == --version ]] || { shift; "$@"; }; }
command() {
    if [[ $mode == missing && $2 == curl ]]; then return 1; fi
    builtin command "$@"
}
awk() {
    if [[ ${2:-} != /proc/meminfo ]]; then builtin command awk "$@"; return; fi
    case "$mode:$pulled" in
        low:*|lateLow:yes) echo 4194303 ;;
        unknown:*) echo invalid ;;
        *) echo 4194304 ;;
    esac
}
ss() {
    case "$mode:$pulled" in
        ssError:*) return 1 ;;
        busy:*|lateBusy:yes) echo "LISTEN 0 10 0.0.0.0:8001 0.0.0.0:*" ;;
        fresh:*|nat:*|range:*) ;;
        *) echo "LISTEN 0 10 127.0.0.1:8001 0.0.0.0:*" ;;
    esac
}
docker() {
    echo "$*" >> "$HOME/log"
    case "$1" in
        ps)
            echo "other chatbot 127.0.0.1:8000->8000/tcp"
            case "$mode:$pulled" in
                fresh:*|busy:*) ;;
                dockerError:*) return 1 ;;
                range:*) echo "third unrelated 0.0.0.0:8000-8003->9000-9003/tcp" ;;
                changed:yes) echo "different resolveai 127.0.0.1:8001->8000/tcp" ;;
                *) echo "old resolveai 127.0.0.1:8001->8000/tcp" ;;
            esac ;;
        inspect)
            case "$*" in
                *Labels*) if [[ $mode == foreign ]]; then echo running:other; else echo running:test/resolveai; fi ;;
                *Config.Image*) echo ghcr.io/test/resolveai@sha256:old ;;
                *Health*) if [[ $mode == rollback && $4 == new ]]; then echo unhealthy; else echo healthy; fi ;;
            esac ;;
        port) if [[ $mode == wrong ]]; then echo 0.0.0.0:8001; else echo 127.0.0.1:8001; fi ;;
        login) read -r token ;;
        pull) pulled=yes ;;
        create) echo new ;;
        rename|stop|start|rm|image) : ;;
        *) return 99 ;;
    esac
}

for mode in fresh upgrade nat missing low unknown ssError dockerError diskError busy range foreign wrong lateLow lateBusy lateDisk changed rollback; do
    : > "$HOME/log"
    pulled=no
    set +e
    (source .github/deploy.sh) <<< $'token\ndb\ngroq\njwt' 2>"$HOME/error"
    code=$?
    set -e
    case "$mode" in
        fresh) [[ $code == 0 ]] && grep -qx 'start new' "$HOME/log" || exit 1 ;;
        upgrade|nat) [[ $code == 0 ]] && grep -qx 'rm old' "$HOME/log" || exit 1 ;;
        rollback) [[ $code == 1 ]] && grep -qx 'start old' "$HOME/log" || exit 1 ;;
        *)
            (( code >= 60 && code <= 64 )) || exit 1
            if grep -Eq '^(stop|rename|create|start|rm) ' "$HOME/log"; then exit 1; fi
            case "$mode" in
                late*|changed) grep -q '^pull ' "$HOME/log" ;;
                *) if grep -Eq '^(login|pull) ' "$HOME/log"; then exit 1; fi ;;
            esac ;;
    esac
    if grep -Eq 'other|chatbot|third|unrelated' "$HOME/log"; then exit 1; fi
    echo "$mode passed"
done
