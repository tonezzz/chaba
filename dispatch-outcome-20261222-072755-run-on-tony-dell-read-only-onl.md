# Dispatch outcome — xrdp-xsession-path-readonly-check

Card: `xrdp-xsession-path-readonly-check` (ref OPS-2970)
Run: 2026-12-22 on mn01, all checks executed read-only over `ssh tony-dell` (BatchMode, no writes/restarts/kills).

## Verdict

**YES — `/home/tony/.xsession` is honored on the tony-dell xrdp path, and a file containing `exec dbus-run-session -- startlxqt` would be executed.** This is proven both statically (full chain traced) and empirically (runtime artifacts show the existing `.xsession` ran via xrdp on 2026-12-21 13:51 and its LXQt stderr log was written today 2026-12-22 06:51).

Notably, `/home/tony/.xsession` **already exists** and already contains a near-identical repair (applied 2026-06-27).

## Evidence

### (1) /home/tony/.xsession — EXISTS

- mode `775` (`-rwxrwxr-x`), owner `tony:tony`, size 305 bytes
- mtime `2026-06-27 09:39:12.885642609 +0700`
- exact content:

```sh
#!/bin/sh
export XDG_RUNTIME_DIR=/run/user/1000/xrdp-$$
mkdir -p "$XDG_RUNTIME_DIR"
chmod 700 "$XDG_RUNTIME_DIR"
/bin/echo "xsession ran at $(date), XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR" > /tmp/xrdp-debug.txt
unset DBUS_SESSION_BUS_ADDRESS
exec dbus-run-session -- /usr/bin/startlxqt 2>/tmp/xrdp-lxqt-err.log
```

Executable bit set; owner tony (uid=1000) can exec it — satisfies the `[ -x ]` check in determine-startup.

### (2) /etc/xrdp/startwm.sh — exact content

- mode `755`, owner `root:root`, mtime `2026-02-01 02:32:20 +0700`

```sh
#!/bin/sh
# xrdp X session start script (c) 2015, 2017, 2021 mirabilos
# published under The MirOS Licence

# Rely on /etc/pam.d/xrdp-sesman using pam_env to load both
# /etc/environment and /etc/default/locale to initialise the
# locale and the user environment properly.

if test -r /etc/profile; then
	. /etc/profile
fi

if test -r ~/.profile; then
	. ~/.profile
fi

test -x /etc/X11/Xsession && exec /etc/X11/Xsession
exec /bin/sh /etc/X11/Xsession
```

It execs `/etc/X11/Xsession` with **no arguments** (fallback `/bin/sh` only if not executable — it is, mode 755 root:root). No direct WM invocation; no STARTUP override.

`/etc/xrdp/sesman.ini`: `UserWindowManager=startwm.sh`, `DefaultWindowManager=startwm.sh` (lines 8, 10); `[Sessions]`-style overrides absent — every xrdp session type funnels to startwm.sh.

### (3) /etc/X11/Xsession.options and Xsession.options.d

`/etc/X11/Xsession.options` — mode `644`, `root:root`, mtime `2025-06-13 15:02:56 +0700`, exact content:

```
# $Id: Xsession.options 189 2005-06-11 00:04:27Z branden $
#
# configuration options for /etc/X11/Xsession
# See Xsession.options(5) for an explanation of the available options.
allow-failsafe
allow-user-resources
allow-user-xsession
use-ssh-agent
use-session-dbus
```

`/etc/X11/Xsession.options.d/` — **does not exist** on this host (Debian/Ubuntu layout; `/etc/X11/Xsession` checks for it via `run-parts --regex '\.conf$'` but the dir is absent, so only the single options file applies). No `no-allow-user-xsession` negation anywhere.

### (4) Does the effective Xsession path honor ~/.xsession? YES

Chain (all files read on tony-dell):

1. sesman.ini → `startwm.sh` (all session types).
2. `startwm.sh` → sources `/etc/profile`, `~/.profile` (PATH setup only), then `exec /etc/X11/Xsession` (no args).
3. `/etc/X11/Xsession` (mode 755, root:root, mtime 2026-02-28) reads `Xsession.options` into `OPTIONS`, defines `has_option`, then `run-parts`-sources every file in `/etc/X11/Xsession.d/` in order.
4. `20x11-common_process-args`: no args → `STARTUP` stays empty.
5. `40x11-common_xsessionrc`: sources `~/.xsessionrc` if present — absent on tony-dell.
6. `50x11-common_determine-startup`: `STARTUP` empty + `has_option allow-user-xsession` true → iterates `"$USERXSESSION"` (`$HOME/.xsession`) then `"$ALTUSERXSESSION"` (`$HOME/.Xsession`); first existing file wins — executable → `STARTUP=$file`, non-executable → `STARTUP="$shell $file"`. `~/.Xsession` absent.
7. `55gnome-session_gnomerc` / `55xfce4-session`: only adjust `XDG_DATA_DIRS` when `BASESTARTUP` is gnome/xfce — they do **not** modify `STARTUP`.
8. `99x11-common_start`: `exec $STARTUP` → `exec /home/tony/.xsession`.

`allow-user-xsession` is **enabled** (present in Xsession.options, no later `no-` negation; options.d absent). `USERXSESSION=$HOME/.xsession` is hardcoded in Xsession.

### (5) Would `exec dbus-run-session -- startlxqt` in ~/.xsession be honored? YES

