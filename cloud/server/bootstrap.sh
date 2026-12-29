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
apt-get install -y -q git build-essential pkg-config curl ca-certificates libexpat1 python3 ufw unattended-upgrades fail2ban htop

id earthng >/dev/null 2>&1 || useradd --create-home --shell /bin/bash earthng
install -d -o earthng -g earthng -m 755 "$BASE" "$BASE/queue"
install -d -o earthng -g earthng -m 700 /home/earthng/.ssh /home/earthng/.earthng
# the key that opens root opens `earthng` too: root for the machine, earthng for the queue and git
if [ -s /root/.ssh/authorized_keys ]; then
  install -o earthng -g earthng -m 600 /root/.ssh/authorized_keys /home/earthng/.ssh/authorized_keys
fi
[ -d "$BASE/repo.git" ] || runuser -u earthng -- git init -q --bare "$BASE/repo.git"

# logind removes a user's semaphores and shared memory when their last login ends (RemoveIPC): an
# SSH visit as `earthng` that closed while a build was starting its process pool killed the build
# (Andorra, 2026-12-09: SemLock._rebuild, FileNotFoundError). Keep them, and keep the user alive.
install -d /etc/systemd/logind.conf.d
printf '[Login]
RemoveIPC=no
' > /etc/systemd/logind.conf.d/earthng.conf
systemctl restart systemd-logind
loginctl enable-linger earthng

# a country build fills the memory in bursts: swap turns a burst into a slow minute, not a killed build
if ! swapon --show | grep -q .; then
  fallocate -l 16G /swapfile && chmod 600 /swapfile && mkswap -q /swapfile && swapon /swapfile
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# SSH by key only, and only when a key is there to come back in with
if [ -s /root/.ssh/authorized_keys ]; then
  printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin prohibit-password\nAllowUsers root earthng\nX11Forwarding no\nAllowAgentForwarding no\n' \
    > /etc/ssh/sshd_config.d/00-earthng.conf
  sshd -t
  systemctl reload ssh 2>/dev/null || systemctl reload sshd
fi
ufw allow OpenSSH >/dev/null
ufw --force enable >/dev/null

# security updates install themselves every day (the package alone does not switch this on everywhere)
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades
# an address that keeps failing SSH is shut out for an hour; keys only, so this just quiets the log and the load
printf '[sshd]\nenabled = true\nmaxretry = 5\nfindtime = 10m\nbantime = 1h\n' > /etc/fail2ban/jail.d/earthng.conf
systemctl enable -q --now fail2ban
systemctl restart fail2ban
# tokens on this machine (cloudflare.env, the hub moderator key) are readable by `earthng` alone
chmod 700 /home/earthng/.earthng
find /home/earthng/.earthng -type f -exec chmod 600 {} +

install -m 644 "$HERE/earthng-queue.service" /etc/systemd/system/earthng-queue.service
install -m 644 "$HERE/earthng-encyclopedia.service" /etc/systemd/system/earthng-encyclopedia.service
install -m 644 "$HERE/earthng-encyclopedia.timer" /etc/systemd/system/earthng-encyclopedia.timer
install -m 755 "$HERE/setup-app.sh" "$BASE/setup-app.sh"
systemctl daemon-reload
systemctl enable -q earthng-queue
systemctl enable -q --now earthng-encyclopedia.timer
echo "server ready: $(nproc) cores, $(free -g | awk '/^Mem:/ {print $2}') GB memory, $(df -BG --output=avail "$BASE" | tail -1 | tr -d ' ') free"
