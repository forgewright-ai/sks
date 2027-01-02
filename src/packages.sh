# shellcheck extended-analysis=false
# -------------------------------------------------------------- packages
# sets: DISTRO FAMILIES FAMILIES_SAID PKG_GUARD PKG_TRIED PM TOOLS_SIZE
# reads: MODE REPO ROOT STATE_DIR TMP YES
PM=
DISTRO=
PKG_GUARD=   # before|after when the firewall check, not the package manager, ended an install (pkg_install_on): the packages row says so
pm_detect() {
    # SPARK_OS_RELEASE pins the family (tests)
    _f=${SPARK_OS_RELEASE:-/etc/os-release}
    for w in $(sed -n 's/^ID=//p; s/^ID_LIKE=//p' "$_f" 2>/dev/null | tr -d '"'); do
        case " $FAMILIES " in *" $w "*) DISTRO=$w; break ;; esac
    done
    # the family's file decides, whole, and a Linux of no family has no list: a desktop keeps the lists the release it
    # started under exported, and they outranked the file of the release that runs now (after an update a package the
    # new one added was never asked for until the next login; another family's fixture got this machine's lists)
    unset PM PKG_SHELL PKG_CLI PKG_CONSOLE PKG_DESKTOP PKG_SOUND PKG_LOGIN PKG_BOOT PKG_NO_RECOMMENDS LOGIN_ACCOUNT PKG_WIFI PKG_PRINTING PRINT_GROUP PRINT_SYSTEM_GROUP NAME_CHECK PKG_DISCOVERY PKG_BROWSER PKG_MAIL
    [ -z "$DISTRO" ] || load_env "$REPO/distro/$DISTRO.env" || exit 1
    : "${PM:=}" "${PKG_SHELL:=}" "${PKG_CLI:=}" "${PKG_CONSOLE:=}" "${PKG_DESKTOP:=}" "${PKG_SOUND:=}" "${PKG_LOGIN:=}" "${PKG_BOOT:=}" "${PKG_NO_RECOMMENDS:=}" "${LOGIN_ACCOUNT:=}" "${PKG_WIFI:=}" "${PKG_PRINTING:=}" "${PRINT_GROUP:=}" "${PRINT_SYSTEM_GROUP:=}" "${NAME_CHECK:=}" "${PKG_DISCOVERY:=}" "${PKG_BROWSER:=}" "${PKG_MAIL:=}"
    # Ubuntu takes the Debian file and has no firefox-esr
    case " $(sed -n 's/^ID=//p; s/^ID_LIKE=//p' "$_f" 2>/dev/null | tr -d '"' | tr '\n' ' ')" in *" ubuntu "*) [ "$PKG_BROWSER" != firefox-esr ] || PKG_BROWSER=firefox ;; esac
    # Ubuntu 24.04, and what is built on it, has no starship
    ! grep -Eqx 'UBUNTU_CODENAME="?noble"?' "$_f" 2>/dev/null || PKG_SHELL=${PKG_SHELL% starship}
}
# the families, one distro/NAME.env each: ID first, then each ID_LIKE
# word; FAMILIES_SAID is what a todo row says of a Linux none match
FAMILIES='debian arch void fedora opensuse'
FAMILIES_SAID='Debian, Ubuntu, Arch, Void, Fedora and openSUSE'
pkg_listed() { case " $PKG_SHELL $PKG_CLI $PKG_CONSOLE $PKG_DESKTOP $PKG_SOUND $PKG_LOGIN " in *" $1 "*) return 0 ;; esac; return 1; }   # pkg_listed NAME -- the family's lists name the package (after pm_detect)
starship_listed() { pkg_listed starship; }   # the prompt comes with the packages: a family's list may
pkg_update_said() {   # -> the family's own step when an install is refused: a rolling distro wants the whole upgrade first
    case $PM in
        xbps) echo 'sudo xbps-install -Su' ;;   # not pacman: its install is that upgrade already
        dnf) echo 'sudo dnf upgrade --refresh' ;; zypper) echo 'sudo zypper dup' ;;
    esac
}
pkg_upgrade_said() {   # -> the family's own upgrade, or nothing
    case $PM in apt) echo 'sudo apt-get update && sudo apt-get upgrade' ;; pacman) echo 'sudo pacman -Syu' ;; *) pkg_update_said ;; esac
}
pkg_clean_said() {   # -> the family's own clean of its download cache, or nothing
    case $PM in xbps) echo 'sudo xbps-remove -O' ;; apt) echo 'sudo apt-get clean' ;; pacman) echo 'sudo pacman -Sc' ;; dnf) echo 'sudo dnf clean packages' ;; zypper) echo 'sudo zypper clean --all' ;; esac
}
tool_here() {   # tool_here NAME -- on PATH or in ~/.local/bin; under apt by Debian's name (fdfind, batcat), after pm_detect
    _n=$1
    if [ "$PM" = apt ]; then case $1 in fd) _n=fdfind ;; bat) _n=batcat ;; esac; fi
    command -v "$_n" >/dev/null 2>&1 || [ -x "$HOME/.local/bin/$_n" ]
}
pkg_installed() {   # pkg_installed NAME -- the manager's own database; rpm counts a provider (python3 is python313's capability on Tumbleweed)
    case $PM in
        apt) dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q 'install ok installed' ;;
        pacman) pacman -Qq "$1" >/dev/null 2>&1 ;;
        xbps) xbps-query "$1" >/dev/null 2>&1 ;;
        dnf|zypper) rpm -q --whatprovides "$1" >/dev/null 2>&1 ;;
        *) return 1 ;;
    esac
}
pkg_added() {   # pkg_added NAME... -- the packages sks brought, a line each: off names them and how to remove them
    mkdir_private "$STATE_DIR"
    for _pad in "$@"; do grep -qxF "$_pad" "$STATE_DIR/packages" 2>/dev/null || printf '%s\n' "$_pad" >> "$STATE_DIR/packages"; done
}
pkg_added_here() {   # -> those still installed, on one line; the list keeps them alone
    [ -s "$STATE_DIR/packages" ] || return 0
    while IFS= read -r _pah; do ! pkg_installed "$_pah" || printf '%s\n' "$_pah"; done < "$STATE_DIR/packages" > "$TMP/packages.here"
    cat "$TMP/packages.here" > "$STATE_DIR/packages"
    paste -sd' ' - < "$TMP/packages.here"
}
pkg_remove_said() { case $PM in apt) echo 'sudo apt remove' ;; pacman) echo 'sudo pacman -Rs' ;; xbps) echo 'sudo xbps-remove -R' ;; dnf) echo 'sudo dnf remove' ;; zypper) echo 'sudo zypper remove' ;; esac; }   # -> the command that takes packages away
pkg_install() {   # pkg_install NAME... -- as root, the manager's own way
    case $PM in
        apt) as_root apt-get update -qq || return $?
            # the packages the family's PKG_NO_RECOMMENDS names go in a call of their own, without their recommended packages
            _pkw=''; _pkn=''
            for _pkp in "$@"; do case " $PKG_NO_RECOMMENDS " in *" $_pkp "*) _pkn="$_pkn $_pkp" ;; *) _pkw="$_pkw $_pkp" ;; esac; done
            # shellcheck disable=SC2086
            [ -z "$_pkw" ] || as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq $_pkw || return $?
            # shellcheck disable=SC2086
            [ -z "$_pkn" ] || as_root env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends $_pkn ;;
        pacman) as_root pacman -S --needed --noconfirm "$@" ;;      # never -Sy alone: a rolling distro forbids the partial upgrade
        xbps) as_root xbps-install -Sy "$@" ;;                     # -S syncs the index; a stale xbps refuses (the todo names the upgrade)
        dnf) as_root dnf install -y "$@" ;;                        # dnf refreshes its own index when it is old
        zypper) as_root zypper --non-interactive install "$@" ;;   # the same: zypper refreshes first
        *) return 1 ;;
    esac
}
pkg_unasked() { [ "$YES" = 1 ] && [ -z "${_ont:-}${_onu:-}" ]; }   # a typed on --yes asks nothing, pacman's upgrade included; update's on terminal --yes leaves that question to the person
pkg_nobody() {   # -> true when no one here can answer: no terminal, and sudo wants its password or pacman asks before its upgrade
    [ ! -t 0 ] || return 1
    [ "$PM" != pacman ] || pkg_unasked || return 0   # its install is the upgrade, and it asks: with no terminal nobody answers, whatever stands in for one in a test
    [ "$(id -u)" -ne 0 ] && ! sudo -n true 2>/dev/null
}
pkg_run() {   # pkg_run CMD ARG... -- CMD run, its status the answer, what it says to its errors shown as it comes and kept for pkg_said. Its input and its output are its own: a question it asks is answered at the terminal
    : > "$TMP/pkg.said"; rm -f "$TMP/pkg.status"
    { { "$@" 2>&1 1>&3 3>&- && echo 0 > "$TMP/pkg.status" || echo $? > "$TMP/pkg.status"; } | tee -a "$TMP/pkg.said" >&2; } 3>&1
    return "$(cat "$TMP/pkg.status" 2>/dev/null || echo 1)"
}
pkg_said() { grep . "$TMP/pkg.said" 2>/dev/null | tail -n 1 | scrub_text | cut -c1-160; }   # -> the last line the package manager said to its errors, plain, 160 characters at most; nothing when it said nothing
# The family's own answer that the system must be upgraded before a package goes in, by the status of a failed install.
# xbps: 16 (EBUSY, "The 'xbps' package must be updated") and 8 (ENOEXEC, "Transaction aborted due to unresolved
# shlibs": the package needs libraries newer than the system's). zypper: 4, the one status a dependency it cannot
# solve ends in; it has no status for a system behind its repository, so an offer on 4 claims none. Every other status
# is no such answer (a name not found: xbps 2, zypper 104; a failed sync: xbps 1, zypper 106; zypper locked: 7), and
# apt, dnf and pacman have none: dnf says 1 for everything, and pacman's install is the upgrade
pkg_behind() {   # pkg_behind STATUS
    case $PM:$1 in xbps:16|xbps:8|zypper:4) return 0 ;; esac
    return 1
}
pkg_upgrade() {   # pkg_upgrade STATUS -- the family's full upgrade, for a failed install of that status. It is passed no answer and its input is the terminal's, checked here: the one who sees its question answers it. On xbps's 16, xbps itself first, as xbps says
    [ -t 0 ] || return 1
    case $PM in
        xbps) [ "$1" != 16 ] || pkg_run as_root xbps-install -u xbps || return $?
            pkg_run as_root xbps-install -Su ;;
        zypper) pkg_run as_root zypper dup ;;
        *) return 1 ;;
    esac
}
pkg_install_on() {
    PKG_GUARD=''
    # RPM firewall packages apply native service presets. Inspect them with
    # systemd itself in private scratch before allowing a missing backend in.
    _firewall_new=''
    case $PM in dnf|zypper)
        for _package in "$@"; do
            if [ "$_package" = nftables ] && ! pkg_installed nftables; then
                pkg_firewall_preset_safe || { PKG_GUARD=before; return 1; }
                _firewall_new=1
            fi
        done ;;
    esac
    # pacman refreshes with the full upgrade and asks before applying it
    if [ "$PM" = pacman ] && pkg_unasked; then pkg_run as_root pacman -Syu --needed --noconfirm "$@" || return $?
    elif [ "$PM" = pacman ]; then
        march_ask; _pio=0; pkg_run as_root pacman -Syu --needed "$@" || _pio=$?; march_back
        [ "$_pio" = 0 ] || return "$_pio"
    else pkg_run pkg_install "$@" || return $?; fi
    pkg_added "$@"
    [ -z "$_firewall_new" ] || pkg_firewall_inactive || { PKG_GUARD=after; return 1; }
}
TOOLS_SIZE=24000000   # the terminal's packages on the disk: bat, eza, fzf, zoxide, fd and starship on Debian 13, 23.6 MB, a round figure for the setup screens
emoji_pkg() { for _p in $PKG_DESKTOP; do case $_p in *emoji*) printf '%s' "$_p"; return 0 ;; esac; done; return 1; }   # -> the package of the family's emoji font, after pm_detect
emoji_terms() { case $PM in dnf) echo 'Twemoji|Twitter|CC-BY-4.0|creativecommons.org/licenses/by/4.0' ;; *) echo 'Noto Color Emoji|Google|OFL-1.1|openfontlicense.org' ;; esac; }   # -> its NAME, OWNER, LICENSE and LINK, as wiz_terms prints them
emoji_size() { case $PM in dnf) echo 2714970 ;; *) echo 10110428 ;; esac; }   # -> its download's bytes: Fedora 45's, and Debian 13's, the largest of the others
PKG_TRIED=   # what on's packages row was asked for: that row says how it went
pkg_tried() { PKG_TRIED=$1; }   # pkg_tried "NAME..." -- what on is about to install
pkg_bring() {   # pkg_bring ROW PACKAGE -- a package one setting needs, installed as that setting is made. True when it is in, or a dry run said it would be; false, with no row, where nobody can install it here
    [ -n "$PM" ] && [ -n "${2:-}" ] && ! pkg_installed "$2" || return 1
    case " $PKG_TRIED " in *" $2 "*) [ "$MODE" = dry ]; return ;; esac
    [ "$MODE" = dry ] || { root_can && ! pkg_nobody; } || return 1
    need "$1" "$(tl 'install %s (%s, sudo)' "$2" "$PM")" || return 0
    if pkg_install_on "$2"; then ok "$1" "$(tl '%s is installed' "$2")"; return 0; fi
    _pbs=$(pkg_said); acting=0
    row todo "$1" "$(tl '%s could not install %s -- fix that, then install it with %s' "$PM" "$2${_pbs:+ ($_pbs)}" "$PM")"
    return 1
}

