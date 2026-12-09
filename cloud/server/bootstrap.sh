#!/usr/bin/env bash
# The build server from a bare Debian or Ubuntu. Run as root from the folder this file is in; running
# it again changes nothing that is already there.
#
#   scp -r cloud/server earthng-vds:/root/earthng-server && ssh earthng-vds bash /root/earthng-server/bootstrap.sh
#
# It makes the user `earthng` (the queue and the builds run as it, never as root), the folders under
# /srv/earthng, a bare git repository to deploy into, swap, a firewall that lets only SSH in, SSH by
# key only, and the service that keeps the queue's worker alive. The checkout and its tools are
# setup-app.sh, run as `earthng` after the first deploy.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BASE=/srv/earthng
export DEBIAN_FRONTEND=noninteractive

apt-get update -q
apt-get install -y -q git build-essential pkg-config curl ca-certificates libexpat1 python3 ufw unattended-upgrades htop

id earthng >/dev/null 2>&1 || useradd --create-home --shell /bin/bash earthng
install -d -o earthng -g earthng -m 755 "$BASE" "$BASE/queue"
install -d -o earthng -g earthng -m 700 /home/earthng/.ssh /home/earthng/.earthng
# the key that opens root opens `earthng` too: root for the machine, earthng for the queue and git
if [ -s /root/.ssh/authorized_keys ]; then
  install -o earthng -g earthng -m 600 /root/.ssh/authorized_keys /home/earthng/.ssh/authorized_keys
fi
[ -d "$BASE/repo.git" ] || runuser -u earthng -- git init -q --bare "$BASE/repo.git"

# a country build fills the memory in bursts: swap turns a burst into a slow minute, not a killed build
if ! swapon --show | grep -q .; then
  fallocate -l 16G /swapfile && chmod 600 /swapfile && mkswap -q /swapfile && swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# SSH by key only, and only when a key is there to come back in with
if [ -s /root/.ssh/authorized_keys ]; then
  printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin prohibit-password\n' \
    > /etc/ssh/sshd_config.d/00-earthng.conf
  sshd -t
  systemctl reload ssh 2>/dev/null || systemctl reload sshd
fi
ufw allow OpenSSH >/dev/null
ufw --force enable >/dev/null

install -m 644 "$HERE/earthng-queue.service" /etc/systemd/system/earthng-queue.service
install -m 755 "$HERE/setup-app.sh" "$BASE/setup-app.sh"
systemctl daemon-reload
systemctl enable -q earthng-queue
echo "server ready: $(nproc) cores, $(free -g | awk '/^Mem:/ {print $2}') GB memory, $(df -BG --output=avail "$BASE" | tail -1 | tr -d ' ') free"
