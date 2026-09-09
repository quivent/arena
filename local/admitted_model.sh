#!/usr/bin/env bash
set -euo pipefail

if (( $# < 7 )) || [[ "$6" != "--" ]]; then
  echo "usage: admitted_model.sh ROLE CLASS HEALTH_URL READY_FILE MODEL_ID -- COMMAND..." >&2
  exit 64
fi

role=$1
model_class=$2
health_url=$3
ready_file=$4
model_id=$5
shift 6

case "$role" in gemma|qwen) ;; *) echo "invalid Arena model role: $role" >&2; exit 64 ;; esac
case "$model_class" in light|mid|large|heavy) ;; *) echo "invalid MLX model class: $model_class" >&2; exit 64 ;; esac
(( $# > 0 )) || { echo "missing model command" >&2; exit 64; }

lock_helper=${ARENA_MLX_LOCK_HELPER:-/Users/drx369/zhc/scripts/mlx_admission_lock.sh}
oracle=${ARENA_MEMORY_ORACLE:-/Users/drx369/zhc/scripts/memory_headroom_oracle.sh}
lease_dir=${ARENA_MLX_LEASE_DIR:-/Users/drx369/zhc/run/mlx-direct-workers}

[[ -r "$lock_helper" && ! -L "$lock_helper" ]] || { echo "Arena admission lock helper unavailable" >&2; exit 75; }
[[ -x "$oracle" && ! -L "$oracle" ]] || { echo "Arena memory oracle unavailable" >&2; exit 75; }

# shellcheck source=/Users/drx369/zhc/scripts/mlx_admission_lock.sh
. "$lock_helper"

umask 077
child_pid=""
lease_path=""
lease_nonce=""
lock_owned=0

field() {
  local key=$1
  /usr/bin/awk -F= -v key="$key" '$1 == key { count++; value=substr($0, length(key) + 2) } END { if (count != 1 || value == "") exit 1; print value }'
}

owned_lease_remove() {
  [[ -n "$lease_path" && -f "$lease_path" && ! -L "$lease_path" ]] || return 0
  local observed_pid observed_nonce
  observed_pid=$(/usr/bin/sed -n 's/^pid=//p' "$lease_path" | /usr/bin/tail -1)
  observed_nonce=$(/usr/bin/sed -n 's/^nonce=//p' "$lease_path" | /usr/bin/tail -1)
  if [[ "$observed_pid" == "$child_pid" && "$observed_nonce" == "$lease_nonce" ]]; then
    /bin/rm -f "$lease_path"
  else
    echo "Arena refused to remove changed MLX lease: $lease_path" >&2
  fi
}

cleanup() {
  local rc=$?
  trap - EXIT INT TERM HUP
  /bin/rm -f "$ready_file"
  if [[ -n "$child_pid" ]] && /bin/kill -0 "$child_pid" 2>/dev/null; then
    /bin/kill -TERM "$child_pid" 2>/dev/null || true
    for _ in {1..50}; do
      /bin/kill -0 "$child_pid" 2>/dev/null || break
      /bin/sleep 0.2
    done
    /bin/kill -KILL "$child_pid" 2>/dev/null || true
  fi
  [[ -z "$child_pid" ]] || wait "$child_pid" 2>/dev/null || true
  owned_lease_remove
  if (( lock_owned == 1 )); then
    mlx_admission_lock_release || true
  fi
  exit "$rc"
}
trap cleanup EXIT INT TERM HUP

/bin/mkdir -p "$(/usr/bin/dirname "$ready_file")"
/bin/rm -f "$ready_file"

# The canonical lock is non-blocking. Wait a bounded period for an unrelated
# transition, then let launchd retry later if the host remains busy.
for _ in {1..120}; do
  if mlx_admission_lock_acquire "arena-$role"; then
    lock_owned=1
    break
  fi
  /bin/sleep 1
done
(( lock_owned == 1 )) || { echo "Arena $role admission lock remained busy" >&2; exit 73; }

oracle_output=$("$oracle") || { echo "Arena $role memory oracle failed closed" >&2; exit 75; }
oracle_result=$(printf '%s\n' "$oracle_output" | field oracle_result) || exit 75
admission_result=$(printf '%s\n' "$oracle_output" | field mlx_admission_result) || exit 75
slot_key="mlx_${model_class}_additional_slots"
slots=$(printf '%s\n' "$oracle_output" | field "$slot_key") || exit 75
reason=$(printf '%s\n' "$oracle_output" | field mlx_admission_reason) || reason=UNKNOWN
if [[ "$oracle_result" != HEADROOM_OK || "$admission_result" != ADMISSION_OK || ! "$slots" =~ ^[0-9]+$ ]] || (( slots < 1 )); then
  echo "Arena $role admission blocked: oracle=$oracle_result admission=$admission_result class=$model_class slots=$slots reason=$reason" >&2
  exit 75
fi

(
  mlx_admission_lock_exec_child "$@"
) &
child_pid=$!

registered=0
for _ in {1..50}; do
  if mlx_admission_lock_register_child "$child_pid" "${1##*/}"; then
    registered=1
    break
  fi
  /bin/kill -0 "$child_pid" 2>/dev/null || break
  /bin/sleep 0.1
done
(( registered == 1 )) || { echo "Arena $role model child registration failed" >&2; exit 75; }

[[ ! -L "$lease_dir" ]] || { echo "unsafe Arena MLX lease directory" >&2; exit 75; }
/bin/mkdir -p "$lease_dir"
[[ -d "$lease_dir" && ! -L "$lease_dir" ]] || { echo "unsafe Arena MLX lease directory" >&2; exit 75; }
lease_path="$lease_dir/$child_pid.lease"
[[ ! -e "$lease_path" && ! -L "$lease_path" ]] || { echo "Arena MLX lease collision" >&2; exit 75; }
process_start=$(/bin/ps -p "$child_pid" -o lstart= | /usr/bin/sed 's/^ *//;s/ *$//')
process_group=$(/bin/ps -p "$child_pid" -o pgid= | /usr/bin/tr -d ' ')
process_command=$(/bin/ps -p "$child_pid" -o command= | /usr/bin/sed 's/^ *//;s/ *$//')
command_sha=$(printf '%s' "$process_command" | /usr/bin/shasum -a 256 | /usr/bin/awk '{print $1}')
lease_nonce="arena-$role-$child_pid-$RANDOM-$(/bin/date -u +%Y%m%dT%H%M%SZ)"
lease_tmp="$lease_dir/.$child_pid.lease.$$"
{
  printf 'pid=%s\n' "$child_pid"
  printf 'pgid=%s\n' "$process_group"
  printf 'phase=arena_%s_model_server\n' "$role"
  printf 'model_class=%s\n' "$model_class"
  printf 'job_id=arena-%s-%s\n' "$role" "$child_pid"
  printf 'process_start=%s\n' "$process_start"
  printf 'command_sha256=%s\n' "$command_sha"
  printf 'nonce=%s\n' "$lease_nonce"
  printf 'registered_at_utc=%s\n' "$(/bin/date -u +%Y-%m-%dT%H:%M:%SZ)"
} >"$lease_tmp"
/bin/mv "$lease_tmp" "$lease_path"

deadline=$((SECONDS + 2700))
until /usr/bin/curl -fsS --max-time 2 "$health_url" >/dev/null 2>&1; do
  /bin/kill -0 "$child_pid" 2>/dev/null || { wait "$child_pid" || true; exit 70; }
  (( SECONDS < deadline )) || { echo "Arena $role model readiness timed out" >&2; exit 70; }
  /bin/sleep 2
done

# The Gemma server lazily maps weights on its first completion. Warm both roles
# while the host-wide transition lock is still held, so the next admission sees
# actual resident memory rather than a healthy but unloaded HTTP listener.
completion_url=${health_url%/health}/v1/chat/completions
warmup_payload=$(printf '{"model":"%s","messages":[{"role":"user","content":"Reply OK."}],"max_tokens":1,"stream":false}' "$model_id")
if ! /usr/bin/curl -fsS --max-time 1800 -H 'content-type: application/json' --data "$warmup_payload" "$completion_url" >/dev/null; then
  echo "Arena $role model warmup failed" >&2
  exit 70
fi

mlx_admission_lock_release
lock_owned=0
ready_tmp="$ready_file.$$"
printf 'wrapper_pid=%s\nmodel_pid=%s\nready_at_utc=%s\n' "$$" "$child_pid" "$(/bin/date -u +%Y-%m-%dT%H:%M:%SZ)" >"$ready_tmp"
/bin/mv "$ready_tmp" "$ready_file"
echo "Arena $role model ready (pid $child_pid, class $model_class)"

set +e
wait "$child_pid"
rc=$?
set -e
exit "$rc"
