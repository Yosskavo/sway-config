# Created by newuser for 5.9.2

# Tokyo Night interactive shell
HISTFILE="${XDG_STATE_HOME:-$HOME/.local/state}/zsh/history"
HISTSIZE=50000
SAVEHIST=20000
command mkdir -p -m 700 -- "${HISTFILE:h}"
setopt share_history hist_ignore_all_dups hist_ignore_space hist_reduce_blanks
setopt auto_cd interactive_comments

bindkey -e

# Match history using the text already typed before the cursor.
bindkey '^[[A' history-beginning-search-backward
bindkey '^[[B' history-beginning-search-forward
bindkey '^[OA' history-beginning-search-backward
bindkey '^[OB' history-beginning-search-forward
if zmodload -i zsh/terminfo 2>/dev/null; then
  [[ -n ${terminfo[kcuu1]:-} ]] && bindkey "${terminfo[kcuu1]}" history-beginning-search-backward
  [[ -n ${terminfo[kcud1]:-} ]] && bindkey "${terminfo[kcud1]}" history-beginning-search-forward
fi
autoload -Uz compinit add-zsh-hook
local_completion_cache="${XDG_CACHE_HOME:-$HOME/.cache}/zsh"
command mkdir -p -m 700 -- "$local_completion_cache"
compinit -d "$local_completion_cache/zcompdump-$ZSH_VERSION"
unset local_completion_cache
zstyle ':completion:*' menu select
zstyle ':completion:*' list-colors 'di=1;34' 'ln=36' 'ex=32'

if (( $+commands[git] )); then
  autoload -Uz vcs_info
  zstyle ':vcs_info:*' enable git
  zstyle ':vcs_info:git:*' formats '%b'
  zstyle ':vcs_info:git:*' actionformats '%b · %a'
fi

