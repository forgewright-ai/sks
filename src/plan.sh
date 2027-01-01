# --- plan: the screen of a plain on, its parts, their marks and the choice
# sets: PLAN_SHOWN PLAN_STEP
# reads: BAR_SYS CONFIG MODE NEON_SIZE OS PM PROGRAMS_SIZE SEMANTIC_SIZE TERM_NAME TMP TOOLS_SIZE WIZ_WITH WIZ_WITHOUT YES
# A plain on at a terminal, with no --yes, shows the parts it can set up as
# numbered rows, each kept or dropped. A number and Enter changes that row,
# Enter alone goes to the question. A row's base is what the config says now;
# only a row whose mark differs from its base writes its keys, so a machine set
# up before keeps its own state through Enter and y. A fresh machine (no
# config) starts with every part it can have kept. Rows 6 and 7 cannot be
# had yet. on --yes and on --dry-run show no screen and take its marks as they
# start (the owner, 2026-12-15: the designed experience from the start). on
# terminal takes none: the terminal, and the parts the config already holds.
PLAN_SHOWN=''
plan_base() {   # -> the five bases from the config, yes or no: desktop login quiet voice shell
    ( config_load >/dev/null 2>&1
      _pd=no; [ "$DESKTOP" != sway ] || _pd=yes
      _pl=no; [ "$LOGIN" != yes ] || _pl=yes
      _pq=no; [ "${QUIET_BOOT:-no}" != yes ] || _pq=yes
      _pv=yes; [ "${VOICE:-yes}" != no ] || _pv=no
      _ps=yes; rc_wanted || _ps=no
      printf '%s %s %s %s %s\n' "$_pd" "$_pl" "$_pq" "$_pv" "$_ps" )
}
plan_why() {   # plan_why N -> why row N cannot be had here, or nothing
    case $1 in
        2) desktop_na ;;
        3) _pwy=$(login_na); if [ -n "$_pwy" ]; then printf '%s\n' "$_pwy"; elif [ "$PLAN_BL" != yes ]; then plan_gpu; fi ;;
        4) _pwy=$(boot_refusal "$(boot_shape)"); if [ -n "$_pwy" ]; then printf '%s\n' "$_pwy"; elif [ "$PLAN_BQ" != yes ] && [ "$PLAN_D" = yes ]; then plan_gpu; fi ;;
        5) _pwy=$(plan_voice_na); if [ -n "$_pwy" ]; then printf '%s\n' "$_pwy"
           elif [ "$PLAN_D" != yes ]; then echo "$(tl 'it needs the desktop (2)')"; fi ;;
        6|7) echo "$(tl 'cannot be had yet')" ;;
    esac
}
plan_gpu() { [ -z "$GPU_SAID" ] || printf '%s: %s\n' "$GPU_SAID" "$(gpu_do)"; }   # -> why a login screen or a quiet boot not on yet waits: this machine cannot draw
plan_voice_na() {   # -> why voice cannot be had here, whatever the desktop's mark
    if [ -n "$(desktop_na)" ]; then desktop_na
    elif ! wallpaper_target >/dev/null 2>&1; then echo "$(tl 'no speech build for this machine yet')"
    elif ! ( config_load; voice_available ) >/dev/null 2>&1; then voice_missing; fi
}
plan_voice_bytes() { ( config_load >/dev/null 2>&1; voice_bytes ); }
plan_based() { case $1 in 2) echo "$PLAN_BD" ;; 3) echo "$PLAN_BL" ;; 4) echo "$PLAN_BQ" ;; 5) echo "$PLAN_BV" ;; 8) echo "$PLAN_BS" ;; esac; }   # plan_based N -> yes or no, row N's base: what the config says
plan_get() { case $1 in 2) echo "$PLAN_D" ;; 3) echo "$PLAN_L" ;; 4) echo "$PLAN_Q" ;; 5) echo "$PLAN_V" ;; 8) echo "$PLAN_S" ;; esac; }   # plan_get N -> yes or no, row N's mark
plan_set() { case $1 in 2) PLAN_D=$2 ;; 3) PLAN_L=$2 ;; 4) PLAN_Q=$2 ;; 5) PLAN_V=$2 ;; 8) PLAN_S=$2 ;; esac; }   # plan_set N yes|no
plan_flip() {   # plan_flip N -- row N's mark the other way; voice brings the desktop, a dropped desktop takes its mark off the screen
    case $1 in 5) [ "$PLAN_D" = yes ] || { PLAN_D=yes; plan_set "$1" yes; return 0; } ;; esac
    if [ "$(plan_get "$1")" = yes ]; then plan_set "$1" no; else plan_set "$1" yes; fi
}
plan_line() {   # plan_line N NAME WORDS -- one row, wrapped within 80 under its words, from column 8 + PLAN_W (plan_rows sets it)
    if [ "$1" = 1 ]; then _plm='[x]'
    elif [ -n "$(plan_why "$1")" ]; then _plm='   '
    elif [ "$(plan_get "$1")" = yes ]; then _plm='[x]'; else _plm='[ ]'; fi
    _pln=$1; _plt=$2; shift 2
    row_wrap "  $_pln $_plm $_plt" $((8 + ${PLAN_W:-16})) "$@"
}
plan_says() { _pls=$(plan_why "$1"); if [ -n "$_pls" ]; then printf '%s\n' "$_pls"; else shift; printf '%s\n' "$*"; fi; }   # plan_says N WORDS -> the row's reason when it cannot be had, else WORDS
plan_font() { [ "$PLAN_D" = yes ] && [ -z "$(desktop_na)" ] || { [ "$PLAN_L" = yes ] && [ -z "$(plan_why 3)" ]; }; }   # the font comes with the desktop or the login screen, never with the terminal alone
plan_bytes() {   # -> what the marks fetch, the packages aside
    _pb=0; ! plan_font || _pb=$NEON_SIZE
    if [ "$PLAN_D" = yes ] && [ -z "$(desktop_na)" ]; then
        ! wallpaper_target >/dev/null 2>&1 || _pb=$((_pb + PROGRAMS_SIZE))
        ! ( config_load; semantic_fetches ) >/dev/null 2>&1 || _pb=$((_pb + SEMANTIC_SIZE))
        if [ "$PLAN_V" = yes ] && [ -z "$(plan_why 5)" ]; then _pb=$((_pb + $(plan_voice_bytes))); fi
    fi
    printf '%s\n' "$_pb"
}
plan_rows() {   # the screen: the seven rows, then the download, the password, the way back
    printf '%s\n\n' "$(tl 'sks on sets up these parts of this machine:')"
    ! machine_first_used || { plan_used_said | wrap_text 76; echo; }
    # the columns follow the longest label in this language, a space after it (#499)
    PLAN_W=$(label_width 16 "$(tl terminal)" "$(tl desktop)" "$(tl 'login screen')" "$(tl 'quiet boot')" "$(tl 'voice input')" "$(tl 'local AI')" "$(tl "the AI's voice")" "$(tl 'shell files')")
    _plu=''; [ "$PLAN_D" != yes ] || [ -n "$(plan_why 2)" ] || _plu=$(tl utilities)
    _plg=''; [ "$PM" != pacman ] || _plg=$(tl upgrade)
    WARN_W=$(label_width 13 "$_plu" "$(tl 'in all')" "$(tl password)" "$(tl 'way back')" "$_plg")
    if [ "$PLAN_S" = no ]; then plan_line 1 "$(tl terminal)" "$(tl 'command-line tools'), $(size_mb "$TOOLS_SIZE")$(! plan_font || printf '; %s' "$(tl 'Monaspace font'), $(size_mb "$NEON_SIZE")")"
    elif plan_font; then plan_line 1 "$(tl terminal)" "$(tl 'your shell files and the prompt in your colors; the console colors; Monaspace, %s' "$(size_mb "$NEON_SIZE")")"
    else plan_line 1 "$(tl terminal)" "$(tl 'prompt and command-line tools'), $(size_mb "$TOOLS_SIZE")"; fi
    _plp=''; ! wallpaper_target >/dev/null 2>&1 || _plp="; $(tl "sks's own programs, about %s" "$(size_mb "$PROGRAMS_SIZE")")"
    ! ( config_load; semantic_fetches ) >/dev/null 2>&1 || _plp="$_plp; $(tl 'the search model, %s' "$(size_mb "$SEMANTIC_SIZE")")"
    if dm_here; then _pld=$(tl 'sway and %s: to start, choose sks on the login screen' "$TERM_NAME"); else _pld=$(tl 'sway and %s; logging in on tty1 starts it' "$TERM_NAME"); fi
    plan_line 2 "$(tl desktop)" "$(plan_says 2 "$_pld$_plp")"
    plan_line 3 "$(tl 'login screen')" "$(plan_says 3 "$(if dm_here; then tl 'in place of %s, for every account (sudo)' "$(dm_name)"; else tl 'on tty1 from the next boot (sudo)'; fi)")"
    plan_line 4 "$(tl 'quiet boot')" "$(plan_says 4 "$(tl 'no boot menu, no kernel or login messages, from the next boot (sudo)')")"
    _plv=$(plan_voice_bytes)
    if [ "$_plv" = 0 ]; then _plv=$(tl 'use your local engine'); else _plv=$(tl 'dictation; the speech models, %s' "$(voice_transfer_size "$_plv")"); fi
    plan_line 5 "$(tl 'voice input')" "$(plan_says 5 "$_plv")"
    plan_line 6 "$(tl 'local AI')" "$(plan_why 6)"
    plan_line 7 "$(tl "the AI's voice")" "$(plan_why 7)"
    ! plan_shell_row || plan_line 8 "$(tl 'shell files')" "$(tl "sks's .bashrc and .bash_profile, yours kept as .bak")"
    [ -z "$_plu" ] || warn_wrap "$_plu" "$(tl '%s, mpv' "$TERM_NAME")"
    printf '\n'
    [ "$(plan_bytes)" = 0 ] || warn_wrap "$(tl 'in all')" "$(tl 'about %s to fetch, the packages aside' "$(lang_num "$(LC_ALL=C awk -v b="$(plan_bytes)" 'BEGIN { if (b < 950000000) printf "%d MB", (b + 500000) / 1000000; else printf "%.1f GB", b / 1000000000 }')")")"
    [ "$OS" = Darwin ] || warn_wrap "$(tl password)" "$(tl 'one password (sudo)')"
    warn_wrap "$(tl 'way back')" "$(tl 'sks off puts back what this run sets up; packages stay')"
    [ -z "$_plg" ] || warn_wrap "$_plg" "$(tl 'missing packages require a full system upgrade; pacman asks first')"
    unset WARN_W
}
# row 8, the shell files, is there on a computer in use and where the person kept theirs: a new one gets sks's
plan_shell_row() { [ "$PLAN_BS$PLAN_S" != yesyes ] || machine_used; }
plan_used_marks() {   # a computer in use: the desktop is added, and what would take the place of something there starts at no
    machine_first_used || return 0
    PLAN_L=no; PLAN_Q=no; PLAN_S=no
}
machine_fresh() { [ ! -f "$CONFIG" ] && [ "$OS" != Darwin ] && ! seat_on; }   # true where spark-shell was never set up
plan_marks() {   # the rows' bases from the config, and their marks as the screen starts them
    PLAN_SHOWN=1
    if [ "$OS" = Darwin ]; then GPU_SAID=''; else pm_detect; gpu_ask; fi
    set -- $(plan_base)
    PLAN_BD=$1; PLAN_BL=$2; PLAN_BQ=$3; PLAN_BV=$4; PLAN_BS=$5; PLAN_S=$5
    # a machine set up before (a config, or the seat on with none: an update execs on --yes there): what it has
    if ! machine_fresh; then PLAN_D=$1; PLAN_L=$2; PLAN_Q=$3; PLAN_V=$4
    else PLAN_D=yes; PLAN_L=yes; PLAN_Q=yes; PLAN_V=yes; fi   # a fresh machine: every part it can have kept
    plan_used_marks
}
plan_named() {   # plan_named desktop|login|terminal -- the marks of a named on's screen: what the config holds, and the part it names (#514)
    PLAN_SHOWN=1
    if [ "$OS" = Darwin ]; then GPU_SAID=''; else pm_detect; gpu_ask; fi
    # shellcheck disable=SC2046   # five words
    set -- "$1" $(plan_base)
    PLAN_BD=$2; PLAN_BL=$3; PLAN_BQ=$4; PLAN_BV=$5; PLAN_BS=$6
    PLAN_D=$2; PLAN_L=$3; PLAN_Q=$4; PLAN_V=$5; PLAN_S=$6
    plan_used_marks
    case $1 in desktop) PLAN_D=yes ;; login) PLAN_L=yes ;; esac
}
plan_screen_here() {   # a screen a desktop can show on: a connected display (a DRM connector), or a graphical session already
    for _psh in "$BAR_SYS"/class/drm/card[0-9]*-*/status; do [ "$(cat "$_psh" 2>/dev/null)" != connected ] || return 0; done
    [ -n "${WAYLAND_DISPLAY:-}${DISPLAY:-}" ]
}
plan_unseen() {   # on --yes or --dry-run: the screen's marks, no screen; a part kept that this machine cannot have is a skip row with the screen's reason
    plan_marks
    for _pu in 2 3 4; do
        case " $WIZ_WITH " in *" $(plan_part "$_pu") "*) continue ;; esac   # asked for by name: wiz_chosen answers
        case " $WIZ_WITHOUT " in *" $(plan_part "$_pu") "*) continue ;; esac
        [ "$(plan_get "$_pu")" = yes ] && [ "$(plan_based "$_pu")" = no ] || continue
        _puw=$(plan_why "$_pu")
        # with no screen (a server or a cloud machine over ssh) none of the three is taken unasked: a login screen there
        # would take the console login, and nobody sees a quiet boot (red on #296). Each is had by its own name
        if [ -z "$_puw" ] && [ "$OS" != Darwin ] && ! plan_screen_here; then
            plan_set "$_pu" no
            case $_pu in
                2) _puw=$(tl 'no screen is connected here: sks on desktop sets it up') ;;
                3) _puw=$(tl 'no screen is connected here: sks on login sets it up') ;;
                4) _puw=$(tl 'no screen is connected here: sks quiet boot on sets it up') ;;
            esac
        fi
        [ -n "$_puw" ] || continue
        case $_pu in 2) skip desktop "$_puw" ;; 3) skip login "$_puw" ;; 4) skip boot "$_puw" ;; esac
    done
    [ -z "$WIZ_WITH$WIZ_WITHOUT" ] || { wiz_ready; wiz_chosen; }
    machine_first_used || return 0   # what stays as it is, and the way to change it
    [ "$PLAN_L" = yes ] || ! dm_here || row_always skip login "$(tl '%s stays the login screen: sks on login changes it' "$(dm_name)")"
    [ "$PLAN_Q" = yes ] || row_always skip boot "$(tl 'the boot stays as it is: sks quiet boot on changes it')"
    [ "$PLAN_S" = yes ] || row_always skip shell "$(tl 'your shell files stay yours: %s changes that' 'sks on --yes --with shell')"
}
plan_used_said() { echo "$(tl 'This computer is in use: your apps, files, folders and settings stay.')"; }
plan_part() { case $1 in 2) echo desktop ;; 3) echo login ;; 4) echo boot ;; esac; }   # plan_part N -> the row's name on the command line
plan_screen() {   # the rows, then a number to change one or Enter to go on; EOF stops with nothing changed
    plan_marks
    plan_rows
    while :; do
        printf '\n%s' "$(tl 'A number and Enter changes its row; Enter alone goes on: ')"
        if ! IFS= read -r _pa; then echo; setup_cancel; fi
        case $_pa in
            '') return 0 ;;
            1) echo "$(tl 'the terminal is always set up')" ;;
            [2-8])
                if [ "$_pa" = 8 ] && ! plan_shell_row; then echo "$(tl '%s is not a row: type a number from 1 to 7, or Enter alone' "$_pa")"; continue; fi
                if [ "$_pa" = 5 ]; then _paw=$(plan_voice_na); else _paw=$(plan_why "$_pa"); fi
                if [ -n "$_paw" ]; then echo "$(tl '%s cannot be changed here: %s' "$_pa" "$_paw")"
                else plan_flip "$_pa"; printf '\n'; plan_rows; fi ;;
            *) echo "$(tl '%s is not a row: type a number from 1 to 7, or Enter alone' "$_pa")" ;;
        esac
    done
}
plan_rows_kept() {   # -> the rows whose mark differs from their base, each "N yes|no", one a line
    # a named part with --yes asks nothing: on a computer in use the shell files stay theirs there too
    [ -n "$PLAN_SHOWN" ] || { ! machine_first_used || echo '8 no'; return 0; }
    for _pk in 2 3 4 5 8; do
        [ -z "$(plan_why "$_pk")" ] || continue
        [ "$(plan_get "$_pk")" = "$(plan_based "$_pk")" ] || printf '%s %s\n' "$_pk" "$(plan_get "$_pk")"
    done
}
plan_take() {   # after config_load: the values the screen changed, for this run
    plan_rows_kept > "$TMP/plan.rows"
    while read -r _ptn _ptv; do
        case $_ptn in
            2) if [ "$_ptv" = yes ]; then DESKTOP=sway; else DESKTOP=none; fi ;;
            3) LOGIN=$_ptv ;;
            4) QUIET_BOOT=$_ptv; QUIET_LOGIN=$_ptv ;;
            5) VOICE=$_ptv ;;
            8) SHELL_FILES=$_ptv ;;
        esac
    done < "$TMP/plan.rows"
    export DESKTOP LOGIN QUIET_BOOT QUIET_LOGIN VOICE SHELL_FILES
}
PLAN_STEP=0
plan_step() {   # plan_step WORDS -- after the screen, the line before a group: "step 2 of 5: the terminal"
    [ -n "$PLAN_SHOWN" ] && [ "$MODE" = apply ] && [ -z "$march_on" ] && [ "$YES" = 0 ] || return 0   # the drawn steps and a script's rows say it themselves
    PLAN_STEP=$((PLAN_STEP + 1))
    _psn=3; ! desktop_wanted || _psn=5   # the packages, the terminal, the system; with the desktop its programs and the large downloads too
    printf '\n%s\n' "$(tl 'step %s of %s: %s' "$PLAN_STEP" "$_psn" "$*")"
}
plan_system_said() { if desktop_wanted || login_wanted || [ "${QUIET_BOOT:-no}" = yes ]; then echo "$(tl 'the steps that need sudo, the login screen and quiet boot last')"; else echo "$(tl 'the console')"; fi; }   # -> the system step's words
plan_part_in() { ! grep -qx "$1" "$TMP/todo.parts" 2>/dev/null; }   # plan_part_in ROW -> true when this run printed no todo row under ROW, the part's own: terminal, desktop, login, quiet, voice
plan_parts_said() {   # -> what this run set up, in one line: "Set up: the terminal, the desktop and quiet boot."; nothing when no part is in. A part with a todo row of its own is not in: its row says what is left
    _pps=''
    ! plan_part_in terminal || _pps="|$(tl 'the terminal')"
    ! desktop_wanted || ! plan_part_in desktop || _pps="$_pps|$(tl 'the desktop')"
    ! login_wanted || ! plan_part_in login || _pps="$_pps|$(tl 'the login screen')"
    [ "${QUIET_BOOT:-no}" != yes ] || [ -n "$(boot_refusal "$(boot_shape)")" ] || ! plan_part_in quiet || _pps="$_pps|$(tl 'quiet boot')"
    ! desktop_wanted || [ "$VOICE" = no ] || ! wallpaper_target >/dev/null 2>&1 || ! voice_available || ! plan_part_in voice || _pps="$_pps|$(tl 'voice input')"
    [ -n "$_pps" ] || return 0
    _ppa=$(tl and)
    echo "$(tl 'Set up: %s.' "$(printf '%s\n' "${_pps#|}" | awk -F'|' -v a="$_ppa" '{ s = $1; for (i = 2; i <= NF; i++) s = s (i == NF ? " " a " " : ", ") $i; print s }')")"
}
plan_restart_can() {   # the offer to restart: a terminal on both ends, not root, nobody else logged in, no graphical session
    { [ -t 0 ] && [ -t 1 ]; } || [ "${SPARK_SHELL_TEST_TTY:-}" = both ] || return 1
    [ "$(id -u)" != 0 ] || return 1
    [ "$(who 2>/dev/null | wc -l | tr -d ' ')" -le 1 ] || return 1
    [ -z "${WAYLAND_DISPLAY:-}${DISPLAY:-}" ] && ! wm_session || return 1
}
plan_end() {   # after the screen: one line of what was set up, then the one next step; with the login screen, the offer to restart
    echo
    plan_parts_said
    # a login screen that took tty1 keeps the restart line though a later step of it failed: its todo row says what is left (#504)
    if login_wanted && { plan_part_in login || login_switched; }; then
        echo "$(tl 'Restart to reach the login screen.')"
        [ "$YES" = 0 ] && plan_restart_can || return 0   # --yes asks nothing
        printf '%s' "$(tl 'restart now? [Y/n] ')"
        IFS= read -r _per || { echo; return 0; }
        # a restart refused (polkit over ssh) or failed leaves a finished setup: its line, then the way to restart (#498)
        if [ -z "$_per" ] || answer_yes "$_per"; then power_now restart || echo "$(tl 'Restart to reach the login screen.')"; fi
    elif desktop_wanted && plan_part_in desktop && ! wm_session; then
        if dm_lists; then dm_how; elif tty_typed; then echo "$(tty_how)"; else echo "$(tl 'Log out and log in on the first console (tty1) to start the desktop.')"; fi
    elif rc_wanted; then echo "$(tl 'open a new shell (exec $SHELL): it reads your new shell files')"
    else echo "$(tl 'open a new terminal')"; fi
}
plan_write() {   # after the packages: the values the screen changed, written to the config
    while read -r _pwn _pwv; do
        case $_pwn in
            2) if [ "$_pwv" = yes ]; then config_set DESKTOP sway; else config_set DESKTOP none; fi ;;
            3) config_set LOGIN "$_pwv" ;;
            4) config_set QUIET_BOOT "$_pwv"; config_set QUIET_LOGIN "$_pwv" ;;
            5) config_set VOICE "$_pwv" ;;
            8) config_set SHELL_FILES "$_pwv" ;;
        esac
    done < "$TMP/plan.rows"
}