pkg_firewall_preset_safe() (
    command -v systemctl >/dev/null 2>&1 && command -v systemd-analyze >/dev/null 2>&1 && command -v timeout >/dev/null 2>&1 || { echo "$(tl 'firewall: native service preset verification is unavailable; package installation stopped')" >&2; return 1; }
    _preset=$(mktemp -d "$TMP/firewall-preset.XXXXXX") || return 1
    trap 'rm -rf "$_preset"' EXIT; trap 'exit 143' INT TERM HUP
    systemd-analyze --system unit-paths > "$_preset/unit-paths" 2>/dev/null || return 1
    pkg_firewall_units_clear "$_preset/unit-paths" || return 1
    for _base in etc run usr/local/lib usr/lib; do
        _directory=$_base/systemd/system-preset
        if [ -e "$ROOT/$_directory" ] && { [ ! -d "$ROOT/$_directory" ] || [ ! -r "$ROOT/$_directory" ] || [ ! -x "$ROOT/$_directory" ]; }; then
            echo "$(tl 'firewall: native preset directories cannot be inspected; package installation stopped')" >&2
            return 1
        fi
        mkdir -p "$_preset/$_directory" || return 1
        for _file in "$ROOT/$_directory"/*.preset; do
            [ -e "$_file" ] || [ -L "$_file" ] || continue
            if [ -f "$_file" ]; then
                head -c 65537 "$_file" > "$_preset/$_directory/${_file##*/}" || return 1
                [ "$(wc -c < "$_preset/$_directory/${_file##*/}")" -le 65536 ] || { echo "$(tl 'firewall: native presets exceed the inspection bound; package installation stopped')" >&2; return 1; }
            elif [ -L "$_file" ] && [ "$(readlink "$_file")" = /dev/null ]; then
                : > "$_preset/$_directory/${_file##*/}"   # preserve the native basename mask
            else echo "$(tl 'firewall: native presets could not be inspected safely; package installation stopped')" >&2; return 1; fi
        done
    done
    mkdir -p "$_preset/usr/lib/systemd/system" || return 1
    printf '%s\n' '[Service]' 'ExecStart=/bin/true' '[Install]' 'WantedBy=multi-user.target' > "$_preset/usr/lib/systemd/system/nftables.service"
    if ! systemctl --root="$_preset" --no-reload --preset-mode=enable-only preset nftables.service > "$_preset/result" 2>&1; then
        echo "$(tl 'firewall: native service presets could not be verified; package installation stopped')" >&2
        return 1
    fi
    if [ -L "$_preset/etc/systemd/system/multi-user.target.wants/nftables.service" ]; then
        echo "$(tl 'firewall: native presets would enable nftables.service; review that policy before installing the backend')" >&2
        return 1
    fi
    # Revalidate the same bounded snapshot immediately before package dispatch.
    # An administrator can still change system policy afterward; never undo it.
    for _base in etc run usr/local/lib usr/lib; do
        _directory=$_base/systemd/system-preset
        for _file in "$ROOT/$_directory"/*.preset "$_preset/$_directory"/*.preset; do
            [ -e "$_file" ] || [ -L "$_file" ] || continue
            if ! cmp -s "$ROOT/$_directory/${_file##*/}" "$_preset/$_directory/${_file##*/}"; then
                echo "$(tl 'firewall: native presets changed during review; package installation stopped')" >&2
                return 1
            fi
        done
    done
    pkg_firewall_units_clear "$_preset/unit-paths"
)

pkg_firewall_units_clear() {   # native lookup paths include transient, generator and system.control units
    [ -s "$1" ] || return 1
    while IFS= read -r _unit_path; do
        case $_unit_path in /*) ;; *) return 1 ;; esac
        _units=$ROOT$_unit_path
        if [ -L "$_units" ]; then
            echo "$(tl 'firewall: linked native unit directories need package review; their configuration is preserved')" >&2
            return 1
        fi
        if [ -e "$_units/nftables.service" ] || [ -L "$_units/nftables.service" ]; then
            echo "$(tl 'firewall: an existing native nftables service needs package review; its configuration is preserved')" >&2
            return 1
        fi
        [ -e "$_units" ] || continue
        [ -d "$_units" ] && [ -r "$_units" ] && [ -x "$_units" ] || return 1
        _links=$(find "$_units" -type l -exec sh -c '
            for candidate do
                if [ -d "$candidate" ]; then echo unknown; continue; fi
                target=$(readlink -f "$candidate") || target=$(readlink "$candidate") || { echo unknown; continue; }
                case $target in nftables.service|*/nftables.service) echo present ;; esac
            done' sh {} + 2>/dev/null) || return 1
        if [ -n "$_links" ]; then
            echo "$(tl 'firewall: a native nftables activation link needs package review; its configuration is preserved')" >&2
            return 1
        fi
    done < "$1"
}

pkg_firewall_inactive() {   # report an unexpected native change; never disable, mask, stop or overwrite it
    _enable_rc=0; _enabled=$(timeout 3 systemctl --root="${ROOT:-/}" is-enabled nftables.service 2>/dev/null) || _enable_rc=$?
    _active_rc=0; _active=$(timeout 3 systemctl --no-pager show --property=ActiveState --value nftables.service 2>/dev/null) || _active_rc=$?
    if [ "$_enable_rc" -ne 1 ] || [ "$_active_rc" -ne 0 ] || [ "$_enabled" != disabled ] || [ "$_active" != inactive ]; then
        echo "$(tl 'firewall: package installed, but native service inactivity could not be verified; inspect nftables.service before continuing (native changes are preserved)')" >&2
        return 1
    fi
}

