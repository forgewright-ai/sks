# --- wizard: setup's screens at a terminal, the progress of a run, what a script reads instead, and ver
# sets: NEWS_MAX WIZ WIZ_APPS WIZ_BAR WIZ_COLOR WIZ_COLS WIZ_HERE WIZ_LANG WIZ_PLAIN WIZ_QUIET WIZ_WITH WIZ_WITHOUT
# reads: APPS_WANTED LANG_FN LANG_NOW MODE NEON_SIZE NEON_URL NL PM PROGRAMS_SIZE REPO SEMANTIC_SIZE STATE_DIR TAB TMP TOOLS_SIZE VERBOSE YES
# A plain on at a terminal: the banner, the language, the parts, then a line for each step while it runs. The marks, why a
# part cannot be had and what is written are plan.sh's. A narrow or a plain terminal keeps plan.sh's numbered rows, and a
# pipe gets rows. While the steps run, what they say goes to $TMP/march.log; whatever asks has the terminal back first
# (march_hold), and a run that stops shows the rows that say why.
WIZ=''         # 1 after the screens
WIZ_LANG=''    # --lang, or the language picked
WIZ_WITH=''
WIZ_WITHOUT=''
WIZ_QUIET=''
WIZ_PLAIN=${SPARK_SHELL_PLAIN:-}   # update's word to its on
WIZ_APPS=''
WIZ_HERE=''
WIZ_COLS=80
WIZ_BAR=20
WIZ_COLOR=''
_we=$(printf '\033')
_wbell=$(printf '\007')

wiz_here() {   # the screens fit: a real terminal at both ends, 56 columns or more
    [ "$MODE$VERBOSE" = apply0 ] && [ -z "${SPARK_SHELL_TEST_TTY:-}$WIZ_QUIET$WIZ_PLAIN" ] && [ -t 0 ] && [ -t 1 ] || return 1
    case ${TERM:-dumb} in dumb) return 1 ;; esac
    wiz_size; [ "$WIZ_COLS" -ge 56 ]
}
wiz_size() {
    WIZ_COLS=$(stty size 2>/dev/null </dev/tty | cut -d' ' -f2) || WIZ_COLS=80
    case $WIZ_COLS in ''|0|*[!0-9]*) WIZ_COLS=80 ;; esac
    WIZ_BAR=20; [ "$WIZ_COLS" -ge 60 ] || WIZ_BAR=16
    WIZ_COLOR=1; [ -z "${NO_COLOR:-}" ] || WIZ_COLOR=''
}

wiz_begin() { WIZ=1; }
wiz_hush() { WIZ_QUIET=1; }   # --quiet: only what goes wrong is said
wiz_flat() { WIZ_PLAIN=1; SPARK_SHELL_PLAIN=1; export SPARK_SHELL_PLAIN; }   # --plain: a pipe's lines, at a terminal too

# --- drawing
wiz_c() { if [ -n "$WIZ_COLOR" ]; then printf '%s[%sm%s%s[0m' "$_we" "$1" "$2" "$_we"; else printf '%s' "$2"; fi; }   # wiz_c CODE TEXT
wiz_at() { printf '%s[K%s[%sG' "$_we" "$_we" "$1"; }   # to a column, the page before this one cleared on the way: letters with accents need no counting
wiz_nl() { printf '%s[K\r\n' "$_we"; }   # its own return: sudo holds the terminal raw while the package manager works
wiz_t() {   # wiz_t TEXT -- [KEYS] bold, {these words} gold
    if [ -n "$WIZ_COLOR" ]; then printf '%s' "$1" | sed "s/\\(\\[[^]a-z/]*\\]\\)/$_we[1m\\1$_we[0m/g; s/{\\([^}]*\\)}/$_we[1;33m\\1$_we[0m/g"
    else printf '%s' "$1" | tr -d '{}'; fi
}
wiz_para() {   # wiz_para TEXT -- wrapped to the window
    _wpw=$((WIZ_COLS - 4)); [ "$_wpw" -le 72 ] || _wpw=72
    printf '%s\n' "$1" | wrap_text "$_wpw" | while IFS= read -r _wpl; do printf '  '; wiz_t "$_wpl"; wiz_nl; done
}
wiz_beside() { [ "$WIZ_COLS" -ge 80 ] || wiz_nl; }   # what follows goes beside, or below in a narrow window
wiz_under() {   # wiz_under TEXT -- under a row's words, wrapped there
    if [ "$WIZ_COLS" -lt 80 ]; then _wuc=6; else _wuc=26; fi
    printf '%s\n' "$1" | wrap_text $((WIZ_COLS - _wuc)) | while IFS= read -r _wul; do wiz_at "$_wuc"; printf '%s' "$_wul"; wiz_nl; done
}
wiz_example() { printf '    $ '; wiz_c '1;33' "$1"; printf '  '; wiz_t '[ENTER]'; wiz_nl; printf '      %s' "$2"; wiz_nl; }   # wiz_example COMMAND WORDS
wiz_version() { _wvt=$(clone_tag 2>/dev/null) || _wvt=''; [ -n "$_wvt" ] || _wvt=$(sed -n 's/^## //p' "$REPO/CHANGELOG.md" | sed -n 1p); printf '%s\n' "${_wvt#v}"; }   # -> the release this copy is at; the changelog's own where git cannot tell
wiz_banner() {   # the letters in spark's colors, with the name, the version and the license
    wiz_nl; _wbn=0
    while IFS= read -r _wbl; do
        _wbn=$((_wbn + 1)); _wbk=$(printf '1;93 93 33 33 31 31' | cut -d' ' -f$_wbn)
        printf '  '; wiz_c "$_wbk" "$_wbl"
        if [ "$WIZ_COLS" -ge 72 ]; then
            wiz_at 30
            case $_wbn in
                2) wiz_c 1 "sks $(wiz_version)" ;;
                3) tl 'A terminal and desktop for Linux' ;;
                4) tl 'AGPL-3.0-only, no warranty' ;;
                5) printf 'github.com/forgewright-ai/sks' ;;
            esac
        fi
        wiz_nl
    done < "$REPO/lib/banner.txt"
    if [ "$WIZ_COLS" -lt 72 ]; then
        wiz_nl; printf '  '; wiz_c 1 "sks $(wiz_version)"; wiz_nl
        printf '  %s' "$(tl 'A terminal and desktop for Linux')"; wiz_nl; printf '  %s' "$(tl 'AGPL-3.0-only, no warranty')"; wiz_nl
    fi
    wiz_nl
}
cmd_ver() {   # ver -- the banner at a terminal, one plain line anywhere else
    if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] && [ -z "$WIZ_PLAIN" ]; then wiz_size; wiz_banner; else printf 'sks %s\n' "$(wiz_version)"; fi
}

