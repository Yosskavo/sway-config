
# Use a masked Pinentry dialog for graphical sudo and SSH authentication.
if [[ -n ${WAYLAND_DISPLAY:-}${DISPLAY:-} ]]; then
  export SUDO_ASKPASS="${XDG_CONFIG_HOME:-$HOME/.config}/sway/pinentry-askpass"
  export SSH_ASKPASS="${XDG_CONFIG_HOME:-$HOME/.config}/sway/ssh-askpass"
  export SSH_ASKPASS_REQUIRE="${SSH_ASKPASS_REQUIRE:-force}"

  function sudo() {
    local arg short
    local -i takes_value=0
    for arg in "$@"; do
      if (( takes_value )); then
        takes_value=0
        continue
      fi
      case "$arg" in
        (--askpass|--stdin|--non-interactive|--help|--version|--remove-timestamp)
          command sudo "$@"
          return
          ;;
        (--) break ;;
        (--close-from|--chdir|--chroot|--command-timeout|--group|--host|--login-class|--other-user|--prompt|--role|--type|--user)
          takes_value=1
          ;;
        (--*) ;;
        (-?*)
          short=${arg#-}
          while [[ -n $short ]]; do
            case "${short[1]}" in
              ([ASnK]) command sudo "$@"; return ;;
              ([aCcDghpRrTtUu])
                (( ${#short} == 1 )) && takes_value=1
                break
                ;;
            esac
            short=${short[2,-1]}
          done
          ;;
        ([a-zA-Z_]*=*) ;;
        (*) break ;;
      esac
    done
    if (( $# <= 1 )); then
      case "${1:-}" in
        (''|-h|-k|-V|--reset-timestamp) command sudo "$@"; return ;;
      esac
    fi
    command sudo -A "$@"
  }
fi
