# Runs on the VDS as user earthng (stdin of `ssh vds bash -s`). ACTION, HOST, PORT come from pod.json.
# The private key ~/.ssh/runpod_ed25519 is made here once and never leaves the VDS.
set -euo pipefail
K="$HOME/.ssh/runpod_ed25519"
if [ ! -f "$K" ]; then
  install -d -m 700 "$HOME/.ssh"
  ssh-keygen -q -t ed25519 -N '' -C 'earthng-vds-runpod' -f "$K"
  echo "made a new key on the VDS"
fi
echo "=== VDS public key for RunPod ==="
cat "$K.pub"
[ "$ACTION" = keygen ] && exit 0
if [ "$ACTION" = check ]; then
  echo "carng user: $(id carng 2>&1)"
  echo "--- claude processes (user, command)"; ps -eo user:12,etime,args | grep -i "[c]laude" | cut -c1-140
  echo "--- tmux sessions of earthng"; tmux ls 2>&1
  exit 0
fi
if [ "$ACTION" = addkey ]; then
  # the owner's PC key (public half only) may log in as earthng
  KEY=$(cut -d' ' -f1,2 "$LAB/owner_pc.pub")
  grep -qF "$KEY" "$HOME/.ssh/authorized_keys" || cat "$LAB/owner_pc.pub" >> "$HOME/.ssh/authorized_keys"
  echo "owner key present: $(grep -cF "$KEY" "$HOME/.ssh/authorized_keys")"
  case " $(hostname -I) " in *" 77.216.237.32 "*) echo "77.216.237.32 is this VDS: yes";; *) echo "77.216.237.32 is this VDS: no";; esac
  grep -h -E "^(AllowUsers|PasswordAuthentication|PermitRootLogin|PubkeyAuthentication)" /etc/ssh/sshd_config /etc/ssh/sshd_config.d/*.conf 2>/dev/null
  exit 0
fi
if [ "$ACTION" = ip ]; then
  echo "addresses: $(hostname -I)"; echo "keys earthng accepts: $(grep -c . "$HOME/.ssh/authorized_keys" 2>/dev/null)"
  sed -E 's/^(\S+) (\S{12})\S*(.*)$/\1 \2... \3/' "$HOME/.ssh/authorized_keys" 2>/dev/null
  exit 0
fi
if [ "$ACTION" = carnguser ]; then
  # separate Linux user for CarNG: own home (700), own Claude Code, own RunPod key; needs passwordless sudo
  if ! sudo -n true 2>/dev/null; then echo "NO_SUDO: earthng cannot sudo without a password"; exit 0; fi
  id carng >/dev/null 2>&1 || sudo -n useradd -m -s /bin/bash carng
  sudo -n chmod 700 /home/carng "$HOME"
  sudo -n -u carng -H bash -c '
    set -e
    command -v claude >/dev/null || [ -x "$HOME/.local/bin/claude" ] || curl -fsSL https://claude.ai/install.sh | bash >/dev/null
    grep -q "local/bin" "$HOME/.bashrc" || echo "export PATH=\"\$HOME/.local/bin:\$PATH\"" >> "$HOME/.bashrc"
    install -d -m 700 "$HOME/.ssh"; mkdir -p "$HOME/work"
    [ -f "$HOME/.ssh/runpod_ed25519" ] || ssh-keygen -q -t ed25519 -N "" -C "carng-vds-runpod" -f "$HOME/.ssh/runpod_ed25519"
    echo "claude: $($HOME/.local/bin/claude --version 2>&1 | head -1)"
    echo "=== carng public key for RunPod ==="; cat "$HOME/.ssh/runpod_ed25519.pub"'
  echo "homes: $(stat -c "%n %a %U" /home/carng "$HOME")"
  exit 0
fi
if [ "$ACTION" = claude ]; then
  # Claude Code for the user earthng (official installer, no root); the owner signs in and starts Remote Control himself
  if ! command -v claude >/dev/null && [ ! -x "$HOME/.local/bin/claude" ]; then
    curl -fsSL https://claude.ai/install.sh | bash
  fi
  export PATH="$HOME/.local/bin:$PATH"
  grep -q 'local/bin' "$HOME/.bashrc" 2>/dev/null || echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"
  mkdir -p "$HOME/work"
  echo "claude: $(claude --version 2>&1 | head -1)"
  echo "tmux: $(command -v tmux || echo missing)"; echo "git: $(git --version)"; echo "node: $(node --version 2>/dev/null || echo missing)"
  echo "disk: $(df -h "$HOME" | tail -1)"; echo "ram: $(free -g | awk '/Mem/ {print $2" GB"}')"
  exit 0
fi
if [ "$ACTION" = prep ]; then
  mkdir -p "$HOME/carng/golf"
  python3 "$LAB/carng_prep.py" "https://dl.earthng.com/carng/golf/234ec10c6b13/car.bin" "$HOME/carng/golf/parts.json"
  exit 0
fi

S=(ssh -i "$K" -p "$PORT" -o StrictHostKeyChecking=accept-new -o BatchMode=yes -o ConnectTimeout=20 \
   -o ServerAliveInterval=30 "root@$HOST")
RAW="https://raw.githubusercontent.com/Alezx311/earthng/gpu/qwen-sculta/earthng/gpu_lab/qwen_sculta"
case "$ACTION" in
  run)
    "${S[@]}" "mkdir -p /workspace/logs && cd /workspace && curl -fsSLO '$RAW/{setup.sh,agent.py,task_rim.md}' && rm -f /workspace/logs/exit && nohup bash -c 'bash setup.sh Q4_K_M && /workspace/venv/bin/python agent.py task_rim.md; echo \$? > /workspace/logs/exit' > /workspace/logs/run.log 2>&1 < /dev/null & echo started on \$(hostname)"
    ;;
  peek)
    "${S[@]}" 'nvidia-smi --query-gpu=name,utilization.gpu,memory.used,memory.total --format=csv,noheader; echo "--- timings"; cat /workspace/logs/timings.txt 2>/dev/null; echo "--- exit"; cat /workspace/logs/exit 2>/dev/null; echo "--- run.log"; tail -n 40 /workspace/logs/run.log 2>/dev/null; echo "--- llama.log"; tail -n 8 /workspace/logs/llama.log 2>/dev/null; echo "--- report"; cat /workspace/logs/report.json 2>/dev/null; ls -la /workspace/carng-parts 2>/dev/null'
    ;;
  fetch)
    "${S[@]}" 'cd /workspace && tar -cf - logs carng-parts 2>/dev/null' > /tmp/earthng-pod-back.tar
    echo "fetched $(stat -c %s /tmp/earthng-pod-back.tar) bytes"
    ;;
  transcript)
    "${S[@]}" "python3 - <<'PY'
import json
for i, m in enumerate(json.load(open('/workspace/logs/transcript.json'))):
    fc = m.get('function_call')
    c = m.get('content')
    if isinstance(c, list): c = ' '.join(x.get('text', '') for x in c if isinstance(x, dict))
    c = (c or '').replace(chr(10), ' / ')
    if fc: print(i, 'CALL', repr(fc.get('name')), str(fc.get('arguments'))[:900])
    elif m.get('role') == 'function': print(i, 'RESULT', m.get('name'), c[:700])
    else: print(i, m.get('role'), c[:700])
PY"
    ;;
  png)
    echo "=== PNG BEGIN"; "${S[@]}" 'base64 -w 0 /workspace/carng-parts/rim.png'; echo; echo "=== PNG END"
    ;;
  glb)
    echo "=== GLB BEGIN"; "${S[@]}" 'base64 -w 0 /workspace/carng-parts/rim.glb'; echo; echo "=== GLB END"
    ;;
  batch)
    # tasks are made on the VDS from parts.json, then the pod builds them one by one in the background
    T="$HOME/carng/golf/tasks"
    python3 "$LAB/carng_tasks.py" "$HOME/carng/golf/parts.json" "$T"
    "${S[@]}" 'mkdir -p /workspace/carng/golf' < /dev/null
    tar -C "$HOME/carng/golf" -cf - tasks | "${S[@]}" 'tar -x -C /workspace/carng/golf'
    tar -C "$LAB" -cf - agent.py batch.sh check_part.py | "${S[@]}" 'tar -x -C /workspace'
    timeout 60 "${S[@]}" 'cd /workspace && (setsid nohup bash batch.sh /workspace/carng/golf > /workspace/carng/golf/batch.log 2>&1 < /dev/null &) ; echo batch started' < /dev/null || true
    ;;
  pngs)
    # every finished part's render, base64 between markers (the session cannot download artifacts)
    "${S[@]}" 'for f in /workspace/carng/golf/parts/*/*.png /workspace/carng/golf_body/parts/*/*.png /workspace/carng/golf_retry/parts/*/*.png /workspace/carng/golf_body2/parts/*/*.png /workspace/carng/golf_body3/parts/*/*.png; do [ -f "$f" ] || continue; echo "=== PNG $(basename "$f")"; base64 -w 0 "$f"; echo; done' < /dev/null
    ;;
  body)
    # the body shell task is made on the VDS from the site's model, then built on the pod in its own folder
    B="$HOME/carng/golf_body"
    python3 "$LAB/carng_sections.py" "https://dl.earthng.com/carng/golf/234ec10c6b13/car.bin" "$B" 18
    "${S[@]}" 'mkdir -p /workspace/carng/golf_body' < /dev/null
    tar -C "$B" -cf - tasks | "${S[@]}" 'tar -x -C /workspace/carng/golf_body'
    # own copy of the scripts, so the parts queue that may still run keeps its files
    tar -C "$LAB" -cf - agent.py batch.sh check_part.py | "${S[@]}" 'mkdir -p /workspace/body_lab && tar -x -C /workspace/body_lab'
    timeout 60 "${S[@]}" 'cd /workspace/body_lab && (MAXCALLS=40 setsid nohup bash batch.sh /workspace/carng/golf_body > /workspace/carng/golf_body/batch.log 2>&1 < /dev/null &) ; echo body started' < /dev/null || true
    ;;
  faillogs)
    "${S[@]}" 'for f in /workspace/carng/golf/parts/prop_golf1_stalk_light/agent.log /workspace/carng/golf_body/parts/body_shell/agent.log; do echo "=== $f"; tail -n 25 "$f"; done; echo "=== llama"; grep -i -E "error|exceed|context" /workspace/logs/llama.log | tail -n 10' < /dev/null
    ;;
  retry)
    # run the failed parts again (stalk light and the body shell) in a fresh queue folder each
    for q in golf_retry:prop_golf1_stalk_light:30 golf_body2:body_shell:40; do
      dir=${q%%:*}; rest=${q#*:}; pid=${rest%%:*}; calls=${rest#*:}
      src=$HOME/carng/golf/tasks; [ "$pid" = body_shell ] && src=$HOME/carng/golf_body/tasks
      tmp=$(mktemp -d); mkdir -p "$tmp/tasks"; cp "$src/$pid.md" "$src/$pid.json" "$tmp/tasks/"; echo "$pid" > "$tmp/tasks/order.txt"
      "${S[@]}" "mkdir -p /workspace/carng/$dir" < /dev/null
      tar -C "$tmp" -cf - tasks | "${S[@]}" "tar -x -C /workspace/carng/$dir"
    done
    tar -C "$LAB" -cf - agent.py batch.sh check_part.py | "${S[@]}" 'mkdir -p /workspace/retry_lab && tar -x -C /workspace/retry_lab'
    timeout 60 "${S[@]}" 'cd /workspace/retry_lab && (setsid nohup bash batch.sh /workspace/carng/golf_retry > /workspace/carng/golf_retry/batch.log 2>&1 < /dev/null &) ; (MAXCALLS=40 setsid nohup bash batch.sh /workspace/carng/golf_body2 > /workspace/carng/golf_body2/batch.log 2>&1 < /dev/null &) ; echo retry started' < /dev/null || true
    ;;
  body36)
    # second body try: twice as many sections, more points each, smoothed
    B="$HOME/carng/golf_body3"
    python3 "$LAB/carng_sections.py" "https://dl.earthng.com/carng/golf/234ec10c6b13/car.bin" "$B" 36 24 > /dev/null
    "${S[@]}" 'mkdir -p /workspace/carng/golf_body3' < /dev/null
    tar -C "$B" -cf - tasks | "${S[@]}" 'tar -x -C /workspace/carng/golf_body3'
    tar -C "$LAB" -cf - agent.py batch.sh check_part.py | "${S[@]}" 'mkdir -p /workspace/body3_lab && tar -x -C /workspace/body3_lab'
    timeout 60 "${S[@]}" 'cd /workspace/body3_lab && (MAXCALLS=40 MAX_TOKENS=24576 setsid nohup bash batch.sh /workspace/carng/golf_body3 > /workspace/carng/golf_body3/batch.log 2>&1 < /dev/null &) ; echo body36 started' < /dev/null || true
    ;;
  status)
    "${S[@]}" 'nvidia-smi --query-gpu=utilization.gpu,memory.used --format=csv,noheader; echo "current: $(cat /workspace/carng/golf/current 2>/dev/null)"; cat /workspace/carng/golf/results.jsonl 2>/dev/null; tail -n 5 /workspace/carng/golf/batch.log 2>/dev/null; echo "body: $(cat /workspace/carng/golf_body/current 2>/dev/null)"; cat /workspace/carng/golf_body/results.jsonl 2>/dev/null; for d in golf_retry golf_body2 golf_body3; do echo "$d: $(cat /workspace/carng/$d/current 2>/dev/null)"; cat /workspace/carng/$d/results.jsonl 2>/dev/null; tail -n 2 /workspace/carng/$d/batch.log 2>/dev/null; done'
    ;;
  carngkey)
    # put carng's public key (from /etc/carng-runpod.pub) on the running pod too
    KEY=$(cat /etc/carng-runpod.pub)
    "${S[@]}" "grep -qF '$KEY' ~/.ssh/authorized_keys || echo '$KEY' >> ~/.ssh/authorized_keys; grep -c carng-vds-runpod ~/.ssh/authorized_keys" < /dev/null
    ;;
  *) echo "unknown action $ACTION"; exit 1;;
esac