# --- keys
wiz_key() {   # -> _wk: up down space enter quit other
    _wk=$(dd bs=1 count=1 2>/dev/null </dev/tty; echo .); _wk=${_wk%.}
    case $_wk in
        "$_we") stty min 0 time 1 </dev/tty; _wk=$(dd bs=1 count=2 2>/dev/null </dev/tty || :); stty min 1 time 0 </dev/tty
            case $_wk in '[A'|OA) _wk=up ;; '[B'|OB) _wk=down ;; '') _wk=quit ;; *) _wk=other ;; esac ;;
        k) _wk=up ;; j) _wk=down ;; ' ') _wk=space ;; q|'') _wk=quit ;;   # nothing read: the terminal is gone
        "$NL"|"$(printf '\r')") _wk=enter ;; *) _wk=other ;;
    esac
}
wiz_raw() { _wst=$(stty -g </dev/tty); CURSOR_AWAY=1; trap 'wiz_cooked; echo; setup_cancel 130' INT; stty -icanon -echo min 1 time 0 </dev/tty; printf '%s[?25l' "$_we"; }
wiz_cooked() { [ -z "${_wst:-}" ] || stty "$_wst" 2>/dev/null </dev/tty || :; _wst=''; CURSOR_AWAY=''; printf '%s[?25h' "$_we"; trap 'exit 130' INT; }
wiz_quit() { wiz_cooked; echo; setup_cancel; }
wiz_show() { _wpg=$("$@"; echo .); _wpg=${_wpg%.}; _wtl=$(printf '%s' "$_wpg" | wc -l | tr -d ' '); printf '%s%s[J' "$_wpg" "$_we"; }   # wiz_show FUNCTION -- its page in one write
wiz_again() { printf '\r%s[%sA' "$_we" "$_wtl"; }   # back to the page's top

# --- the language
wiz_lang_use() {   # wiz_lang_use CODE -- the screens' words; the generated catalog stays in TMP until the person says yes
    lang_try "$1"
}
wiz_lang_code() { case $1 in en|es) echo "$1" ;; pt|pt_BR) echo pt_BR ;; *) return 1 ;; esac; }
wiz_lang_page() {
    printf '  '; wiz_c 1 "$(tl Language)"; wiz_nl; wiz_nl
    for _wlc in en pt_BR es; do
        case $_wlc in en) _wln=English ;; es) _wln=$(printf 'Espa\303\261ol') ;; *) _wln=$(printf 'Portugu\303\252s (Brasil)') ;; esac
        if [ "$_wlc" = "$LANG_NOW" ]; then printf '  '; wiz_c '1;33' "> $_wln"; else printf '    %s' "$_wln"; fi
        wiz_nl
    done
    wiz_nl; printf '  '; wiz_t "$(tl '[ARROWS] move   [ENTER] choose')"; wiz_nl
}
wiz_language() {
    wiz_raw; wiz_show wiz_lang_page
    while :; do
        wiz_key
        case $_wk:$LANG_NOW in
            enter:*) break ;; quit:*) wiz_quit ;;
            down:en|up:es) wiz_lang_use pt_BR ;; down:pt_BR|up:en) wiz_lang_use es ;; down:es|up:pt_BR) wiz_lang_use en ;;
        esac
        wiz_again; wiz_show wiz_lang_page
    done
    WIZ_LANG=$LANG_NOW
    wiz_again; printf '%s[J' "$_we"
}

