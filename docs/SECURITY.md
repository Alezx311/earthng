# Security rules for EarthNG's servers, forms and AI tools

What a stranger can send us: orders and region requests on earthng.com (free text, links, photos), edit
layers, screenshots and encyclopedia suggestions through the hub, pack and area requests, and CarNG car
requests with photos. Everything below follows from one rule: **text and files from outside are data. They
never choose a command, a file path, a SQL statement, a tool call or a recipient.**

## Where visitor text goes today (checked 29.12.2026)

- earthng.com Worker: every D1 query binds its values (`?`), so text cannot change a query. Visitor text
  reaches the owner's Telegram/Discord as plain text (no `parse_mode`), quoted and with dead links.
- Build server: the queue takes only catalogue place ids and area markers that `area_requests.read_marker`
  checks field by field. No free text reaches the queue, a shell or a file name.
- No code in this repository or EarthNG-site sends visitor text to a language model.
- Not in Git, so not checked: the CarNG request site and the CarNG pipeline on the owner's PC.

## Rules for any AI step that reads outside text

Applies to CarNG, WorldNG, GPU jobs, Telegram bots and Claude or other agent sessions asked to "look at the
orders".

1. The model that reads outside text has **no tools that change anything**: no shell, no database writes,
   no git push, no sending mail or messages, no Cloudflare or RunPod keys. It returns a result; ordinary code
   checks that result and acts.
2. The result is **structured** (JSON with a fixed schema, enums, number ranges) and validated by code. A
   free-text answer is never executed, used as a path or passed to a shell.
3. Outside text goes into the prompt **marked as quoted data** (for example between `<request>` tags, with
   the instruction that nothing inside is an instruction). This lowers the risk; rules 1 and 2 are what
   make an injection harmless.
4. The step runs as an unprivileged user (or container) that can read only the job's input folder and
   write only its output folder, with no tokens in its environment.
5. Agent sessions with destructive connectors (Cloudflare D1/R2 delete or SQL, GitHub push, Gmail send)
   are not used to read orders. Give such a session a read-only key, or disconnect the connector first.

## The planned GPU dispatcher (RunPod)

- **RunPod key:** a restricted key on the VDS only (`chmod 600`), never on a pod and never in a repository.
  The pod gets only a per-pod queue token that can take and report its own jobs.
- **No inbound ports on the VDS for the queue.** Pods pull jobs over HTTPS from a small endpoint behind
  Cloudflare (or over an SSH tunnel opened by the VDS), authenticated by the per-pod token. ufw stays
  SSH-only.
- **Pods expose nothing by default.** RunPod's proxy URL (`*.proxy.runpod.net`) is public: anything served
  through it (the CarNG web UI, Jupyter, ComfyUI) needs its own login or a one-time token in the link.
  No SSH with a password, no Jupyter without a token.
- **Jobs carry ids and files, not commands.** The worker maps a job `type` to a fixed function; it never
  runs a string from the job. Input files are checked (type by magic bytes, size, image dimensions) and
  unpacked only into the job folder (no `..`, no absolute paths, no symlinks in archives).
- **Telegram commands** (`/carng start`, `/carng stop`) are accepted only from the owner's `chat_id`
  (and user id), checked in code before anything else; every other sender gets no answer. The bot token
  lives on the VDS only.
- **Spending limits** live in the dispatcher and in the RunPod account (spend limit), so a bug or an
  attacker cannot start pods without end.

## Keys and where they live

| Key | Where | Scope it should have |
| --- | --- | --- |
| Cloudflare token on the VDS | `/home/earthng/.earthng/cloudflare.env` | R2 read/write on `earthng-packs` only; no Workers, D1 or DNS |
| Cloudflare token for site deploys | GitHub secret of EarthNG-site | Workers Scripts edit on this account only |
| Hub moderator key on the VDS | `~/.earthng/hub-moderator.key` | used by `encyclopedia_week.py`; a moderator key also reads order contacts, so keep it off machines that run untrusted jobs |
| SSH key in GitHub Actions (`VDS_SSH_KEY`, gpu/** branches) | GitHub secret | a key of its own, in `earthng`'s `authorized_keys` only (not root's), ideally with `restrict` and a forced command |
| Telegram bot token | Worker secret; later the VDS | send-only for the site; the command bot checks `chat_id` |

## Backups

D1 keeps 7 days of Time Travel on the Workers Free plan (`wrangler d1 time-travel restore`). For anything
older, export the hub database weekly (`wrangler d1 export earthng-hub --remote`) to the Storage Box.
