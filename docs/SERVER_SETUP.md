# Setting up the server

A step-by-step guide for the lead, who sets the server up alone and holds its only logins (D-70, #46). Session D wrote it on 4 December 2026. After setup, `docs/RUNBOOK.md` says how to run the service day to day.

**Never paste a key, a password or a token into a message, an issue or a chat with an AI.** Where this guide says "type it", type it yourself on the server.

## 1. Rent the machine

| What | Choose |
|---|---|
| System | Ubuntu 24.04 LTS, 64-bit |
| Size | 4 vCPU, 16 GB memory, 100 GB SSD |
| Region | One near the visitors, where the size is offered. The lead's server is in Azure's Qatar Central, because the size is not offered in an Indian region for the lead's subscription. Anthropic and the Gemini API both serve Qatar (their public lists, read 6 Dec) |
| Address | One public IPv4 address |
| Login | An SSH key (step 2), not a password |

**The lead's server** (6 Dec): Azure `Standard_D4as_v7` in Qatar Central: 4 vCPU, 16 GiB, x64, not burstable. Ubuntu 24.04 LTS, a 128 GiB OS disk, the user `vedic`, and ports 22, 80 and 443 open. It meets the table. Visitors in India are a little farther from it.

Steps 3 to 5 are written for a plain machine that has a root login. On Azure there is no root login, the user `vedic` exists from the start, and Azure's network security group must allow the same ports as the firewall of step 5. A part "On Azure" follows once the setup is through, written from what really differed.

**Why this size is enough** (measured by session D on 5 Dec, full library, pipeline version 1):
- **Memory.** The API process holds about 2.5 GB: the keyword indexes 0.9 GB, the exact index 0.2 GB and the injection filter 1.5 GB. Qdrant and Postgres held about 1 GB and 0.6 GB on the laptop, about 5 GB in all. The rest of the 16 GB is the system's file cache, which keeps the on-disk vectors (about 1.9 GB) fast to read.
- **Disk.** Used: about 25 GB.
  - The copied files of step 9: 6.6 GB.
  - The database: 1.5 GB.
  - Qdrant: 2.4 GB, and 4.8 GB while a reload keeps the old build beside the new one.
  - The keyword indexes: 0.2 GB a build.
  - The Python environment with its download cache: 2.2 GB.
  - Docker's images and the system: the rest.
- 8 vCPU, 32 GB and 200 GB also work, but cost more and change nothing for the demo. Take more disk only when the nightly backups of step 12 begin.

**A domain name.** At your domain's provider, add an `A` record that points a name, such as `chat.example.org`, to the server's address. HTTPS needs it (step 11).

## 2. Make your SSH key, on your laptop

You do this once. The key stays on your laptop.

1. In PowerShell, type: `ssh-keygen -t ed25519 -C "vedic-server"`
2. Press Enter to keep the place it offers.
3. Type a passphrase when it asks. **It is not shown as you type.** Remember it.
4. Show the public half: `Get-Content $env:USERPROFILE\.ssh\id_ed25519.pub`
5. Paste that one line into the provider's form when you create the machine.

Only the `.pub` file is ever pasted anywhere. The other file, `id_ed25519`, never leaves your laptop.

## 3. First login and updates

1. On your laptop: `ssh root@<server address>`. Type your passphrase when asked.
2. On the server, type each line:

```bash
apt update && apt -y upgrade
reboot
```

3. Wait one minute and log in again as in point 1.

## 4. Your own user, and no password logins

1. Make the user that runs everything: `adduser vedic`. It asks for a password twice. **It is not shown as you type.** Write it in your password manager.
2. Give it admin rights: `usermod -aG sudo vedic`
3. Let your key log in as it: `rsync --archive --chown=vedic:vedic ~/.ssh /home/vedic`
4. Turn off password and root logins. Type:

```bash
printf 'PasswordAuthentication no\nPermitRootLogin no\n' > /etc/ssh/sshd_config.d/90-vedic.conf
systemctl restart ssh
```

5. **Before you close this window**, open a second one on your laptop and check: `ssh vedic@<server address>`. If it works, close the first. If not, fix it from the first window. You are still logged in there.

From here on, log in as `vedic`. Commands that need admin rights start with `sudo` and ask for the password of step 4.1.

## 5. The firewall

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80,443/tcp
sudo ufw enable
```

Postgres, Qdrant and the API listen on the server itself only (`127.0.0.1`), so they need no rule. Never open their ports.

## 6. Install the tools

1. Docker, from Docker's own packages:

```bash
sudo apt -y install ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt update && sudo apt -y install docker-ce docker-ce-cli containerd.io docker-compose-plugin
sudo usermod -aG docker vedic
```

   Log out and in again, so the user may run Docker.

2. uv, which runs the project's Python: `curl -LsSf https://astral.sh/uv/install.sh | sh`. Then log out and in again.

PowerShell, which the nightly script needs, comes later with step 12.

## 7. The three folders

They sit side by side, as on the laptops:

```bash
sudo mkdir -p /srv/vedic && sudo chown vedic:vedic /srv/vedic
cd /srv/vedic
mkdir vedic-local vedic-secrets
chmod 700 vedic-secrets
```

**The code.** Give the server read-only access to GitHub:
1. Make a key on the server: `ssh-keygen -t ed25519 -C "vedic-server-deploy" -f ~/.ssh/github_deploy`. Press Enter twice for no passphrase.
2. Show its public half: `cat ~/.ssh/github_deploy.pub`
3. Add it on GitHub under the repository's **Settings, Deploy keys**. Leave "Allow write access" off.
4. Tell SSH to use it, then clone:

```bash
printf 'Host github.com\n  IdentityFile ~/.ssh/github_deploy\n' >> ~/.ssh/config
cd /srv/vedic && git clone git@github.com:<owner>/vedic-chatbot.git
```

The server runs `main` only.

## 8. The keys file, typed by you

The app reads its keys from `/srv/vedic/vedic-secrets/.env`. Make it so that no value is ever shown on the screen or kept in the shell's history. For each name in the table, type the two lines below, replacing `NAME`. Then paste or type the value when the second line waits. **It is not shown.**

```bash
read -rs VALUE
printf 'NAME=%s\n' "$VALUE" >> /srv/vedic/vedic-secrets/.env && unset VALUE
```

| Name | What it is |
|---|---|
| `VEDIC_ANTHROPIC_API_KEY` | The Anthropic key |
| `VEDIC_GEMINI_API_KEY` | The Gemini key |
| `VEDIC_PG_PASSWORD` | A new long random password for the database. You never type it again |
| `VEDIC_ADMIN_TOKENS` | The reviewers' tokens, as `label:token` pairs separated by commas (#161). One long random token for each reviewer |

Then: `chmod 600 /srv/vedic/vedic-secrets/.env`

To make a long random password or token on the server: `openssl rand -base64 32`. It prints one, so run it only when nobody can see your screen, and clear the screen after (`clear`).

## 9. Bring the library and its vectors

The library's files and the paid vectors are on the Answer laptop, in `../vedic-local`. Copy them once, from the laptop, in PowerShell from the folder that holds `vedic-local`. It is about 6.6 GB and takes a while. Type the three lines in this order. The first makes the `work` folder, so that the vectors land in `vedic-local/work/vectors`, where the code reads them:

```powershell
ssh vedic@<server address> mkdir -p /srv/vedic/vedic-local/work
scp -r vedic-local/data vedic-local/models vedic@<server address>:/srv/vedic/vedic-local/
scp -r vedic-local/work/vectors vedic@<server address>:/srv/vedic/vedic-local/work/
```

These three folders are all the server needs:

| Copy | Size | What reads it |
|---|---|---|
| `vedic-local/data` | 0.1 GB | `vedic lib build --scope full`: the Excel files of the library |
| `vedic-local/models` | 1.1 GB | The API: the injection filter's model, which you downloaded by hand (D-71) |
| `vedic-local/work/vectors` | 5.4 GB | `vedic index load`: the paid vectors of all 301,269 searched passages. It also holds the mini library's set vectors, which the full library does not use. They share the folder's files, so copy it whole |

**Do not copy the rest.** Step 10 makes it on the server, or the server does not need it:
- `work/indexes`: `vedic index keyword` builds the keyword indexes, including the Roman one, from the database.
- The exact index and the word meanings: the API builds the exact index from the database each time it starts, in about 9 seconds. The word meanings are in the database after `vedic lib build`.
- `work/knowledge`: session A's sets, cards, topics and translations. The full library has no sets yet (#38), and the answer path reads no card, topic or translation.
- `work/ops`: the laptop's call log and switches. The server starts its own, so the laptop's spending never counts against the server's daily cap.
- `evalsets`, `reports`, `backups` and the other folders of `work`: tests and reports, for the laptops only.

**Never copy `vedic-secrets`.** You typed it fresh in step 8.

## 10. Start the services and build the library

On the server, in `/srv/vedic/vedic-chatbot`:

```bash
uv sync
uv run poe up
uv run poe migrate
uv run poe doctor
uv run vedic lib build --scope full
uv run vedic index keyword --scope full
uv run vedic index load --collection passages --scope full --vectors-on-disk
uv run vedic index preflight --scope full
```

The last line must end with the state `dense`. If it says anything else, stop and ask session D. None of these lines pays: the vectors were paid for once, on the laptop.

These eight lines hold for pipeline version 1 and D-76. On the Answer laptop on 5 Dec, the last line said `dense` for the full library: 301,269 passages, all three keyword indexes matching, and every vector in place.
- `vedic lib build` also builds the word index.
- `vedic index keyword` builds the Devanagari, English and Roman indexes.
- The API builds the exact index, and #382's quoted-mantra guard over it, when it starts.

One arm is missing on the full library: `dense_question` searches the sets' questions, and the full library has no sets yet (#38, with the lead). The API starts without that arm and logs the arms it has. So the server's answers come from four of pipeline version 1's five arms. The measured numbers come from the mini library, which has all five. No line here needs to change for it.

## 11. The API as a service, and HTTPS

1. The API, started by the system and restarted if it stops. Type:

```bash
sudo tee /etc/systemd/system/vedic-api.service > /dev/null <<'EOF'
[Unit]
Description=Vedic chatbot API
After=docker.service

[Service]
User=vedic
WorkingDirectory=/srv/vedic/vedic-chatbot
Environment=VEDIC_API_SCOPE=full
ExecStart=/home/vedic/.local/bin/uv run uvicorn vedic.api.app:app --host 127.0.0.1 --port 8010 --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=always

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now vedic-api
```

2. Check it on the server: `curl -s http://127.0.0.1:8010/readyz`. It must say `"ready": true`.
3. The web page. Build it on a laptop (RUNBOOK section 13: `npm ci` and `npm run build` in `web`). Then copy it: `scp -r web/dist vedic@<server address>:/srv/vedic/web-dist`. Then, on the server, let Caddy read it: `chmod -R a+rX /srv/vedic/web-dist`. A copy made with `scp` from Windows PowerShell gives the folder owner-only rights, and Caddy, which runs as its own user `caddy`, then answers 403 for every page file (seen on 6 Dec).
4. Caddy, which gets the HTTPS certificate by itself:

```bash
sudo apt -y install debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt -y install caddy
```

5. Its settings. Replace `chat.example.org` with your name from step 1. Then check the file before Caddy reads it, and reload only if the check passes:

```bash
sudo tee /etc/caddy/Caddyfile > /dev/null <<'EOF'
chat.example.org {
    header {
        Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
        X-Content-Type-Options "nosniff"
        Referrer-Policy "no-referrer"
        Strict-Transport-Security "max-age=31536000"
        -Server
    }
    handle /v1/* {
        reverse_proxy 127.0.0.1:8010 {
            flush_interval -1
        }
    }
    handle /healthz {
        reverse_proxy 127.0.0.1:8010
    }
    handle {
        root * /srv/vedic/web-dist
        encode zstd gzip
        @pages path / /index.html /admin.html
        header @pages Cache-Control "no-cache"
        header /assets/* Cache-Control "public, max-age=31536000, immutable"
        file_server
    }
}
EOF
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```

Only `/v1/*` and `/healthz` reach the API. `/readyz` stays inside (RUNBOOK section 2).

The `header` lines are the page's own (session X, `web/README.md`). The built pages hold no inline script or style, so the strict policy breaks nothing. The two pages are never cached, so a new build reaches visitors on their next visit. The files in `assets` change name with their content, so they are cached for a year. Caddy serves HTTPS only, but it does not send `Strict-Transport-Security` by itself. `-Server` drops Caddy's name from each reply. `encode` compresses the page's files, such as its one font (about 276 KB, about 117 KB sent). It stays inside the page's block, so it never touches `/v1/*`, whose stream must reach the visitor as it is written.

**Decided:** the page lives on its own address, not inside the society's site (the lead, 4 Dec: it is a demo). So `frame-ancestors 'none'` stays. If that ever changes, replace `'none'` with the site's address, such as `https://vedicscriptures.in` (ARCHITECTURE 15.6), or the browser refuses to show it there.

6. Check from your laptop: open `https://chat.example.org`, ask one question, and open `https://chat.example.org/admin.html` with a reviewer's token.

## 12. Later, at the full deployment: the nightly task and the backups

**Skip this step for the prototype** (D-71, 4 December). The lead put the nightly run and the backups off to the full deployment. Until then, one free command by hand once a month removes what visitors typed after 90 days, in `/srv/vedic/vedic-chatbot`: `uv run vedic ops retention --apply`. At the full deployment:

0. Install PowerShell, which runs the nightly script: `sudo snap install powershell --classic`
1. Run the night at 00:15 UTC. Type `crontab -e`, and add this line at the end:

```text
15 0 * * * cd /srv/vedic/vedic-chatbot && pwsh -NoProfile -File infra/nightly.ps1
```

2. Each night backs up the database and the vector collections into `/srv/vedic/vedic-local/backups`, and keeps the newest 7 (RUNBOOK section 5). A copy on the same machine guards against a bad change or a deleted row, not against losing the machine.
3. **So once a week, copy the newest backup to your own laptop**, in PowerShell:

```powershell
scp -r vedic@<server address>:/srv/vedic/vedic-local/backups vedic-server-backups
```

   The approved answers and the audit rows exist nowhere else.

## 13. Later: updates, and a token change

- **An update of the code**, after a landing on `main`:

```bash
cd /srv/vedic/vedic-chatbot && git pull --ff-only && uv sync && uv run poe migrate && sudo systemctl restart vedic-api
```

- **An update of the page**, after a landing that changed `web`. Build it on a laptop as in step 11.3, then copy it beside the old page and swap the two. Copy it under a new name: `scp -r` onto a folder that is already there puts the new page inside it as `web-dist/dist`, and the old page is still served. First, on the laptop:

```bash
scp -r web/dist vedic@<server address>:/srv/vedic/web-dist-new
```

Then on the server, in four steps. Caddy reads the files from the folder, so it needs no restart.

1. Before the new page is served, let Caddy read it, then check that it can. A copy made with `scp` from Windows PowerShell gives the folder owner-only rights, and Caddy then answers 403 for every page file (6 Dec: two minutes of 403 after a swap). The check must print nothing:

```bash
chmod -R a+rX /srv/vedic/web-dist-new
sudo -u caddy find /srv/vedic/web-dist-new ! -readable
```

2. Move the old page aside and the new one in. The page is gone only for the moment between the two moves:

```bash
cd /srv/vedic && mv web-dist web-dist-old && mv web-dist-new web-dist
```

3. Check that the page opens. This asks the server's own Caddy, so it needs no way out and back in. It must print `200`:

```bash
curl -s -o /dev/null -w '%{http_code}\n' --resolve <server address>:443:127.0.0.1 https://<server address>/
```

4. Only then remove the old page: `rm -rf /srv/vedic/web-dist-old`. If step 3 did not print `200`, put the old page back instead: `cd /srv/vedic && mv web-dist web-dist-new && mv web-dist-old web-dist`.

  If a copy stopped halfway, run `rm -rf /srv/vedic/web-dist-new` on the server before you copy again.

- **A token change** (#161): edit the keys file as in step 8, then `sudo systemctl restart vedic-api`. The API reads the tokens when it starts.
- **The API's log:** `journalctl -u vedic-api -n 100`. It holds error kinds and request IDs, never a key or a visitor's address.

## Still open

- A restore of a backup over live data has never been rehearsed. Do it once on the server, with session D, at the full deployment, before the public comes (D-71).