# --- the parts
wiz_label() {
    case $1 in
        desktop) tl Desktop ;; login) tl 'Login screen' ;; boot) tl 'Quiet boot' ;; shell) tl 'Shell files' ;; firefox) printf Firefox ;; thunderbird) printf Thunderbird ;;
        packages) tl Packages ;; downloads) tl Downloads ;; settings) tl Settings ;; check) tl Check ;; release) tl Release ;;
    esac
}
wiz_words() {
    case $1 in
        desktop) tl 'windows, bar, apps and font' ;;
        login) if dm_here; then tl 'replaces %s for every account' "$(dm_name)"; else tl 'from the next restart'; fi ;;
        boot) tl 'from the next restart' ;; shell) tl 'your .bashrc is kept as .bashrc.bak' ;;
        firefox) printf '%s, %s' "$(tl 'web browser')" "$(tl 'needs Desktop')" ;; thunderbird) printf '%s, %s' "$(tl email)" "$(tl 'needs Desktop')" ;;
    esac
}
wiz_row() { case $1 in desktop) echo 2 ;; login) echo 3 ;; boot) echo 4 ;; shell) echo 8 ;; esac; }   # -> plan.sh's row of a part
wiz_app() { case $1 in firefox|thunderbird) return 0 ;; esac; return 1; }
wiz_has() { if wiz_app "$1"; then case " $APPS_WANTED " in *" $1 "*) return 0 ;; esac; return 1; else [ -z "$(wiz_na "$1")" ] && [ "$(plan_get "$(wiz_row "$1")")" = yes ]; fi; }
wiz_na() { eval "printf '%s' \"\${_wna_$1:-}\""; }   # wiz_na PART -> why it cannot be had here
wiz_why() {   # each part's reason, read once for the marks as they are: every redraw reads these
    _wna_desktop=$(plan_why 2); _wna_login=$(plan_why 3); _wna_boot=$(plan_why 4)
}
wiz_names() {   # -> the parts to choose from: an app already here is not one
    printf 'desktop login boot'
    [ -z "${_wsh:-}" ] || printf ' shell'
    [ -n "${_wna_desktop:-}" ] || printf '%s' "$WIZ_APPS"
}
wiz_shown() {   # -> the page's rows: an app already here has one too, that says so and is passed over
    printf 'desktop login boot'; [ -z "${_wsh:-}" ] || printf ' shell'
    [ -z "${_wna_desktop:-}" ] || return 0
    for _wsw in firefox thunderbird; do case "$WIZ_APPS $WIZ_HERE " in *" $_wsw "*) printf ' %s' "$_wsw" ;; esac; done
}
wiz_apps_find() {
    WIZ_APPS=''; WIZ_HERE=''
    if app_here firefox; then WIZ_HERE=' firefox'; elif [ -n "$PKG_BROWSER" ]; then WIZ_APPS=' firefox'; fi
    if app_here thunderbird; then WIZ_HERE="$WIZ_HERE thunderbird"; elif [ -n "$PKG_MAIL" ]; then WIZ_APPS="$WIZ_APPS thunderbird"; fi
}
wiz_set() {   # wiz_set PART yes|no
    if wiz_app "$1"; then
        _wsa=''; for _wsx in $APPS_WANTED; do [ "$_wsx" = "$1" ] || _wsa="$_wsa $_wsx"; done
        [ "$2" = no ] || _wsa="$_wsa $1"
        apps_want "$_wsa"
    else plan_set "$(wiz_row "$1")" "$2"; fi
}
wiz_flip() {   # wiz_flip PART -- the other mark, and what depends on it, said in _wsaid
    _wsaid=$(wiz_na "$1"); [ -z "$_wsaid" ] || return 0
    if wiz_has "$1"; then wiz_set "$1" no; else wiz_set "$1" yes; fi
    if wiz_app "$1" && wiz_has "$1" && ! wiz_has desktop; then wiz_set desktop yes; _wsaid=$(tl 'Desktop is on too: %s needs it.' "$(wiz_label "$1")"); fi
    [ "$1" != login ] || ! wiz_has login || ! dm_here || _wsaid=$(tl 'It opens sks alone. To keep your other desktop, leave it off.')
    [ "$1" != desktop ] || wiz_has desktop || for _wfa in $APPS_WANTED; do
        wiz_set "$_wfa" no
        _wsaid="${_wsaid:+$_wsaid }$(tl '%s is off too: it needs Desktop.' "$(wiz_label "$_wfa")")"
    done
    wiz_why
}
wiz_semantic() { wiz_has desktop && [ -n "$_wsem" ]; }
wiz_parts_page() {
    printf '  '; wiz_c 1 "$(tl 'What to install')"; wiz_nl; wiz_nl
    ! machine_first_used || { wiz_para "$(plan_used_said)"; wiz_nl; }
    printf '    %s' "$(tl 'Always included')"; wiz_beside; wiz_under "$(if wiz_has shell; then tl 'prompt and command-line tools'; else tl 'command-line tools'; fi), $(size_mb "$TOOLS_SIZE")"; wiz_nl
    for _wpn in $(wiz_shown); do
        if [ "$_wpn" = "$_whr" ]; then printf '  '; wiz_c '1;33' "> $(wiz_label "$_wpn")"; else printf '    %s' "$(wiz_label "$_wpn")"; fi
        case "$WIZ_HERE " in *" $_wpn "*) _wpr=$(tl 'already installed') ;; *) _wpr=$(wiz_na "$_wpn") ;; esac
        if [ -n "$_wpr" ]; then wiz_beside; wiz_under "$_wpr"; continue; fi
        wiz_at 26
        if wiz_has "$_wpn"; then wiz_c 32 '[x]'; else printf '[ ]'; fi
        if [ "$WIZ_COLS" -ge 80 ]; then printf ' %s' "$(wiz_words "$_wpn")"; elif wiz_app "$_wpn"; then printf ' %s' "$(tl 'needs Desktop')"; fi
        wiz_nl
    done
    if wiz_has desktop || wiz_has login; then
        wiz_nl; printf '    %s' "$(tl Downloads)"; [ "$WIZ_COLS" -ge 80 ] || wiz_nl
        ! wiz_has desktop || [ -z "$_wprog" ] || wiz_under "$(tl 'sks programs'), $(size_mb "$PROGRAMS_SIZE"), AGPL-3.0-only"
        wiz_under "$(tl 'Monaspace font'), $(size_mb "$NEON_SIZE"), $(tl 'by %s' GitHub), OFL-1.1"
        [ -z "$_wemo" ] || emoji_terms | { IFS='|' read -r _wen _weo _wel _; wiz_under "$_wen, $(size_mb "$(emoji_size)"), $(wiz_by "$_weo"), $_wel"; }
        ! wiz_semantic || wiz_under "EmbeddingGemma 2, $(size_mb "$SEMANTIC_SIZE"), $(tl 'by %s' Google), Apache-2.0"
        ! wiz_has firefox || wiz_under "Firefox, $(tl 'by %s' Mozilla), MPL-2.0"
        ! wiz_has thunderbird || wiz_under "Thunderbird, $(tl 'by %s' Mozilla), MPL-2.0"
    fi
    wiz_nl; [ -z "$_wsaid" ] || { wiz_para "$_wsaid"; wiz_nl; }
    [ "$PM" != pacman ] || wiz_para "$(tl 'Missing packages need a full system upgrade. pacman asks first.')"
    wiz_para "$(tl 'Asks for your password once. To undo it:') {sks off}"
    wiz_nl; printf '  '; wiz_t "$(tl '[ARROWS] move   [SPACE] change   [ENTER] install')"; wiz_nl
}
wiz_parts() {
    _whr=desktop; _wsaid=''; wiz_raw; wiz_show wiz_parts_page
    while :; do
        wiz_key
        case $_wk in
            enter) break ;; quit) wiz_quit ;; space) wiz_flip "$_whr" ;;
            up|down) _wsaid=''; _whr=$(wiz_names | tr ' ' '\n' | awk -v h="$_whr" -v d="$_wk" '{ a[NR] = $0; if ($0 == h) i = NR } END { i += d == "up" ? -1 : 1; if (i < 1) i = NR; if (i > NR) i = 1; print a[i] }') ;;
        esac
        wiz_again; wiz_show wiz_parts_page
    done
    wiz_cooked; wiz_again; printf '%s[J' "$_we"
}
wiz_ready() {   # what the pages read, once
    wiz_apps_find; wiz_why
    _wsh=''; ! plan_shell_row || _wsh=1
    _wprog=''; ! wallpaper_target >/dev/null 2>&1 || _wprog=1
    _wemo=''; ! _wemp=$(emoji_pkg) || pkg_installed "$_wemp" || _wemo=1
    _wsem=''; ! ( config_load; semantic_fetches ) >/dev/null 2>&1 || _wsem=1
}
wiz_screens() {   # wiz_screens [desktop|login|terminal] -- the banner, the language, the parts
    wiz_begin
    [ -z "$WIZ_LANG" ] || wiz_lang_use "$WIZ_LANG"
    wiz_banner
    if [ $# -gt 0 ]; then plan_named "$1"; else plan_marks; fi
    if machine_fresh && [ -z "$WIZ_LANG" ]; then wiz_language; fi
    wiz_ready
    # a new computer has no browser: Firefox starts selected there, and never on one in use
    if machine_fresh && ! machine_used && wiz_has desktop; then case "$WIZ_APPS " in *' firefox '*) wiz_set firefox yes ;; esac; fi
    wiz_chosen
    wiz_parts
}