- Static: full chain above terminates in `exec $STARTUP` = the user's `.xsession`; file is executable; shebang `#!/bin/sh`.
- Empirical: `/tmp/xrdp-debug.txt` (written **by** `.xsession` itself) contains `xsession ran at Mon Dec 21 01:51:13 PM +07 2026, XDG_RUNTIME_DIR=/run/user/1000/xrdp-47032`, mtime Dec 21 13:51. `/tmp/xrdp-lxqt-err.log` (the `2>` target of the `dbus-run-session -- startlxqt` exec) mtime **Dec 22 06:51** — the LXQt session stderr stream was live ~40 min before this check.
- Binaries verified: `/usr/bin/startlxqt` (755 root:root, wrapper script that sets XDG dirs and execs `lxqt-session`), `/usr/bin/dbus-run-session` (755), `/usr/bin/lxqt-session` (755) all present. `dbus-run-session` uses execvp → bare `startlxqt` resolves via PATH (`/usr/bin` in PATH via /etc/profile + ~/.profile).

### Deltas / caveats vs the candidate text

- The existing `.xsession` is **not** identical to the candidate: it adds `XDG_RUNTIME_DIR=/run/user/1000/xrdp-$$` setup, a debug echo to `/tmp/xrdp-debug.txt`, `unset DBUS_SESSION_BUS_ADDRESS`, uses absolute `/usr/bin/startlxqt`, and redirects stderr to `/tmp/xrdp-lxqt-err.log`. A bare `exec dbus-run-session -- startlxqt` would still be honored but would (a) drop the XDG_RUNTIME_DIR override — dbus-run-session would then use the default `/run/user/1000/bus` (uid 1000 confirmed; the dir exists, mode 700), potentially conflicting with an existing user bus, and (b) lose the stderr capture that makes `/tmp/xrdp-lxqt-err.log` diagnosable.
- `use-session-dbus` is enabled, so `75dbus_dbus-launch` runs `dbus-launch --exit-with-session` before `.xsession`; the existing `.xsession` then unsets `DBUS_SESSION_BUS_ADDRESS` and wraps itself in `dbus-run-session`, so LXQt gets its own private bus. The dbus-launch bus is orphaned-but-harmless (exits with the X session). Same behavior would apply to the candidate.
- `~/.xsession-errors` is the shared Xsession log for ALL session types on the host (not xrdp-specific) — its Dec 21 13:51 GNOME-flavored `XDG_DATA_DIRS` line likely came from a console/greeter session, not proof about xrdp.

## spec_coverage

```yaml
spec_coverage:
  - item: "(1) whether /home/tony/.xsession exists; if present exact content, mode, owner, mtime"
    status: done
    note: "Exists; full content/mode 775/tony:tony/mtime 2026-06-27 09:39:12 +0700 captured above"
  - item: "(2) exact relevant content/mode/owner of /etc/xrdp/startwm.sh"
    status: done
    note: "Full 21-line script captured; mode 755 root:root mtime 2026-02-01"
  - item: "(3) exact relevant content of /etc/X11/Xsession.options and any /etc/X11/Xsession.options.d files"
    status: done
    note: "options file captured verbatim; Xsession.options.d does not exist on host"
  - item: "(4) whether effective Xsession path honors ~/.xsession; allow-user-xsession status; how startwm.sh invokes Xsession/WMs"
    status: done
    note: "allow-user-xsession enabled; chain sesman->startwm.sh->/etc/X11/Xsession->50determine-startup->99exec traced file-by-file"
  - item: "(5) assess whether ~/.xsession = 'exec dbus-run-session -- startlxqt' would be honored; yes/no/unknown verdict"
    status: done
    note: "YES — statically proven and empirically confirmed via /tmp/xrdp-debug.txt + xrdp-lxqt-err.log mtimes"
  - item: "READ-ONLY only; do not implement candidate repair"
    status: done
    note: "All checks via ssh read commands (ls/stat/cat/grep/tail); zero writes, restarts, kills, or mutations"
```

## How to verify

Re-run on tony-dell (all read-only):

```sh
ssh tony-dell 'ls -la /home/tony/.xsession; cat /home/tony/.xsession'
ssh tony-dell 'cat /etc/xrdp/startwm.sh; cat /etc/X11/Xsession.options'
ssh tony-dell 'grep -n "USERXSESSION\|allow-user-xsession" /etc/X11/Xsession /etc/X11/Xsession.d/50x11-common_determine-startup'
ssh tony-dell 'ls -la /tmp/xrdp-debug.txt /tmp/xrdp-lxqt-err.log'
```

## Lessons

- The candidate repair is ALREADY deployed: `/home/tony/.xsession` exists since 2026-06-27 with a superset of the proposed content — check for an existing file before treating a "write ~/.xsession" card as new work.
- `/tmp/xrdp-debug.txt` + `/tmp/xrdp-lxqt-err.log` are living proof artifacts: the former is written by `.xsession` itself, the latter captures the whole LXQt session's stderr — cheap consumer-side verification for any xrdp-session change.
- On Debian/Ubuntu x11-common, `~/.xsession` honoring is gated by `allow-user-xsession` in `/etc/X11/Xsession.options` (there is no `Xsession.options.d` dir — that's not a Debian path); `50x11-common_determine-startup` prefers `~/.xsession` over `~/.Xsession`, and `99x11-common_start` does `exec $STARTUP`.
- xrdp session chain on this host: sesman.ini `UserWindowManager/DefaultWindowManager=startwm.sh` → `startwm.sh` execs `/etc/X11/Xsession` argless → Xsession.d run-parts chain. Any "which WM runs" question resolves through this chain, not through xrdp.ini.
