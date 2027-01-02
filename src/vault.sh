# shellcheck extended-analysis=false
# --- vault: the person's saved passwords, in the standard Secret Service (gnome-keyring's login keyring). The login
# password opens it at sign-in (greetd's PAM, login.sh), the desktop's lock closes it and the lock's PAM opens it again.
# A password moves on stdin and stdout alone: never an argument, a log line, a receipt or a row. A model sees whether
# the keyring is locked, nothing more: no entry's name, user or site, and no step of the section.
# sets: VAULT_CODE VAULT_CODE_LINE VAULT_COPY_SECONDS VAULT_KEYS VAULT_PY VAULT_UNITS
# reads: DIALOG_BIN MODE PANEL_SEP REPO ROOT STATE_DIR TMP
VAULT_PY=$REPO/lib/vault.py
VAULT_COPY_SECONDS=30
VAULT_CODE=$HOME/.vscode/argv.json
VAULT_CODE_LINE='	"password-store": "gnome-libsecret",'
VAULT_KEYS=$HOME/.local/share/keyrings
VAULT_UNITS=$HOME/.config/systemd/user
vault_py() { python3 -I "$VAULT_PY" "$@"; }
vault_state() { _vs=$(vault_py state 2>/dev/null) || _vs=none; case $_vs in locked|unlocked) printf '%s\n' "$_vs" ;; *) echo none ;; esac; }   # -> locked | unlocked | none
vault_session() {   # at the desktop's start: the keyring PAM started at sign-in (or a new one) answers on this session's bus
    command -v gnome-keyring-daemon >/dev/null 2>&1 || return 0
    gnome-keyring-daemon --start --components=secrets >/dev/null 2>&1 || :
    [ ! -e "$VAULT_KEYS/login.keyring" ] || vault_first_off
    vault_code 2>/dev/null || :   # a file that cannot be written stops no login step
}
# Debian 13 starts the keyring by systemd before PAM makes an account's first one, and that daemon shows no app a keyring
# made behind it: nothing could be saved until the next login (Debian's bug 1035061, repaired in Ubuntu). Two condition
# files hold those units back while the account has no keyring, so PAM starts the daemon itself. They go at the first
# desktop. A repaired daemon, an account with a keyring, units that are off and a computer with another desktop are left alone
vault_first_due() {
    _vfb=$(command -v gnome-keyring-daemon) && ! grep -q GkdLoginContext "$_vfb" && ! machine_used || return 1   # the repair's own name in the program
    [ -L "$ROOT/etc/systemd/user/sockets.target.wants/gnome-keyring-daemon.socket" ] || [ -L "$VAULT_UNITS/sockets.target.wants/gnome-keyring-daemon.socket" ] || return 1
    # a link or a file of the unit's own name is the owner's: turned off, or changed
    for _vfk in "$ROOT/etc/systemd/user" "$VAULT_UNITS"; do [ ! -L "$_vfk/gnome-keyring-daemon.socket" ] && [ ! -e "$_vfk/gnome-keyring-daemon.socket" ] || return 1; done
    for _vfk in "$VAULT_KEYS"/*.keyring "$HOME"/.gnome2/keyrings/*.keyring; do [ ! -e "$_vfk" ] || return 1; done
}
vault_first() {   # the record names what was made, a line each, before it is made
    case $MODE in apply|dry) ;; *) return 0 ;; esac
    [ ! -e "$STATE_DIR/keyring.first" ] && vault_first_due || return 0
    if [ "$MODE" = dry ]; then
        for _vfu in socket service; do
            _vfp=$VAULT_UNITS/gnome-keyring-daemon.$_vfu.d/spark-shell.conf
            [ -e "$_vfp" ] || row would login "$_vfp"
        done
        return 0
    fi
    mkdir -p "$STATE_DIR" "${VAULT_UNITS%/*/*}" || return 0
    for _vfu in socket service; do
        _vfd=$VAULT_UNITS/gnome-keyring-daemon.$_vfu.d
        for _vfp in "${VAULT_UNITS%/*}" "$VAULT_UNITS" "$_vfd"; do
            [ -d "$_vfp" ] || { printf '%s\n' "$_vfp" >> "$STATE_DIR/keyring.first" && mkdir "$_vfp"; } || return 0
        done
        [ ! -e "$_vfd/spark-shell.conf" ] || continue
        printf '%s\n' "$_vfd/spark-shell.conf" >> "$STATE_DIR/keyring.first"
        printf '# spark-shell: the login makes the first keyring (the first desktop removes this file)\n[Unit]\nConditionPathExists=%%h/.local/share/keyrings/login.keyring\n' > "$_vfd/spark-shell.conf" || return 0
    done
}
vault_first_off() {   # by the record, the last made first; a folder with anything else in it stays
    [ -e "$STATE_DIR/keyring.first" ] || return 0
    if [ "$MODE" = dry ]; then
        while IFS= read -r _vfp; do [ ! -f "$_vfp" ] || row would login "$(tl '%s is removed' "$_vfp")"; done < "$STATE_DIR/keyring.first"
        return 0
    fi
    [ "$MODE" = apply ] || return 0
    awk '{ l[NR] = $0 } END { for (i = NR; i > 0; i--) print l[i] }' "$STATE_DIR/keyring.first" | while IFS= read -r _vfp; do
        if [ -d "$_vfp" ]; then rmdir "$_vfp" 2>/dev/null || :; else rm -f "$_vfp"; fi
    done
    rm -f "$STATE_DIR/keyring.first"
}
vault_code() {   # VS Code picks a keyring by the desktop's name and knows none for sway: unless told, it asks to store passwords with weak encryption. A choice already in its file stays
    command -v code >/dev/null 2>&1 && ! grep -q '"password-store"' "$VAULT_CODE" 2>/dev/null && [ "$(vault_state)" != none ] || return 0
    if [ -s "$VAULT_CODE" ]; then
        awk -v line="$VAULT_CODE_LINE" '{ print } !done && /^[ \t]*\{[ \t\r]*$/ { print line; done = 1 } done && /^[ \t]*"/ { more = 1 } END { exit !(done && more) }' "$VAULT_CODE" > "$TMP/argv.json" || return 0   # no shape it writes itself: left alone
    else mkdir -p "${VAULT_CODE%/*}" && printf '{\n%s\n}\n' "${VAULT_CODE_LINE%,}" > "$TMP/argv.json" || return 0; fi
    cat "$TMP/argv.json" > "$VAULT_CODE" && : > "$STATE_DIR/vscode.keyring"
}
vault_code_off() {   # off desktop: that line goes, by the record only
    [ "$MODE" = apply ] && [ -e "$STATE_DIR/vscode.keyring" ] || return 0
    grep -vxF -e "$VAULT_CODE_LINE" -e "${VAULT_CODE_LINE%,}" "$VAULT_CODE" > "$TMP/argv.json" 2>/dev/null && cat "$TMP/argv.json" > "$VAULT_CODE"
    rm -f "$STATE_DIR/vscode.keyring"
}
vault_close() {   # the desktop locked: the keyring with it, its PAM opens it again with the password
    [ "$(vault_state)" = unlocked ] || return 0
    vault_py lock >/dev/null 2>&1 || :
}
panel_rows_passwords() {   # the terminal's panel: the keyring's state alone; the entries are the dialog's
    case $(vault_state) in
        none) printf -- '-\tfinish setup to install gnome-keyring\tshow\t||||fault\n' ;;   # one row: none here, and its fix
        *) printf -- '-\t%s\tshow\n' "$(tl 'the keyring is %s' "$(vault_state)")" ;;
    esac
}
vault_words() { case $1 in locked) echo "locked" ;; unlocked) echo "unlocked" ;; *) echo "no keyring" ;; esac; }   # vault_words STATE -> the state as the row says it
provide_vault_rows() {   # -> the passwords section's rows resource: the keyring's state, then for the person alone a new
    # password and the saved ones, each copied with Enter, renamed, changed or removed among its steps
    _vst=$(vault_state); : > "$TMP/vault.list"; _vot=0
    if provide_person_ok && [ "$_vst" = unlocked ]; then
        vault_py list > "$TMP/vault.all" 2>/dev/null || :
        grep -v '^others	' "$TMP/vault.all" > "$TMP/vault.list" || :
        _vot=$(sed -n 's/^others	//p' "$TMP/vault.all"); case $_vot in ''|*[!0-9]*) _vot=0 ;; esac
    fi
    _vp=''; ! provide_person_ok || _vp=1
    jq -Rn --arg st "$_vst" --arg said "$(vault_words "$_vst")" --arg person "$_vp" --arg sep "$PANEL_SEP" --argjson others "$_vot" '
        [inputs | split("\t") | select(length >= 2)] as $e
        | ([if $st == "none" then {id: "passwords:fault", sign: "blank", text: "finish setup to install gnome-keyring", tool: null, more: [], columns: []}   # one row says both: none here, and its fix
            elif $person == "" then {id: "passwords:keyring", sign: "blank", text: "keyring", columns: [$said], more: [], tool: null}
            else {id: "passwords:keyring", sign: "blank", text: "keyring", columns: [], more: [], tool: null, row_kind: "switch",   # on when unlocked; the passwords show while it is (group four)
                switch: {on: ($st == "unlocked"), turn_on: {name: "passwords_unlock", arguments: {}, ask: ["password"]}, turn_off: {name: "passwords_lock", arguments: {}}}} end]
          + (if $person == "" or $st != "unlocked" then [] else
              [{id: "passwords:new", sign: "blank", text: "add a password", columns: [], more: [],
                tool: {name: "passwords_add", arguments: {}, ask: ["name", "password"]}}]
              + [$e[] | {id: ("passwords:entry:" + .[0]), sign: "blank", text: .[1],
                  columns: [[.[2], .[3]] | map(select(. != "")) | join(" " + $sep + " ")] | map(select(. != "")),
                  tool: {name: "passwords_copy", arguments: {id: .[0]}},
                  more: [{name: "passwords_rename", arguments: {id: .[0]}, ask: ["name"], said: "rename"},
                         {name: "passwords_change", arguments: {id: .[0]}, ask: ["password"], said: "change password"},
                         {name: "passwords_remove", arguments: {id: .[0]}, said: "remove"}]}]
              + (if $others > 0 then [{id: "passwords:apps", sign: "blank", text: "\($others) saved by apps, not listed", tool: null, more: [], columns: [], muted: true}] else [] end)
            end)) as $rows
        | {title: "passwords", state: $said, rows: $rows, short: [$rows[].id], private: true}' < "$TMP/vault.list"
    rm -f "$TMP/vault.list" "$TMP/vault.all"
}
vault_copy() {   # vault_copy ID -- the password on the clipboard for VAULT_COPY_SECONDS, marked so no history keeps it, then cleared
    [ -x "$DIALOG_BIN" ] || { echo "$(tl 'home is not installed, so nothing can hold the copy')"; return 1; }
    # the password goes from the keyring to the clipboard's holder through one pipe; the holder outlives this step
    vault_py list 2>/dev/null | cut -f1 | grep -qx "$1" || { echo "$(tl 'no such entry, or the keyring is locked')"; return 1; }
    # the holder says held once the clipboard holds it, and lets the pipe go: copied is said only then
    _vcs=$(vault_py secret "$1" 2>/dev/null | apart "$DIALOG_BIN" clip --for "$VAULT_COPY_SECONDS" 2>/dev/null) || :
    case $_vcs in
        held) echo "$(tln "$VAULT_COPY_SECONDS" 'copied, the clipboard clears in %d second' 'copied, the clipboard clears in %d seconds')" ;;
        'no: '*) printf '%s\n' "$(tl 'not copied: %s' "${_vcs#no: }")"; return 1 ;;
        *) echo "$(tl 'not copied: the clipboard holder did not start')"; return 1 ;;
    esac
}
provide_vault_call() {   # provide_vault_call ID TOOL ARGUMENTS -- a step on the keyring; the answer carries the rows as they are now
    _vid=$(printf '%s' "$3" | jq -r '.id // ""'); _vnm=$(printf '%s' "$3" | jq -r '.name // ""')
    _vpw=$(printf '%s' "$3" | jq -r '.password // ""')   # a shell variable alone: never a file, an argument or a line out
    _vrc=0
    case $2 in
        passwords_unlock) _vo=$(printf '%s\n' "$_vpw" | vault_py unlock 2>&1) && _vo="the keyring is unlocked" || _vrc=1 ;;
        passwords_lock) _vo=$(vault_py lock 2>&1) && _vo="the keyring is locked" || _vrc=1 ;;
        passwords_add) _vo=$({ jq -cn --arg n "$_vnm" '{name: $n}'; printf '%s\n' "$_vpw"; } | vault_py add 2>&1) && { _vn=$(printf '%s' "$_vo" | cut -f2); if [ -n "$_vpw" ]; then _vo="saved $_vn"; else _vo=$(tl 'saved %s with a generated password' "$_vn"); fi; } || _vrc=1 ;;
        passwords_copy) _vo=$(vault_copy "$_vid" 2>&1) || _vrc=1 ;;
        passwords_rename) _vo=$(printf '%s\n' "$_vnm" | vault_py rename "$_vid" 2>&1) && _vo="renamed to $_vo" || _vrc=1 ;;   # the name on stdin: never in a process list
        passwords_change) _vo=$(printf '%s\n' "$_vpw" | vault_py change "$_vid" 2>&1) && { if [ -n "$_vpw" ]; then _vo=$(tl 'password changed'); else _vo=$(tl 'password changed to a generated one'); fi; } || _vrc=1 ;;
        passwords_remove) _vo=$(vault_py remove "$_vid" 2>&1) && _vo="removed" || _vrc=1 ;;
        *) _vo="no step $2 here"; _vrc=1 ;;
    esac
    _vpw=''
    _vo=$(printf '%s' "$_vo" | head -1 | scrub_text)
    if [ "$_vrc" -ne 0 ]; then provide_refuse "$1" "passwords: ${_vo:-the keyring refused}"; return 0; fi
    provide_vault_rows > "$TMP/vault.rows" || echo '{}' > "$TMP/vault.rows"
    rpc_result "$1" "$(jq -cn --arg r "$_vo" --slurpfile rows "$TMP/vault.rows" '{receipt: $r, status: "succeeded", rows: $rows[0]} | {content: [{type: "text", text: .receipt}], structuredContent: ., isError: false}')"
}