# --- the words of the command line: --with NAMES --without NAMES --lang CODE --quiet --plain
wiz_stop() { printf 'sks: %s\n' "$1" >&2; exit 2; }
wiz_option() {   # wiz_option FLAG VALUE -- kept, or refused before anything
    [ -n "$2" ] || wiz_stop "$(tl '%s needs a value' "$1")"
    case $1 in
        --lang) WIZ_LANG=$(wiz_lang_code "$2") || wiz_stop "$(tl 'no language %s: one of en pt es' "$2")" ;;
        *) for _wox in $(printf '%s' "$2" | tr , ' '); do
               case $_wox in terminal|desktop|login|boot|shell|firefox|thunderbird) ;; *) wiz_stop "$(tl 'no part named %s: one of %s' "$_wox" 'terminal desktop login boot shell firefox thunderbird')" ;; esac
               [ "$1 $_wox" != '--without terminal' ] || wiz_stop "$(tl 'the terminal is always included')"
               if [ "$1" = --with ]; then WIZ_WITH="$WIZ_WITH $_wox"; else WIZ_WITHOUT="$WIZ_WITHOUT $_wox"; fi
           done ;;
    esac
}
wiz_chosen() {   # --with and --without over the marks; a part this machine cannot have stops the run
    for _wcx in $WIZ_WITHOUT; do wiz_set "$_wcx" no; done
    for _wcx in $WIZ_WITH; do
        [ "$_wcx" != terminal ] || continue
        if wiz_app "$_wcx"; then
            case " $WIZ_WITHOUT " in *' desktop '*) wiz_stop "$(tl '%s needs the desktop' "$_wcx")" ;; esac
            case " $WIZ_APPS " in *" $_wcx "*) ;; *) continue ;; esac   # already here
            wiz_set desktop yes; _wcx2=desktop
        else _wcx2=$_wcx; fi
        wiz_set "$_wcx" yes; wiz_why
        [ -z "$(wiz_na "$_wcx2")" ] || wiz_stop "$_wcx2: $(wiz_na "$_wcx2")"
    done
    if ! wiz_has desktop; then for _wcx in $APPS_WANTED; do wiz_set "$_wcx" no; done; fi
    wiz_why
}

