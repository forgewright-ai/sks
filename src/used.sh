# --- used: a computer somebody uses already, and its login screen
# sets: DM_DEFAULT DM_SESSION DM_START
# reads: LOGIN_ETC MODE OS REPO ROOT STATE_DIR TMP
# sks sets up a new computer whole. One in use has a login screen or another desktop: there it adds the desktop and the
# tools, and the login screen, the boot, the shell files, the folders and the settings of the other programs stay as they
# are unless the person says yes to each.
DM_SESSION=usr/share/wayland-sessions/sks.desktop   # sks in the list of sessions: GDM, SDDM and LightDM all read this folder
DM_START=usr/local/lib/spark-shell/session          # what it starts: one path with no quotes, since SDDM splits the line at each space
dm_file() { case $1 in /*) printf '%s' "$ROOT$1" ;; *) printf '%s' "$ROOT/etc/systemd/system/$1" ;; esac; }   # dm_file TARGET -> the service the link display-manager.service names
dm_unit() {   # -> the login screen that is not sks's, by its service: gdm3, sddm; nothing with none, or with greetd
    _dmu=$(readlink "$ROOT/etc/systemd/system/display-manager.service" 2>/dev/null) || _dmu=''
    [ -z "$_dmu" ] || [ -e "$(dm_file "$_dmu")" ] || _dmu=''   # removed: Ubuntu leaves its link
    _dmu=${_dmu##*/}; _dmu=${_dmu%.service}
    case $_dmu in
        display-manager*|xdm)   # openSUSE starts the one its alternatives name
            _dma=$(readlink "$ROOT/etc/alternatives/default-displaymanager" 2>/dev/null) || _dma=''
            [ -z "$_dma" ] || [ -e "$ROOT$_dma" ] || _dma=''
            [ -z "$_dma" ] || _dmu=${_dma##*/} ;;
        '') for _dma in gdm sddm lightdm lxdm slim xdm ly emptty; do [ ! -L "$ROOT/var/service/$_dma" ] || [ ! -e "$ROOT/etc/sv/$_dma/run" ] || [ -e "$ROOT/etc/sv/$_dma/down" ] || { _dmu=$_dma; break; }; done ;;   # Void
    esac
    case $_dmu in greetd|null) ;; *) printf '%s' "$_dmu" ;; esac
}
dm_here() { [ -n "$(dm_unit)" ]; }
dm_name() {   # -> the name its people know
    case $(dm_unit) in gdm|gdm3) echo GDM ;; sddm) echo SDDM ;; lightdm) echo LightDM ;; plasmalogin) echo 'Plasma Login Manager' ;; *) dm_unit ;; esac
}
login_where() { if dm_lists; then echo "$(tl 'to start sks, choose it on the login screen')"; elif tty_typed; then echo "$(tl 'to start sks, log in on tty1 and type sks desktop')"; else echo "$(tl 'to start sks, log in on tty1')"; fi; }
tty_typed() { ! rc_wanted && ! { login_wanted && login_switched; }; }   # a text login with the person's own shell files: nothing there starts the desktop
tty_how() { tl 'log in on the first console (tty1) and type sks desktop'; }
dm_lists() { dm_here && [ -f "$ROOT/$DM_SESSION" ]; }
dm_how() {   # the whole way in, a line each. GDM shows its gear only after the name, and remembers the choice
    case $(dm_unit) in
        gdm|gdm3) printf '%s\n' "$(tl 'to start sks, log out and click your name')" "$(tl 'click the gear icon at the bottom right and choose sks')" "$(tl 'you only do this once')" ;;
        *) printf '%s\n' "$(tl 'to start sks, log out')" "$(tl 'choose sks in the list of desktops, then log in')" ;;
    esac
}
dm_sum() { cat "$REPO/template/$DM_SESSION" "$REPO/template/$DM_START" | cksum; }
dm_apply() {   # on desktop's row: sks in the list of the login screen that is here
    dm_here || return 0
    _dms=$(dm_sum)
    if [ "$(cat "$STATE_DIR/gdm.session" 2>/dev/null)" = "$_dms" ] && dm_lists && [ -x "$ROOT/$DM_START" ]; then ok login "$(tl 'sks is on the login screen') (/$DM_SESSION)"; return 0; fi
    need login "$(tl 'add sks to the login screen (sudo)'): /$DM_SESSION /$DM_START" && seat_root on "$(dm_name)" || return 0
    if root_swap "$REPO/template/$DM_START" "$ROOT/$DM_START" 0755 && root_try "$REPO/template/$DM_SESSION" "$ROOT/$DM_SESSION" 0644; then
        mkdir_private "$STATE_DIR"; printf '%s\n' "$_dms" > "$STATE_DIR/gdm.session"
        ok login "$(tl 'sks is on the login screen') (/$DM_SESSION)"
    else row todo login "$(tl 'sks is not on the login screen -- run sks on desktop')${root_why:+ ($root_why)}"; acting=0; fi
}
dm_off() {   # by the record only
    [ -e "$STATE_DIR/gdm.session" ] || return 0
    need login "$(tl 'remove sks from the login screen (sudo)')" || return 0
    seat_root off "$(tl 'login screen')" || return 0
    if root_do rm -f "$ROOT/$DM_SESSION" "$ROOT/$DM_START"; then
        root_do rmdir "$ROOT/${DM_START%/*}" 2>/dev/null || :   # the folder while nothing else of sks's is in it
        rm -f "$STATE_DIR/gdm.session"; row ok login "$(tl 'sks is no longer on the login screen')"
    else row todo login "/$DM_SESSION -- sks off desktop"; fi
}

