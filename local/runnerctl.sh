#!/usr/bin/env bash
set -euo pipefail

project_dir="$(cd "$(dirname "$0")/.." && pwd)"
label=com.arena.local-runner
domain="gui/$(id -u)"
service="$domain/$label"
plist_dir="$HOME/Library/LaunchAgents"
plist="$plist_dir/$label.plist"
state_dir="$HOME/.arena"
log_dir="$state_dir/logs"
runner_log="$log_dir/runner.log"
port="${ARENA_PORT:-3460}"
lock_path="$state_dir/run/runner.lock"
tunnel_plist="$plist_dir/com.arena.model-tunnel.plist"

usage() {
  echo "usage: arena runner {install|start|stop|restart|status|logs}" >&2
}

dependencies_ready() {
  [[ -d "$project_dir/node_modules" \
    && -x "$project_dir/.arena-local-gemma/bin/optiq" \
    && -x "$project_dir/.arena-local-qwen/bin/mlx_vlm.server" ]]
}

loaded() {
  launchctl print "$service" >/dev/null 2>&1
}

running() {
  local details
  details=$(launchctl print "$service" 2>/dev/null) || return 1
  /usr/bin/grep -q '^[[:space:]]*state = running$' <<<"$details"
}

bootstrap_runner() {
  local bootstrap_error=""
  for _ in {1..40}; do
    if bootstrap_error=$(launchctl bootstrap "$domain" "$plist" 2>&1); then
      return 0
    fi
    /bin/sleep 0.25
  done
  echo "$bootstrap_error" >&2
  return 1
}

runner_lock_free() {
  /usr/bin/python3 - "$lock_path" <<'PY'
import fcntl, pathlib, sys
path=pathlib.Path(sys.argv[1]); path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
with path.open("a+") as handle:
    try: fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError: raise SystemExit(1)
PY
}

write_plist() {
  /bin/mkdir -p "$plist_dir" "$log_dir"
  [[ ! -L "$plist" ]] || { echo "refusing symlinked launch agent: $plist" >&2; exit 75; }
  local temporary
  temporary=$(/usr/bin/mktemp "$plist_dir/.$label.XXXXXX")
  /usr/bin/plutil -create xml1 "$temporary"
  /usr/libexec/PlistBuddy -c "Add :Label string $label" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :ProgramArguments array" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :ProgramArguments:0 string /usr/bin/python3" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :ProgramArguments:1 string $project_dir/local/launch.py" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :WorkingDirectory string $project_dir" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables dict" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables:HOME string $HOME" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables:PATH string /usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables:ARENA_PORT string $port" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables:ARENA_RUNNER string 1" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables:ARENA_TUNNEL_PLIST string $tunnel_plist" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :RunAtLoad bool true" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :KeepAlive dict" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :KeepAlive:SuccessfulExit bool false" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :ThrottleInterval integer 60" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :ExitTimeOut integer 120" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :ProcessType string Interactive" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :StandardOutPath string $runner_log" "$temporary"
  /usr/libexec/PlistBuddy -c "Add :StandardErrorPath string $runner_log" "$temporary"
  /bin/chmod 600 "$temporary"
  /bin/mv "$temporary" "$plist"
  /usr/bin/plutil -lint "$plist" >/dev/null
}

install_runner() {
  dependencies_ready || { echo "Arena model dependencies are missing; run 'make local-setup' first." >&2; exit 66; }
  if loaded; then launchctl bootout "$service"; fi
  write_plist
  bootstrap_runner
  echo "Arena runner installed and starting."
}

start_runner() {
  dependencies_ready || { echo "Arena model dependencies are missing; run 'make local-setup' first." >&2; exit 66; }
  if ! loaded && ! runner_lock_free; then
    echo "Arena foreground stack owns the runner lock; stop it before starting the persistent runner." >&2
    exit 73
  fi
  if [[ ! -f "$plist" ]]; then
    install_runner
  elif loaded && running; then
    echo "Arena runner is already active."
  elif loaded; then
    launchctl kickstart "$service"
    echo "Arena runner starting."
  else
    bootstrap_runner
    echo "Arena runner starting."
  fi
}

restart_runner() {
  if loaded; then
    launchctl bootout "$service"
    bootstrap_runner
    echo "Arena runner restarting."
  else
    start_runner
  fi
}

stop_runner() {
  if loaded; then
    launchctl bootout "$service"
    echo "Arena runner stopped."
  else
    echo "Arena runner is already stopped."
  fi
}

status_runner() {
  if loaded; then
    state=$(launchctl print "$service" | /usr/bin/sed -n 's/^[[:space:]]*state = //p' | /usr/bin/head -1)
    echo "runner=${state:-loaded}"
  else
    echo "runner=stopped"
  fi
  for service_port in 8100 8101 8000 8001 "$port"; do
    if /usr/sbin/lsof -nP -a -iTCP@127.0.0.1:"$service_port" -sTCP:LISTEN >/dev/null 2>&1; then
      echo "port_$service_port=listening"
    else
      echo "port_$service_port=down"
    fi
  done
  if launchctl print "$domain/com.arena.model-tunnel" >/dev/null 2>&1; then
    echo "tunnel=running"
  else
    echo "tunnel=stopped"
  fi
  echo "logs=$runner_log"
}

case "${1:-status}" in
  install) install_runner ;;
  start) start_runner ;;
  stop) stop_runner ;;
  restart) restart_runner ;;
  status) status_runner ;;
  logs) exec /usr/bin/tail -n "${ARENA_LOG_LINES:-100}" "$runner_log" ;;
  *) usage; exit 64 ;;
esac