# --- the progress
march_total() {   # -> the bytes this run downloads, the packages aside
    _mtb=0
    if desktop_wanted || login_wanted; then { neon_ours && faces_ours; } || ! neon_wanted || [ "$NEON_URL" = none ] || _mtb=$NEON_SIZE; fi
    if desktop_wanted; then
        [ -z "$(builds_off)" ] || ! release_tag >/dev/null || _mtb=$((_mtb + PROGRAMS_SIZE))   # a clone past its release fetches none
        ! semantic_fetches >/dev/null 2>&1 || _mtb=$((_mtb + SEMANTIC_SIZE))
    fi
    echo "$_mtb"
}
march_size() { echo "$(( ($1 + 500000) / 1000000 ))"; }
march_start() {   # march_start HEAD STEP... -- the steps drawn from here on, and their rows kept in march.log
    march_on=1; _mhd=$1; shift; _msteps=$*; _mln=$#
    mkdir -p "$TMP/march"; for _msx in $_msteps; do echo wait > "$TMP/march/$_msx"; done
    [ -f "$TMP/march/done" ] || echo 0 > "$TMP/march/done"
    march_total > "$TMP/march/total"
    [ -z "$WIZ" ] || { printf '  '; wiz_c 1 "$_mhd"; wiz_nl; wiz_nl; }
    : >> "$TMP/march.log"
    march_go
}
march_go() {   # the terminal to the drawing, the steps' words to the log
    [ -n "$march_on" ] || return 0
    exec 5>&1 6>&2 >> "$TMP/march.log" 2>&1
    march_held=''; march_pid=''
    [ -n "$WIZ" ] || return 0
    CURSOR_AWAY=1; printf '%s[?25l' "$_we" >&5
    ( trap - EXIT; trap '' INT; trap '_mstop=1' TERM HUP; march_loop ) >&5 2>/dev/null </dev/null &
    march_pid=$!
}
march_hold() {   # the terminal back to whatever asks
    [ -n "$march_on" ] && [ -z "${march_held:-}" ] || return 0
    if [ -n "${march_pid:-}" ]; then
        kill "$march_pid" 2>/dev/null || :; wait "$march_pid" 2>/dev/null || :; march_pid=''
        printf '\r%s[%sA' "$_we" "$_mln" >&5; march_draw >&5; printf '%s[?25h' "$_we" >&5; CURSOR_AWAY=''
    fi
    exec 1>&5 2>&6 5>&- 6>&-
    march_held=1
}
march_ask() { [ -n "$march_on" ] || return 0; march_hold; [ -z "$WIZ" ] || echo; }   # before a question or a program that asks
march_back() { [ -n "$march_on" ] || return 0; [ -z "$WIZ" ] || echo; march_go; }   # after it
march_step() {   # march_step STEP go|ok|bad [WORDS]
    [ -n "$march_on" ] && [ -f "$TMP/march/$1" ] || return 0
    printf '%s\n' "$2" > "$TMP/march/$1.new"; printf '%s\n' "${3:-}" > "$TMP/march/$1.said"; mv -f "$TMP/march/$1.new" "$TMP/march/$1"
}
march_file() {   # march_file FILE|'' -- the file being fetched, for the size drawn; '' when it is in, its bytes counted
    [ -d "$TMP/march" ] || return 0
    if [ -n "$1" ]; then printf '%s\n' "$1" > "$TMP/march/file"; march_step downloads go; return 0; fi
    IFS= read -r _mff < "$TMP/march/file" || return 0
    IFS= read -r _mfd < "$TMP/march/done" || _mfd=0
    [ ! -f "$_mff" ] || _mfd=$((_mfd + $(wc -c < "$_mff")))
    echo "$_mfd" > "$TMP/march/done"; rm -f "$TMP/march/file"
}
march_bar() {   # march_bar FROM TO -- those cells lit
    _mbi=0
    while [ "$_mbi" -lt "$WIZ_BAR" ]; do
        if [ "$_mbi" -ge "$1" ] && [ "$_mbi" -lt "$2" ]; then
            if [ -z "$WIZ_COLOR" ]; then printf '#'
            elif [ $((_mbi * 3)) -lt "$WIZ_BAR" ]; then wiz_c 93 "$_mcell"; elif [ $((_mbi * 3)) -lt $((WIZ_BAR * 2)) ]; then wiz_c 33 "$_mcell"; else wiz_c 31 "$_mcell"; fi
        elif [ -z "$WIZ_COLOR" ]; then printf '-'; else wiz_c 90 "$_mcell"; fi
        _mbi=$((_mbi + 1))
    done
}
march_draw() {   # one line a step, from the files the run writes
    _mcell=$(printf '\342\226\204')
    for _mds in $_msteps; do
        IFS= read -r _mdk < "$TMP/march/$_mds" || _mdk=wait
        _mdw=''; [ ! -f "$TMP/march/$_mds.said" ] || IFS= read -r _mdw < "$TMP/march/$_mds.said" || :
        case $_mdk in wait) printf '      ' ;; ok) printf '  '; wiz_c 32 ok; printf '  ' ;; bad) printf '  '; wiz_c 31 '!'; printf '   ' ;; *) printf '  '; wiz_c 33 '..'; printf '  ' ;; esac
        wiz_label "$_mds"
        case $_mdk:$_mds in
            wait:*) ;;
            go:downloads) wiz_at 26; march_fill ;;
            go:*) wiz_at 26; march_bar "${_mpos:-0}" $((${_mpos:-0} + 4)) ;;
            *) wiz_at 26; printf '%s' "$_mdw" ;;
        esac
        wiz_nl
    done
}
march_fill() {   # the downloads' bar: the share, the megabytes and the time left
    IFS= read -r _mfb < "$TMP/march/done" || _mfb=0
    IFS= read -r _mft < "$TMP/march/total" || _mft=0
    _mfn=''
    if [ -f "$TMP/march/file" ] && IFS= read -r _mfn < "$TMP/march/file" && [ -f "$_mfn" ]; then _mfb=$((_mfb + $(wc -c 2>/dev/null < "$_mfn" || echo 0))); fi
    [ "$_mft" -gt 0 ] || _mft=1
    [ "$_mfb" -lt "$_mft" ] || _mfb=$((_mft - 1))
    _mfp=$((_mfb * 100 / _mft))
    march_bar 0 $((WIZ_BAR * _mfp / 100)); printf '  %3s%%' "$_mfp"
    [ "$WIZ_COLS" -ge 78 ] || return 0
    printf '  %s' "$(tl '%s of %s MB' "$(march_size "$_mfb")" "$(march_size "$_mft")")"
    # the seconds a file was coming in, by the kernel's clock
    _mfu=0; { IFS=' ' read -r _mfu _ < /proc/uptime; } 2>/dev/null || :; _mfu=${_mfu%.*}
    [ -z "$_mfn" ] || [ -z "${_mfl:-}" ] || _mfs=$((${_mfs:-0} + _mfu - _mfl))
    _mfl=''; [ -z "$_mfn" ] || _mfl=$_mfu
    if [ "${_mfs:-0}" -ge 3 ] && [ $((_mfb / 1000)) -gt 0 ]; then
        _mfe=$(((_mft - _mfb) / 1000 * _mfs / (_mfb / 1000)))
        if [ "$_mfe" -lt 1 ]; then :; elif [ "$_mfe" -ge 60 ]; then printf ', %s min' $(((_mfe + 30) / 60)); else printf ', %s s' "$_mfe"; fi
    fi
}
march_loop() {
    _mpos=0; _mway=1
    march_draw
    while [ -z "${_mstop:-}" ]; do   # told to stop, it ends below the last line, so the next words go under it
        printf '\r%s[%sA' "$_we" "$_mln"
        _mpos=$((_mpos + _mway)); [ "$_mpos" -lt $((WIZ_BAR - 4)) ] || _mway=-1; [ "$_mpos" -gt 0 ] || _mway=1
        march_draw; sleep 0.1
    done
}
march_end() {   # the steps are over: the terminal back, and what they left said
    [ -n "$march_on" ] || return 0
    march_hold; march_on=''
}
march_stopped() {   # from the EXIT trap: a run that ends while the steps are drawn shows its last rows
    [ -n "$march_on" ] || return 0
    march_hold; march_on=''
    if [ -n "$WIZ_QUIET" ]; then tail -n 12 "$TMP/march.log" >&2; else echo; tail -n 12 "$TMP/march.log"; fi
}