# --- the change of login screen: sks's in place of theirs on a yes alone. The link that starts theirs is kept in the
# record dm, and off puts it back. Theirs stays installed and runs until the restart
DM_DEFAULT=etc/X11/default-display-manager   # Debian's and Ubuntu's: the program of the login screen. Removing the one it names gives the boot link back to it, and nothing would start
dm_debconf() {   # dm_debconf LINE... -- greetd in or out of debconf's list of login screens: an update of LightDM or SDDM puts its own name back over one that is not in it
    ! command -v debconf-communicate >/dev/null 2>&1 || printf '%s\n' "$@" | root_do env DEBIAN_FRONTEND=noninteractive debconf-communicate greetd >/dev/null 2>&1 || :
}
dm_default_give() {   # the file names greetd, and the record dm.default keeps what it said
    _ddo=$(cat "$ROOT/$DM_DEFAULT" 2>/dev/null) || return 0
    for _ddg in /usr/sbin/greetd /usr/bin/greetd ''; do [ ! -x "$ROOT$_ddg" ] || break; done
    [ -f "$ROOT$_ddg" ] || return 0
    if [ "$_ddo" != "$_ddg" ]; then
        printf '%s\n' "$_ddo" > "$TMP/dm.default"; root_put "$TMP/dm.default" "$ROOT/$LOGIN_ETC/dm.default"
        printf '%s\n' "$_ddg" > "$TMP/dm.default"; root_put "$TMP/dm.default" "$ROOT/$DM_DEFAULT"
    fi
    login_rec dm.default && _ddo=$(cat "$ROOT/$LOGIN_ETC/dm.default") || return 0
    dm_debconf 'REGISTER shared/default-x-display-manager shared/default-x-display-manager' "REGISTER ${_ddo##*/}/daemon_name greetd/daemon_name" "SET greetd/daemon_name $_ddg"
}
dm_default_back() {   # by the record, where the file still names greetd; the name of one removed since goes
    login_rec dm.default || return 0
    _ddo=$(cat "$ROOT/$LOGIN_ETC/dm.default")
    case $(cat "$ROOT/$DM_DEFAULT" 2>/dev/null) in */greetd)
        if [ -e "$ROOT$_ddo" ]; then printf '%s\n' "$_ddo" > "$TMP/dm.default"; root_put "$TMP/dm.default" "$ROOT/$DM_DEFAULT"
        else root_do rm -f "$ROOT/$DM_DEFAULT"; fi ;;
    esac
    dm_debconf 'UNREGISTER shared/default-x-display-manager' 'UNREGISTER greetd/daemon_name'
    login_unrecord dm.default
}
dm_give() {   # -> 0 when greetd takes the next boot; theirs back where it cannot
    _dgu=$(dm_unit); _dgl=$ROOT/etc/systemd/system/display-manager.service
    if [ -z "$_dgu" ]; then
        [ ! -L "$_dgl" ] || [ -e "$(dm_file "$(readlink "$_dgl")")" ] || root_do rm -f "$_dgl"   # the link of one removed would stop greetd's
        ! login_rec dm || dm_default_give; return 0   # a switch that stopped halfway: theirs is out already
    fi
    if [ "$(init_shape)" != systemd ]; then   # Void: a down file holds it from the next boot, and this session goes on
        login_rec dm || { printf '%s\n' "$_dgu" > "$TMP/dm"; root_put "$TMP/dm" "$ROOT/$LOGIN_ETC/dm"; }
        root_do touch "$ROOT/etc/sv/$_dgu/down"; return
    fi
    login_rec dm || { readlink "$_dgl" > "$TMP/dm"; root_put "$TMP/dm" "$ROOT/$LOGIN_ETC/dm"; }
    if root_do rm -f "$_dgl"; then dm_default_give; root_turned "$_dgu.service" off; return 0; fi
    login_unrecord dm; return 1
}
dm_back() {   # by the record: the login screen that was here starts again from the next boot
    dm_default_back
    login_rec dm || return 0
    _dbt=$(cat "$ROOT/$LOGIN_ETC/dm")
    case $_dbt in
        ''|*[!A-Za-z0-9@._/-]*) ;;
        /*|../*)
            _dbl=$ROOT/etc/systemd/system/display-manager.service
            [ -e "$(dm_file "$_dbt")" ] || { login_unrecord dm; return 0; }   # removed since: tty1 has the text login
            if [ -L "$_dbl" ] && case $(readlink "$_dbl") in */greetd.service) false ;; esac; then login_unrecord dm; return 0; fi   # another one since: theirs to keep
            root_do ln -sfn "$_dbt" "$_dbl" || { row todo login "/${_dbl#"$ROOT"/} -- sks off login"; acting=0; return 1; }
            _dbu=${_dbt##*/}; root_turned "$_dbu" on ;;
        *) [ -e "$ROOT/etc/sv/$_dbt/run" ] || { login_unrecord dm; return 0; }
            root_do rm -f "$ROOT/etc/sv/$_dbt/down" || return 1; root_turned "$_dbt" on ;;
    esac
    login_unrecord dm
    row ok login "$(tl '%s is the login screen again from the next boot' "$(dm_name)")"
}

