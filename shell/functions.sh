path_remove() {
    local remove="$1"
    local new_path="" path_entry old_ifs="$IFS"

    if [ -n "${ZSH_VERSION:-}" ]; then
        local -a new_path_entries
        new_path_entries=()
        for path_entry in "${path[@]}"; do
            [[ "$path_entry" == "$remove" ]] && continue
            new_path_entries+=("$path_entry")
        done
        path=("${new_path_entries[@]}")
        return
    fi

    IFS=:
    for path_entry in $PATH; do
        [[ "$path_entry" == "$remove" ]] && continue
        new_path="${new_path:+$new_path:}$path_entry"
    done
    IFS="$old_ifs"
    PATH="$new_path"
}

path_append() {
    path_remove "$1"
    PATH="${PATH:+"$PATH:"}$1"
}

path_prepend() {
    path_remove "$1"
    PATH="$1${PATH:+":$PATH"}"
}

here() {
    local loc
    if [ "$#" -eq 1 ]; then
        loc=$(realpath "$1")
    else
        loc=$(realpath ".")
    fi
    ln -sfn "${loc}" "$HOME/.shell.here"
    echo "here -> $(readlink $HOME/.shell.here)"
}

there="$HOME/.shell.here"

there() {
    cd "$(readlink "${there}")"
}

# Report an interactive TraeX TUI to the Herdr pane that owns this shell.
# The plugin's lifecycle hooks handle turn-level state; this wrapper makes a
# new pane recognizable before TraeX emits its first hook and releases the
# pane after the TUI exits.
traex() {
    if [ "${HERDR_ENV:-}" = "1" ] && [ -n "${HERDR_PANE_ID:-}" ] && [ -t 0 ] && [ -t 1 ]; then
        local herdr_bin="${HERDR_BIN_PATH:-herdr}"
        local seq
        seq="$(python3 -c 'import time; print(time.time_ns())' 2>/dev/null || date +%s)"
        "$herdr_bin" pane report-agent "$HERDR_PANE_ID" \
            --source traex:shell --agent traex --state idle --seq "$seq" \
            >/dev/null 2>&1
        command traex "$@"
        local traex_status=$?
        seq="$(python3 -c 'import time; print(time.time_ns())' 2>/dev/null || date +%s)"
        "$herdr_bin" pane release-agent "$HERDR_PANE_ID" \
            --source traex:shell --agent traex --seq "$seq" \
            >/dev/null 2>&1
        return "$traex_status"
    fi
    command traex "$@"
}