# --- the end
wiz_by() { case $1 in Twitter) tl 'by Twitter' ;; *) tl 'by %s' "$1" ;; esac; }   # wiz_by OWNER -> "by OWNER"; Portuguese says do Twitter and da Google
wiz_terms() {   # wiz_terms -> NAME, OWNER, LICENSE and LINK of what was downloaded, a line each
    ! desktop_wanted && ! login_wanted || ! neon_ours || printf '%s\n' "$(tl 'Monaspace font')|GitHub|OFL-1.1|openfontlicense.org"
    ! desktop_wanted && ! login_wanted || ! _wte=$(emoji_pkg) || ! pkg_installed "$_wte" || emoji_terms
    ! desktop_wanted || ! semantic_model_here || printf 'EmbeddingGemma 2|Google|Apache-2.0|apache.org/licenses/LICENSE-2.0\n'
    case " $APPS_WANTED " in *' firefox '*) ! app_here firefox || printf 'Firefox|Mozilla|MPL-2.0|mozilla.org/MPL/2.0\n' ;; esac
    case " $APPS_WANTED " in *' thunderbird '*) ! app_here thunderbird || printf 'Thunderbird|Mozilla|MPL-2.0|mozilla.org/MPL/2.0\n' ;; esac
}
wiz_finish() {   # the last screen: what is left, what to try, the licenses, the restart
    wiz_nl; printf '  '; wiz_c 1 "$(tl 'sks is ready.')"; wiz_nl; wiz_nl
    wiz_left
    if desktop_wanted && ! wm_session; then
        if dm_lists || tty_typed; then
            if dm_lists; then dm_how; else tty_how; echo; fi | while IFS= read -r _wfh; do printf '  - %s' "$_wfh"; wiz_nl; done
            wiz_nl; printf '  %s' "$(tl 'In sks:')"
        else printf '  %s' "$(tl 'After the restart:')"; fi
        wiz_nl; wiz_nl
        printf '    '; wiz_t '[SUPER] + [SPACE]'; wiz_beside; wiz_under "$(tl 'opens home: apps, files and settings')"
        printf '    '; wiz_t '[SUPER] + [ENTER]'; wiz_beside; wiz_under "$(tl 'opens a terminal window')"; wiz_nl
    fi
    wiz_para "$(tl 'In a terminal, type one of these, then press [ENTER]:')"; wiz_nl
    wiz_example 'sks status' "$(tl 'shows what is set up')"; wiz_nl; wiz_example 'sks theme list' "$(tl 'lists the looks you can choose')"; wiz_nl
    wiz_para "$(tl '[SUPER] is the Windows key. With sk installed, {?} and plain words put a command on your line. Nothing runs until you press [ENTER] again.')"; wiz_nl
    _wft=$(wiz_terms)
    if [ -n "$_wft" ]; then
        printf '  '; wiz_c 1 "$(tl Licenses)"; wiz_nl
        printf '%s\n' "$_wft" | while IFS='|' read -r _wfa _wfb _wfc _wfd; do
            printf '  %s, %s: %s' "$_wfa" "$(wiz_by "$_wfb")" "$_wfc"; if [ "$WIZ_COLS" -lt 80 ]; then wiz_nl; printf '    '; else printf ', '; fi; printf '%s' "$_wfd"; wiz_nl
        done
        wiz_nl
    fi
    printf '  %s %s' "$(tl 'Every change:')" "$(files_home "$STATE_DIR/setup.log")"; wiz_nl; wiz_nl
    desktop_wanted && ! dm_lists && ! tty_typed && [ "$YES" = 0 ] && plan_restart_can || return 0
    printf '  '; wiz_t "$(tl 'Restart now to open the desktop?   [ENTER] yes   [N] no ')"
    IFS= read -r _wfr || { echo; return 0; }
    if [ -z "$_wfr" ] || answer_yes "$_wfr"; then power_now restart || echo "$(tl 'Restart to reach the login screen.')"; fi
}
wiz_left() {   # the rows this run left to the person, if any
    [ -s "$TMP/todo.parts" ] || return 0
    [ -n "$WIZ_QUIET" ] || { wiz_para "$(tl 'Left for you to do:')"; wiz_nl; }
    T=$(row_word todo) awk 'index($0, ENVIRON["T"] " ") == 1 && !seen[$0]++' "$TMP/march.log" | while IFS= read -r _wfl; do if [ -n "$WIZ_QUIET" ]; then printf '%s\n' "$_wfl"; else wiz_para "$_wfl"; fi; done
    [ -n "$WIZ_QUIET" ] || wiz_nl
}
row_word() { if [ -z "${LANG_FN:-}" ]; then printf '%s' "$1"; else _lgt="status|$1"; _tr "$_lgt" || _lgt=$1; printf '%s' "$_lgt"; fi; }   # row_word todo -> the status word as row prints it
march_keep() {   # what the run said and wrote as root, kept beside the state: the last screen names it
    mkdir_private "$STATE_DIR"
    { cat "$TMP/march.log"; root_list; } > "$STATE_DIR/setup.log" 2>/dev/null || :
}
march_check() {   # the setup's own tests, as the last step
    march_step check go
    if cmd_check >> "$TMP/march.log" 2>&1; then march_step check ok "$(tl 'all is well')"
    else march_step check bad "$(tl 'see: %s' 'sks check')"; fi
}

