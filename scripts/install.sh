#!/usr/bin/env bash
# install.sh — put every lazernet-scripts command on PATH, and link the dotfiles and user timers.
# Safe to re-run. No sudo: commands are symlinked into ~/.local/bin (on PATH), so a
# `git pull` updates them in place.
#     bash ~/lazernet-scripts/scripts/install.sh              commands + user timers
#     bash ~/lazernet-scripts/scripts/install.sh --dotfiles   also replace ~/.bashrc etc. with the
#                                                             repo's copies (old ones kept as .bak)
set -e

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="${HOME}/.local/bin"
UNITS="${HOME}/.config/systemd/user"
mkdir -p "$BIN" "$UNITS"
echo "==> lazernet-scripts from $REPO_DIR"

echo "==> Commands → $BIN"
for script in "$REPO_DIR/scripts"/*; do
    name="$(basename "$script")"
    [ -f "$script" ] && [ -x "$script" ] || continue
    [ "$name" = "install.sh" ] && continue
    target="$BIN/$name"
    if [ -L "$target" ] && [ "$(readlink -f "$target")" = "$(readlink -f "$script")" ]; then
        echo "  [ok]    $name"
    elif [ -e "$target" ] || [ -L "$target" ]; then
        echo "  [skip]  $name: $target already exists and isn't ours (move it away and re-run)"
    else
        ln -s "$script" "$target"
        echo "  [link]  $name"
    fi
done

if [ "${1:-}" = "--dotfiles" ] && [ -d "$REPO_DIR/dotfiles" ]; then
    echo "==> Dotfiles → $HOME"
    for dotfile in "$REPO_DIR/dotfiles"/.*; do
        name="$(basename "$dotfile")"
        { [ "$name" = "." ] || [ "$name" = ".." ]; } && continue
        target="${HOME}/${name}"
        if [ -L "$target" ]; then
            echo "  [ok]    $name"
        elif [ -f "$target" ]; then
            mv "$target" "${target}.bak"
            ln -s "$dotfile" "$target"
            echo "  [link]  $name (old one kept as ${name}.bak)"
        else
            ln -s "$dotfile" "$target"
            echo "  [link]  $name"
        fi
    done
fi

if [ -d "$REPO_DIR/systemd" ]; then
    echo "==> User timers → $UNITS"
    for unit in "$REPO_DIR/systemd"/*.service "$REPO_DIR/systemd"/*.timer; do
        [ -e "$unit" ] || continue
        name="$(basename "$unit")"
        if [ -L "$UNITS/$name" ]; then echo "  [ok]    $name"; else ln -sf "$unit" "$UNITS/$name"; echo "  [link]  $name"; fi
    done
    systemctl --user daemon-reload
    for timer in "$REPO_DIR/systemd"/*.timer; do
        [ -e "$timer" ] || continue
        systemctl --user enable --now "$(basename "$timer")" >/dev/null 2>&1 && echo "  [on]    $(basename "$timer")"
    done
fi

echo "==> Done. Check with: lazernet check"