# Use local Git status and the last fetched upstream references.
function _tokyo_git_details() {
  local snapshot line header key ahead=0 behind=0 oid='' actions='' commits=''
  local -i staged=0 unstaged=0 conflicts=0 upstream=0 detached=0
  reply=('' '')
  snapshot=$(command git --no-optional-locks status --porcelain=v2 --branch \
             --untracked-files=normal 2>/dev/null) || return 0

  while IFS= read -r line; do
    case "$line" in
      ('# branch.ab '*) read -r header key ahead behind <<< "$line" ;;
      ('# branch.oid '*) oid=${line#"# branch.oid "} ;;
      ('# branch.upstream '*) upstream=1 ;;
      ('# branch.head (detached)') detached=1 ;;
      ('1 '*|'2 '*)
        [[ $line[3] != '.' ]] && staged=1
        [[ $line[4] != '.' ]] && unstaged=1
        ;;
      ('? '*) unstaged=1 ;;
      ('u '*) conflicts=1 ;;
    esac
  done <<< "$snapshot"

  if (( conflicts )); then
    actions+='  %F{#f7768e}conflicts%f'
  else
    (( unstaged )) && actions+='  %F{#e0af68}stage%f'
    (( staged )) && actions+='  %F{#9ece6a}commit%f'
  fi

  if (( ahead > 0 && behind < 0 )); then
    actions+="  %F{#f7768e}diverged ↑${ahead#+} ↓${behind#-}%f"
  elif (( ahead > 0 )); then
    actions+="  %F{#73daca}push ↑${ahead#+}%f"
  elif (( behind < 0 )); then
    actions+="  %F{#7aa2f7}pull ↓${behind#-}%f"
  elif [[ -n $oid && $oid != '(initial)' ]] && (( ! upstream && ! detached )); then
    actions+='  %F{#a9b1d6}no upstream%f'
  fi
  if [[ $oid == '(initial)' ]]; then
    commits=0
  elif [[ -n $oid ]]; then
    commits=$(command git rev-list --count "$oid" 2>/dev/null) || commits=''
  fi
  reply=("$commits" "$actions")
}

function _tokyo_prompt() {
  local context='' branch='' count=''
  local -a reply=()
  if [[ -n ${SSH_CONNECTION:-} ]]; then
    context='%F{#e0af68}%n@%m%f  '
  fi
  if (( $+commands[git] && $+functions[vcs_info] )); then
    vcs_info
    if [[ -n $vcs_info_msg_0_ ]]; then
      _tokyo_git_details
      [[ -n ${reply[1]} ]] && count="%F{#e0af68}${reply[1]}%f "
      branch="  %F{#bb9af7} %f${count}%F{#bb9af7}${vcs_info_msg_0_//\%/%%}%f${reply[2]}"
    fi
  fi
  PROMPT="%F{#7aa2f7}  %f${context}%F{#c0caf5}%2~%f${branch}"$'\n''%(?.%F{#73daca}.%F{#f7768e})❯%f '
}
add-zsh-hook precmd _tokyo_prompt
_tokyo_prompt
RPROMPT='%(?..%F{#f7768e}exit %?%f)'
PROMPT2='%F{#bb9af7}…%f '

if (( $+commands[lsd] )); then
  # File types use LS_COLORS, while lsd's theme colors the metadata columns.
  : ${LS_COLORS:='di=38;2;122;162;247:ln=38;2;115;218;202:ex=38;2;158;206;106:fi=38;2;192;202;245:or=38;2;247;118;142:mi=38;2;247;118;142:pi=38;2;224;175;104:so=38;2;187;154;247'}
  export LS_COLORS
  alias ls='lsd'
  alias lt='lsd --tree --depth=2'
else
  alias ls='ls --color=auto'
fi
alias ll='ls -lh'
alias la='ls -lha'

if (( $+commands[bat] )); then
  alias b='bat'
fi

# Interactive tools
if (( $+commands[git] )); then
  alias g='git'
  if (( $+commands[lazygit] )); then
    alias lg='lazygit'
  fi
  alias gs='git status --short --branch'
  alias gd='git diff'
  alias gl='git log --oneline --graph --decorate -20'
  alias gst='git status'
  alias gco='git checkout'
  alias gcb='git checkout -b'
  alias gb='git branch'
  alias grv='git remote -v'
  alias gsta='git stash push'
  alias gstp='git stash pop'
fi

if (( $+commands[fd] )); then
  alias ff='fd --type f'
  alias fdir='fd --type d'
fi

if (( $+commands[less] )); then
  : ${PAGER:=less}
  : ${LESS:='-FRX --use-color -DP117.235 -DS234.222 -DN103 -DE211.235'}
  export PAGER LESS
fi

if (( $+commands[jq] )); then
  : ${JQ_COLORS:='38;2;169;177;214:38;2;247;118;142:38;2;158;206;106:38;2;255;158;100:38;2;158;206;106:38;2;169;177;214:38;2;169;177;214:38;2;122;162;247'}
  export JQ_COLORS
  alias j='jq'
  alias json='jq .'
fi

if (( $+commands[fzf] )) && [[ -t 0 && -r /usr/share/fzf/key-bindings.zsh ]]; then
  : ${FZF_DEFAULT_OPTS:='--color=fg:#c0caf5,bg:#1a1b26,hl:#7aa2f7,fg+:#c0caf5,bg+:#292e42,hl+:#bb9af7,info:#e0af68,prompt:#73daca,pointer:#bb9af7,marker:#9ece6a,spinner:#7aa2f7,header:#a9b1d6'}
  export FZF_DEFAULT_OPTS
  if (( $+commands[fd] )); then
    : ${FZF_DEFAULT_COMMAND:='fd --type f --hidden --exclude .git --strip-cwd-prefix'}
    : ${FZF_CTRL_T_COMMAND:='fd --hidden --exclude .git --strip-cwd-prefix'}
    : ${FZF_ALT_C_COMMAND:='fd --type d --hidden --exclude .git --strip-cwd-prefix'}
    export FZF_DEFAULT_COMMAND FZF_CTRL_T_COMMAND FZF_ALT_C_COMMAND
  fi
  if (( $+commands[bat] && $+commands[lsd] )) && [[ -z ${FZF_CTRL_T_OPTS:-} ]]; then
    export FZF_CTRL_T_OPTS="--preview 'if test -d {}; then lsd --color=always --icon=always -- {}; else bat --color=always --paging=never --style=numbers --line-range=:240 -- {}; fi' --preview-window=right,55%,border-left"
  fi
  source /usr/share/fzf/key-bindings.zsh
fi

if (( $+commands[zoxide] )); then
  eval "$(zoxide init zsh)"
fi

# Search text across the current Git project or directory.
function psearch() {
  command python3 "${XDG_CONFIG_HOME:-$HOME/.config}/zsh/project-search.py" "$@"
}
function _tokyo_project_search() {
  zle -I
  psearch
  zle reset-prompt
}
zle -N _tokyo_project_search
bindkey '^[g' _tokyo_project_search

if (( $+commands[fastfetch] )); then
  alias fetch='fastfetch'
  if [[ -t 1 && ${KITTY_WINDOW_ID:-} == 1 && -z ${TOKYO_FASTFETCH_SHOWN:-} ]]; then
    export TOKYO_FASTFETCH_SHOWN=1
    command fastfetch
  fi
fi

# Oh My Zsh-style navigation and command-line shortcuts.
alias ..='cd ..'
alias ...='cd ../..'

function take() {
  if (( $# != 1 )); then
    print -u2 'Usage: take DIRECTORY'
    return 2
  fi
  command mkdir -p -- "$1" && builtin cd -- "$1"
}

function _tokyo_toggle_sudo() {
  if [[ -z $BUFFER ]]; then
    zle up-history || return
  fi
  if [[ $BUFFER == 'sudo '* ]]; then
    BUFFER=${BUFFER#sudo }
    (( CURSOR = CURSOR > 5 ? CURSOR - 5 : 0 ))
  elif [[ -n $BUFFER ]]; then
    BUFFER="sudo $BUFFER"
    (( CURSOR += 5 ))
  fi
  zle redisplay
}
zle -N _tokyo_toggle_sudo
bindkey '^[^[' _tokyo_toggle_sudo

# Arch's optional Zsh plugins. Highlighting follows other ZLE widgets.
if [[ -r /usr/share/zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh ]]; then
  ZSH_AUTOSUGGEST_HIGHLIGHT_STYLE='fg=#737aa2'
  source /usr/share/zsh/plugins/zsh-autosuggestions/zsh-autosuggestions.zsh
fi
if [[ -r /usr/share/zsh/plugins/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh ]]; then
  source /usr/share/zsh/plugins/zsh-syntax-highlighting/zsh-syntax-highlighting.zsh
  ZSH_HIGHLIGHT_STYLES[unknown-token]='fg=#f7768e,bold'
  ZSH_HIGHLIGHT_STYLES[command]='fg=#73daca'
  ZSH_HIGHLIGHT_STYLES[builtin]='fg=#7dcfff'
  ZSH_HIGHLIGHT_STYLES[alias]='fg=#bb9af7'
  ZSH_HIGHLIGHT_STYLES[single-quoted-argument]='fg=#9ece6a'
  ZSH_HIGHLIGHT_STYLES[double-quoted-argument]='fg=#9ece6a'
fi

if [[ -t 0 ]]; then
  export GPG_TTY="$(tty)"
fi

if [[ -r "${XDG_CONFIG_HOME:-$HOME/.config}/sway/zsh-auth.zsh" ]]; then
  source "${XDG_CONFIG_HOME:-$HOME/.config}/sway/zsh-auth.zsh"
fi