on_march() {   # after the password: the steps of this run, drawn at a terminal, kept unsaid with --quiet
    [ "$MODE" = apply ] && [ -n "$WIZ$WIZ_QUIET" ] || return 0
    if [ -n "${_onu:-}" ]; then
        [ -z "$WIZ" ] || wiz_nl
        march_start "$(tl 'Updating %s' sks)  $(update_from) > $(wiz_version)" release settings check
        march_step release ok "$(wiz_version), $(tl 'signature verified')"
    elif [ "$(march_total)" -gt 0 ]; then march_start "$(tl 'Installing %s' sks)" packages downloads settings check
    else march_start "$(tl 'Installing %s' sks)" packages settings check; fi
    march_step packages go
}
on_marched() {   # the last steps, then the last screen
    march_settled
    IFS= read -r _omd < "$TMP/march/done" || _omd=0
    if [ -f "$TMP/march/missed" ]; then march_step downloads bad "$(tl 'see below')"; else march_step downloads ok "$(march_size "$_omd") MB, $(tl verified)"; fi
    march_check
    march_keep
    march_end
    if [ -n "$WIZ_QUIET" ]; then wiz_left >&2
    elif [ -n "${_onu:-}" ]; then wiz_nl; wiz_left; news_said "$(update_from)" "$(wiz_version)"
    else wiz_finish; fi
}
march_settled() { if [ -s "$TMP/todo.parts" ]; then march_step settings bad "$(tl 'see below')"; else march_step settings ok "$(tl saved)"; fi; }
update_from() {   # -> the release this update left: update's own word, else the clone's last place
    if [ -n "${SPARK_SHELL_FROM:-}" ]; then printf '%s' "$SPARK_SHELL_FROM"
    else git -C "$REPO" describe --tags --abbrev=0 --match 'v[0-9]*.[0-9]*' 'HEAD@{1}' 2>/dev/null | sed 's/^v//'; fi
}
wiz_lang_keep() {   # after the person's yes: the language picked is spark-shell's, and its catalog moves to the state folder
    [ -n "$WIZ_LANG" ] && [ "$MODE" != dry ] || return 0
    config_set LANG_UI "$WIZ_LANG"; LANG_UI=$WIZ_LANG; export LANG_UI
    lang_settle
}
wiz_rows() {   # the end of on --yes in a pipe: a row for each thing a script may look for
    wiz_terms | while IFS='|' read -r _wra _wrb _wrc _wrd; do row_always note license "$_wra, $(wiz_by "$_wrb"): $_wrc, $_wrd"; done
    ! plan_part_in packages || row_always ok packages "$(tl installed)"
    [ -s "$TMP/todo.parts" ] || row_always ok settings "$(tl saved)"
    wiz_apps_find
    desktop_wanted || [ -n "$(desktop_na)" ] || row_always skip desktop "$(tl 'add it with: %s' 'sks on --yes --with desktop')"
    if desktop_wanted; then for _wrx in $WIZ_APPS; do row_always skip "$_wrx" "$(tl 'add it with: %s' "sks on --yes --with $_wrx")"; done; fi
    if login_wanted && { plan_part_in login || login_switched; }; then row_always next restart "$(tl 'it opens the login screen')"
    elif desktop_wanted && plan_part_in desktop && ! wm_session; then
        if dm_lists; then dm_how | while IFS= read -r _wrg; do row_always next login "$_wrg"; done; elif tty_typed; then row_always next login "$(tty_how)"; else row_always next login "$(tl 'log in on the first console (tty1) to start the desktop')"; fi
    else row_always next shell "$(tl 'open a new terminal')"; fi
}

