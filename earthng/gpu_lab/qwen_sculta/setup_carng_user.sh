#!/usr/bin/env bash
# Run once as root on the VDS. Makes the user carng (own closed home), installs Claude Code for it and
# a separate SSH key for RunPod pods. Signing in to Claude and starting Remote Control stay with the owner.
set -euo pipefail
id carng >/dev/null 2>&1 || useradd -m -s /bin/bash carng
usermod -s /bin/bash -d /home/carng carng
install -d -o carng -g carng -m 700 /home/carng
command -v tmux >/dev/null || { apt-get update -qq && apt-get install -y -qq tmux; }
su - carng -c '
set -e
[ -x "$HOME/.local/bin/claude" ] || curl -fsSL https://claude.ai/install.sh | bash
grep -qs "local/bin" "$HOME/.bashrc" || echo "export PATH=\"\$HOME/.local/bin:\$PATH\"" >> "$HOME/.bashrc"
install -d -m 700 "$HOME/.ssh"; mkdir -p "$HOME/work"
[ -f "$HOME/.ssh/runpod_ed25519" ] || ssh-keygen -q -t ed25519 -N "" -C carng-vds-runpod -f "$HOME/.ssh/runpod_ed25519"
echo "claude: $("$HOME/.local/bin/claude" --version | head -1)"
'
# the public half only, readable by others so it can be put on pods
install -m 644 /home/carng/.ssh/runpod_ed25519.pub /etc/carng-runpod.pub
echo "=== carng public key for RunPod (Settings > SSH Public Keys) ==="
cat /etc/carng-runpod.pub
echo "Done. Next: ssh -t root@THIS_VDS \"su - carng -c 'tmux new -A -s carng'\", then: cd ~/work && claude remote-control"