# --- in use or new
sessions_other() {   # -> 0 where another desktop is installed: a session that is not sks's. sway's own came with sks's packages, unless the person has a config of theirs for it
    for _soe in "$ROOT"/usr/share/wayland-sessions/*.desktop "$ROOT"/usr/share/xsessions/*.desktop "$ROOT"/usr/local/share/wayland-sessions/*.desktop "$ROOT"/usr/local/share/xsessions/*.desktop; do
        [ -f "$_soe" ] || continue
        case ${_soe##*/} in
            sks.desktop) ;;
            sway.desktop)
                [ ! -e "$HOME/.config/sway/config.bak" ] || return 0   # theirs, from before sks's took its place
                [ ! -f "$HOME/.config/sway/config" ] || grep -q 'rendered by spark-shell' "$HOME/.config/sway/config" || return 0 ;;
            *) return 0 ;;
        esac
    done
    return 1
}
machine_used() { [ "$OS" != Darwin ] && { dm_here || login_rec dm || sessions_other; }; }   # a login screen, one sks's took the place of, or another desktop
machine_first_used() { machine_fresh && machine_used; }   # sks is new on a computer in use: what it would take over starts at no

# --- the shell files: sks's .bashrc and .bash_profile, or the person's (SHELL_FILES=no)
rc_wanted() { [ "${SHELL_FILES:-yes}" != no ]; }
rc_back() {   # SHELL_FILES=no: a link of sks's goes, and the file from before is back
    for _rbf in $(rc_files); do
        link_ours "$HOME/$_rbf" || continue
        changes=$((changes + 1))
        if [ "$MODE" = dry ]; then row would restore "$HOME/$_rbf"; else restore_one "$HOME/$_rbf"; fi
    done
}
rc_path_said() {   # with their shell files, a login shell of theirs may not look in ~/.local/bin: then one line says what to add
    [ "$MODE" = apply ] && ! rc_wanted || return 0
    case ":$PATH:" in *":$HOME/.local/bin:"*) return 0 ;; esac
    # Debian's and Ubuntu's .profile adds the folder at the next login, now that it is there
    for _rpf in .bash_profile .bash_login .profile .bashrc .zprofile .zshrc .zshenv .config/fish/config.fish; do
        ! grep -qs '\.local/bin' "$HOME/$_rpf" || return 0
    done
    row todo shell "$(tl 'to type sks in a terminal, add %s to your PATH' "~/.local/bin")"
}
