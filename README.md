# Sway desktop and terminal

Tokyo Night settings for Sway, Waybar, Rofi, Mako, Kitty, Zsh, Yazi, LazyGit, and Neovide. The desktop has a responsive bottom panel, window controls, a four-window tiling grid, media cards, persistent notifications, and screenshot actions.

## Restore on a new machine

The configuration assumes the standard XDG paths. Install the desktop programs before starting Sway. The launcher scripts use packaged commands where available.

- Desktop and capture tools include Sway, swaybg, swayidle, Waybar, Rofi, Mako, Swaylock, SwayOSD, playerctl, brightnessctl, grim, slurp, wl-clipboard, libnotify, FFmpeg, and xdg-utils.
- Waybar cards use Python, PyGObject, GTK 4, and gtk4-layer-shell. The Wi-Fi and Bluetooth menus use Impala with iwd and bluetui with BlueZ.
- The terminal uses Kitty, ttf-martian-mono-nerd, Zsh, fzf, ripgrep, lsd, bat, Git, fd, zoxide, less, jq, Neovim, and Yazi. Git Delta, Fastfetch, Zsh autosuggestions, and Zsh syntax highlighting activate when installed.

From the repository root, copy the settings you want. The interactive copies let you compare existing files before replacing them.

    mkdir -p "$HOME/.config" "$HOME/.wallpaper"
    cp -ai config/. "$HOME/.config/"
    theme_file=$(mktemp)
    sed "s|@HOME@|$HOME|g" config/sway/tokyonight.conf.in > "$theme_file"
    cp -i "$theme_file" "$HOME/.config/sway/tokyonight.conf"
    rm -f "$theme_file"
    cp -i home/.zshrc "$HOME/.zshrc"
    bat cache --build

Put your own PNG or JPEG images in ~/.wallpaper and choose them in **Super+, → Wallpaper**. The menu generates the blurred Kitty wallpaper. Pick the lock-screen wallpaper and avatar from their entries in Settings. The screenshot folder uses your XDG Pictures directory. If your brightness device differs, update the brightnessctl device in the Sway config.

To use Yazi as the graphical directory handler, install its desktop entry and set the MIME association.

    mkdir -p "$HOME/.local/share/applications"
    sed "s|@HOME@|$HOME|g" local/share/applications/yazi.desktop.in > "$HOME/.local/share/applications/yazi.desktop"
    xdg-mime default yazi.desktop inode/directory

Press **Super+Shift+E** for Cancel, Log out, Restart, and Shut down. Cancel is selected by default. Restart and Shut down ask for confirmation. Install **polkit** and **polkit-gnome** for logind power authorization. Sway starts the graphical agent on login and reload.

## Terminal shortcuts

**Ctrl+T** finds files, **Alt+G** searches inside files and opens a match in Neovim, and **Ctrl+R** searches shell history. Type a prefix such as **git**, then use **Up** and **Down** to cycle through matching commands. In Kitty, **Ctrl+Alt+V/H** opens a split, **Ctrl+Alt+Arrow** changes panes, and adding **Shift** resizes the selected pane.

Zsh includes Oh My Zsh-style Git shortcuts, **..** and **...** for parent directories, **take DIRECTORY** to create and enter a directory, and **Esc Esc** to toggle a sudo prefix on the current or previous command. The command runs only when you press Enter.

The Git example points at the conventional ~/.ssh/id_ed25519 identity for SSH remotes. Set your own Git author name and email on each machine.

Run **lg** to open LazyGit with Nerd Font icons and Delta diffs. Yazi opens text in Neovim by default. Press **Shift+O** for the Neovide option, **g w** for wallpapers, and **g p** for projects. Neovide uses your Neovim colorscheme and MartianMono Nerd Font Mono.

Install **pinentry** for GPG passphrase prompts and add the setting in `home/.gnupg/gpg-agent.conf` to your existing GPG agent configuration. Run `gpgconf --reload gpg-agent` to apply it. Graphical Zsh sessions use GTK Pinentry for both SSH and sudo. Open a new shell after installing the settings. For a script that needs a graphical sudo prompt, use `sudo -A` with the configured `SUDO_ASKPASS`.

## Optional builds and login theme

The main Sway config works with stock Sway. It uses stock Swaylock when no custom locker has been installed.

- Apply patches/sway-1.12-window-controls.patch and patches/sway-1.12-fullscreen-floating.patch to upstream Sway 1.12, then build it with Meson and Ninja against wlroots 0.20. This build handles native app maximize and minimize requests and keeps floating windows above fullscreen on their workspace. Use **Super+Space** to switch between tiled and floating windows. To use the included login entry, install its compositor binary as /usr/local/bin/sway-window-controls and copy the desktop entry to /usr/share/wayland-sessions/.
- Apply patches/swaylock-1.8.6-waveform.patch to upstream Swaylock 1.8.6. Build with PAM and GdkPixbuf enabled and install the resulting executable as ~/.config/swaylock/swaylock-wave. Keep the distro's Swaylock PAM configuration installed.
- The Tokyo Night tuigreet configuration is in system/greetd/config.toml. Review it against the machine's greetd settings before installing it in /etc/greetd/.

Wallpaper images, profile pictures, SSH keys, commit identity settings, notification and shell history, caches, and locally built binaries are stored outside this repository.