# --- what is new
NEWS_MAX=10
news_since() {   # news_since OLD NEW FILE -> "VERSION<tab>TEXT" for each entry of the changelog FILE after OLD, up to NEW, scrubbed
    tr '\t' ' ' < "$3" | sed "s/$_we\\[[0-9;:?]*[a-zA-Z]//g; s/$_we\\][^$_wbell$_we]*//g" | scrub_text | LC_ALL=C awk -v old="$1" -v new="$2" '
        function n(v,   a) { split(v, a, "."); return a[1] * 1000000 + a[2] * 1000 + a[3] }
        function wn_out() { if (t != "" && n(v) > n(old) && n(v) <= n(new)) print v "\t" t; t = "" }
        /^## v[0-9]/ { wn_out(); v = substr($2, 2); gsub(/[^0-9.]/, "", v); next }
        /^#/ { wn_out(); v = "0"; next }
        /^- / { wn_out(); t = substr($0, 3); next }
        /^  [^ ]/ { if (t != "") t = t " " substr($0, 3); next }
        /^$/ { next }
        END { wn_out() }'
}
news_said() {   # news_said OLD NEW [FILE] -- the entries on the screen, or a row each in a pipe; NEWS_MAX at most
    _nsa=$(news_since "$1" "$2" "${3:-$REPO/CHANGELOG.md}"); [ -n "$_nsa" ] || return 0
    _nsm=$(($(printf '%s\n' "$_nsa" | wc -l) - NEWS_MAX)); _nsa=$(printf '%s\n' "$_nsa" | sed "${NEWS_MAX}q")
    [ "$_nsm" -le 0 ] || _nsm=$(tl '%s more in %s' "$_nsm" "$(files_home "$REPO/CHANGELOG.md")")
    if [ ! -t 1 ] || [ -n "$WIZ_PLAIN" ]; then
        printf '%s\n' "$_nsa" | while IFS="$TAB" read -r _nsv _nst; do row_always new "$_nsv" "$_nst"; done
        case $_nsm in 0|-*) ;; *) row_always note changelog "$_nsm" ;; esac
        return 0
    fi
    wiz_size; wiz_nl; printf '  '; wiz_c 1 "$(tl "What's new")"; wiz_nl; _nsp=''
    _nsw=$((WIZ_COLS - 6)); [ "$_nsw" -le 70 ] || _nsw=70
    printf '%s\n' "$_nsa" | while IFS="$TAB" read -r _nsv _nst; do
        [ "$_nsv" = "$_nsp" ] || { wiz_nl; printf '  '; wiz_c '1;33' "$_nsv"; wiz_nl; _nsp=$_nsv; }
        printf '%s\n' "$_nst" | wrap_text "$_nsw" | awk '{ print (NR == 1 ? "  - " : "    ") $0 }'
    done
    case $_nsm in 0|-*) ;; *) wiz_nl; printf '  %s' "$_nsm"; wiz_nl ;; esac
    wiz_nl
}
