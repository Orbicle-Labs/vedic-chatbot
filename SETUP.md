# Setup

Everything needed to go from the starter kit to two working laptops, each running two Claude Code sessions as tabs in one folder. The lead does parts 1, 3, 8 and 9. Both developers do parts 2, 4, 5, 6 and 7.

Commands are for Windows PowerShell. Time: about 90 minutes for the lead, about 45 minutes for the second developer.

## What you end up with

| Laptop | Developer | Tabs in one VS Code window | Branch |
|---|---|---|---|
| Data | Second developer | `A` Library and knowledge, `B` Search | `data` |
| Answer | Lead | `C` Answer, `D` Quality and platform, and `Brain`, the lead's own tab | `answer` |

```text
C:\vedic\
  vedic-chatbot\        the one checkout. Every tab on this laptop works here
  vedic-local\          data and derived files. Never in Git
    data\               the 155 Excel files
    work\               vectors, keyword indexes, batch results
    evalsets\           question sets from scholars and visitors
    reports\            test reports that contain text
  vedic-secrets\
    .env                keys. Never in Git. Claude Code is blocked from this folder
```

Each laptop has one folder and one branch. The two sessions are tabs in the same window and can message each other. They share every file, so each session edits only its own paths and saves only its own files, and the Git hooks check that on every commit. `docs/WORKFLOW.md` explains the whole model.

Do not put `C:\vedic` inside OneDrive, Dropbox or Google Drive, and avoid a path with spaces. In the C2 benchmark, OneDrive tried to upload the models and locked files while Git was writing them.

## Part 1. Accounts and keys (lead, once)

1. **GitHub.** You will create one private repo named `vedic-chatbot` in part 3.
2. **Claude.** Each developer signs in to Claude Code with their own Claude subscription. Two sessions will run at the same time for most of the day on each subscription. Check each plan's usage limits before the first full day.
3. **Anthropic Console.** If your Console has workspaces, make one for this project and set a spend limit on it. Create one key per laptop and one for the server, with names such as `vedic-data-laptop`. A leaked key can then be switched off alone. Both sessions on a laptop use that laptop's key.
4. **Google AI Studio.** Create one API key with billing switched on. The free tier's limits are too low for bulk embedding.
5. **Server.** Order one machine in an India region: 8 CPUs, 32 GB of memory, 200 GB of SSD, Ubuntu. It is needed by Thursday 26 November. Part 9 sets it up.
6. **Later, in Phase 2:** a Hugging Face account that has accepted the licence of Llama Prompt Guard 2, and its token.

Send each key to its owner privately. Never post a key in a group.

## Part 2. Tools on both laptops

```powershell
winget install --id Git.Git -e
winget install --id GitHub.cli -e
winget install --id astral-sh.uv -e
winget install --id Docker.DockerDesktop -e
winget install --id Microsoft.VisualStudioCode -e
```

- Use a normal PowerShell window for everything in this file, not one opened with "Run as administrator".
- Close and reopen PowerShell after the installs.
- You do not need to install Python. `uv` downloads Python 3.13 for this project.
- In VS Code, install the Claude Code extension and sign in with your Claude subscription. **The extension must be version 2.1.295 or later.** The Extensions view shows the number. Older versions cannot send messages between sessions on Windows, cannot rename a tab, or do not stop a command when the budget gate cannot run.
- Start Docker Desktop and leave it running.
- Node is needed only on the laptop that builds the web page: `winget install --id OpenJS.NodeJS.LTS -e`.

Three Git settings that save trouble on Windows:

```powershell
git config --global core.autocrlf false
git config --global core.longpaths true
git config --global init.defaultBranch main
```

## Part 3. Create the repo (lead, once, on the Answer laptop)

Do this part before part 5. Part 5 turns the Git hooks on, and from then on they refuse every commit on `main`, which is what we want.

1. Unpack the starter kit into `C:\vedic`. The zip holds one folder, already named `vedic-chatbot`. Do not rename it.

```powershell
Expand-Archive -Path "$HOME\Downloads\vedic-chatbot-starter-v4.1.zip" -DestinationPath C:\vedic
dir C:\vedic\vedic-chatbot\CLAUDE.md
cd C:\vedic\vedic-chatbot
```

The second command must find the file. If you unpack with the mouse instead, Windows puts the folder inside another folder named after the zip. Move the inner `vedic-chatbot` folder to `C:\vedic` and delete the outer one.

2. Check that the kit works on your laptop before you publish it.

```powershell
git init -b main
uv sync
uv run poe check
```

It should end with 51 tests passed and "Repo guard passed".

3. Make the first commit. Files are added by name on purpose. This is the only commit ever made directly on `main`.

```powershell
git add CLAUDE.md README.md SETUP.md pyproject.toml uv.lock .python-version alembic.ini
git add .gitignore .gitattributes .editorconfig .env.example
git add .claude .github config docs evals infra legacy migrations prompts scripts src tests web
git add --chmod=+x .githooks/pre-commit .githooks/commit-msg .githooks/pre-push
git status
git commit -m "Starter kit"
```

`git status` should show nothing left over.

4. Create the private repo and push. This is the only push ever made to `main`.

```powershell
gh auth login
gh repo create vedic-chatbot --private --source . --remote origin --push
gh repo view --json visibility
```

The last command must print `PRIVATE`. To create the repo under an organisation, write `ORG-NAME/vedic-chatbot` in place of `vedic-chatbot`.

5. Set how pull requests merge, and create the labels the workflow uses.

```powershell
gh repo edit --enable-merge-commit --enable-squash-merge=false --enable-rebase-merge=false --delete-branch-on-merge=false
gh label create migration --description "Holds the migration turn"
gh label create deps --description "Holds the dependency turn"
gh label create contracts --description "Holds the contracts turn"
gh label create shared --description "Needs the other developer's approval"
gh label create to-a --description "For session A"
gh label create to-b --description "For session B"
gh label create to-c --description "For session C"
gh label create to-d --description "For session D"
gh label create to-x --description "For session X"
gh label create to-l --description "For the lead: parked matters and guard files"
```

The first command matters. Each laptop keeps one branch until the demo, so a pull request is always merged with a merge commit and its branch is never deleted. If the command is refused, set the same on GitHub under Settings, General, Pull Requests: allow merge commits only, and leave "Automatically delete head branches" off.

6. On GitHub:
   - **Collaborator:** Settings, Collaborators, add the second developer. They must accept the invitation.
   - **Protect `main`:** Settings, Branches. Require a pull request and the `check` status before merging. Do not require an approval, because with two people that would stall every merge. If your GitHub plan does not offer this for private repos, nothing is lost: the Git hooks on both laptops already refuse commits and pushes to `main`.

7. Continue with part 4 on your own laptop.

## Part 4. Both laptops: the folder

1. Folders and clone. The second developer accepts the GitHub invitation first.

```powershell
mkdir C:\vedic\vedic-local\data, C:\vedic\vedic-local\work, C:\vedic\vedic-local\evalsets, C:\vedic\vedic-local\reports, C:\vedic\vedic-secrets
cd C:\vedic
gh auth login
gh repo clone LEAD-USER-NAME/vedic-chatbot
```

The lead already has the repo folder from part 3 and only makes the other folders.

2. Data. Copy the 155 Excel files into `C:\vedic\vedic-local\data` on both laptops, keeping the `samhitas` and `bhashyas` folders. They are the same files as `c2\local\data`. The Data laptop builds the library from them. The Answer laptop builds its own mini library from them, because library data never travels through Git.

3. Keys. Do this step yourself. Claude Code is blocked from this folder.

```powershell
copy C:\vedic\vedic-chatbot\.env.example C:\vedic\vedic-secrets\.env
notepad C:\vedic\vedic-secrets\.env
```

Fill in three lines and save:
   - `VEDIC_ANTHROPIC_API_KEY=` this laptop's key from the lead
   - `VEDIC_GEMINI_API_KEY=` the Google key
   - `VEDIC_PG_PASSWORD=` any password you invent, with letters and digits only. It protects only your local database

4. Install, start the services, check.

```powershell
cd C:\vedic\vedic-chatbot
uv sync
uv run poe up
uv run poe migrate
uv run poe check
```

5. Make sure Claude Code will not bill your coding to the API credit.

```powershell
echo $env:ANTHROPIC_API_KEY
[Environment]::GetEnvironmentVariable("ANTHROPIC_API_KEY", "User")
```

Both must print nothing. `doctor` checks the first one for you.

## Part 5. Name the laptop

Run this once, in the folder.

```powershell
uv run poe laptop data        # on the Data laptop
uv run poe laptop answer      # on the Answer laptop
uv run poe doctor
uv run poe status
```

`laptop` does three things. It stores the laptop's name in this clone. It creates the branch with that name from `main` and moves the folder onto it. It turns on the three Git hooks in `.githooks`.

| Hook | What it refuses |
|---|---|
| `pre-commit` | A commit on `main`, or on any branch other than the laptop's. A file in the commit that fails the format check, the lint or the repo guard |
| `commit-msg` | A message that does not start with a session letter. A session that does not run on this laptop. A commit that holds another session's files |
| `pre-push` | A push to `main` |

`doctor` should end with no failures, and should say that the laptop is on its own branch and that the Git hooks are on. `status` shows whose changes are waiting. Use it whenever you are unsure where things stand.

The folder stays on this branch until the demo. Nobody switches branches, and no second folder is ever created.

Session X, for the extra packages, needs no setup of its own. It is one more tab in the same folder on the Answer laptop, beside `C`, `D` and `Brain`. A third developer who takes X follows this file on their own laptop and runs `uv run poe laptop extra`.

## Part 6. Claude Code: one window, one tab per session

1. Open the folder `C:\vedic\vedic-chatbot` in VS Code: File, Open Folder. Open this folder itself, not `C:\vedic`, because Claude Code takes its rules and settings from the folder you open. One window is enough.
2. Open the first Claude Code tab: Command Palette, "Claude Code: Open in New Tab". The first time, it asks whether you trust the folder and lists what the repo's settings would allow, including the extra folder `..\vedic-local`. Accept it. The deny rules work even before you accept. The allow rules and the data folder work only after.
3. Open the second tab the same way. Drag one beside the other if you want to see both.
4. Name each tab with its session letter. In the tab's own prompt box, type `/rename A`, and in the other `/rename B`. On the Answer laptop the names are `C` and `D`, and a third tab named `Brain` is the lead's own tab. This is the name the other tabs use to reach it. If your panel does not offer `/rename`, use the Command Palette: "Claude Code: Rename Session Tab". Do this for every new conversation, after you close the old one.
5. Choose the permission mode at the bottom of the prompt box: Auto, the same in every tab. Never use the mode that skips permissions. Auto mode cannot be set from the repo's settings. Each developer picks it in each tab, or sets it once as the default in their own `~/.claude/settings.json`.
6. Check that the two tabs can reach each other. In tab `A`, type: `List the sessions you can message, and tell me your own name.` It should call itself `A` and show `B`, working in this same folder.

If step 6 shows something else:

- A tab that appears as `vedic-chatbot-` and two letters has no name yet. Type `/rename B` in that tab.
- A name given only in the sessions list at the side may not be the name used for messages. Set it with `/rename` in the tab itself.
- Update the Claude Code extension and reload the window.
- Make sure both sessions run in Windows itself. A session inside WSL and a session in Windows cannot reach each other.
- As a fallback, run the sessions in terminal mode. Install the standalone Claude Code, open two terminals in this VS Code window, and run `claude --name A` in one and `claude --name B` in the other. There the commands `/rename` and `/list-agents` are always available.

What the shared settings in `.claude/settings.json` do:

| Rule | Effect |
|---|---|
| Allow | Checks, tests, `doctor`, `status`, `mine`, `save`, `review`, a sync and its undo, a local migration and its SQL, starting the services, the phase budget, the bus watch, the day's spend, reading Git, adding and committing files by name, pushing the laptop's branch, opening a pull request, merging one in the exact form that phase mode uses, and reading or commenting on pull requests and issues run without asking |
| Ask | Stopping the services, Docker, dependency changes, switching branches, Git commands that move or rewrite files in the folder, finishing a merge, every `alembic` command, `npm install` and `ssh` always ask you first. In Auto mode a tab stands still at such a prompt until you click, so a session never runs one of these in a phase |
| The budget gate | The paid command groups `vedic gen`, `vedic embed` and `vedic eval` are on neither list. A hook asks `scripts/budget.py` before every command that names `vedic`. With no budget open it asks you, as before. Inside the budget of the phase it lets the run through and counts it. Above the budget it refuses. One run above 20 US dollars, and more than the pilot of sets or cards, always ask you. Opening a budget asks you too: that is your yes for the money of a phase. `uv run poe budget` shows the count |
| Deny | Reading any `.env` file or anything in `vedic-secrets`, writing there, any command that names `vedic-secrets`, a tab writing `.claude/settings.local.json`, `CLAUDE.local.md`, your own `~/.claude/settings.json` or the budget file, finishing a merge by a typed "Merge" message, editing the Excel files, pushing to `main`, forced pushes, skipping the hooks, creating a worktree, and every command that would sweep up or throw away the other tab's work: `git add -A`, `git add .`, `git commit -a`, `git commit --amend`, `git stash`, `git reset --hard`, `git clean`, `git rebase`, and a formatter on the whole repo |

The rules are written for both shells Claude Code can use on Windows, Bash and PowerShell. A message can never leave the laptop without your approval.

Three facts about Auto mode, from Claude Code's documentation. A rule on the "ask" list still opens a prompt. After three refused commands in a row, or twenty in one conversation, Claude Code stops the tab and asks you. And every tab must be in the same mode, because a tab holds back the messages of a tab that skips permissions.

Two things to know. An "always allow" that you give in one tab is stored for the folder, so it holds for every tab in it. And the deny rules stop Claude Code's own file tools and its shell commands, but they cannot stop a script that opens the keys file by itself. So never approve a command or a script whose purpose is to read or print the keys.

## Part 7. The first run of each session

Open both tabs and name them first, so each session can find the other. Then, in each tab, paste the kickoff prompt from the bottom of that session's track file in `docs/tracks`. The same prompt starts every later task too.

The first task of every session is "Session ready". The session checks the laptop and its branch, says HELLO to the other tab, ticks its box and saves. When both tabs have done that, ask one of them for the laptop's first pull request. It proves the folder, the branch, the hooks, the save, the push, CI, the cross-check, the merge and the messages before real work starts.

You merge it yourself, with the "Create a merge commit" button or with `gh pr merge <number> --merge`. Never squash, and never delete the branch.

The lead then asks session D to put the two GitHub user names into `.github/CODEOWNERS` and to fill in `docs/TEAM.md`. Both are shared files, so session D saves them by name, and the second developer approves that pull request.

After this first run the sessions work in phase mode. You no longer paste kickoff prompts. You paste one prompt into the lead tab of each laptop: `docs/PHASE_PROMPT.md` has it, and says what to do before you paste.

## Part 8. Pin the versions (lead, once both laptops work)

The kit starts with `postgres:17` and `qdrant/qdrant:latest`, which can change under you. Pin them once.

1. Run `uv run poe doctor`. It prints the Postgres and Qdrant server versions.
2. Ask session D to change `postgres:17` to `postgres:17.X` and `qdrant/qdrant:latest` to `qdrant/qdrant:vX.Y.Z` in `infra/docker-compose.yml`, with the versions doctor printed, and to write them into `docs/VERSIONS.md` together with the uv and Claude Code versions.
3. `uv.lock` already pins every Python package.

## Part 9. The shared server (session D, by Thursday 26 November)

1. Create one login per person with an SSH key. No shared password.
2. Firewall: allow only ports 22, 80 and 443.
3. Install Docker, Git and uv. Clone the repo into `/srv/vedic/vedic-chatbot`. Make `/srv/vedic/vedic-local` and `/srv/vedic/vedic-secrets/.env` with the server's own keys.
4. Start the services the same way as on a laptop: `uv run poe up`, then `uv run poe migrate`. Postgres and Qdrant listen only on the server itself.
5. Create a read-only database login for the laptops. Migrations on the server are run on the server, never from a laptop.
6. Add a nightly backup of Postgres and Qdrant to a second disk or a bucket.

The server has one checkout, on `main`. It has no laptop name and no tabs, and nothing is committed there. Take the newest `main` with `uv run poe update`, then `uv run poe migrate`.

To use the server's library from a laptop:

1. Copy `C:\vedic\vedic-secrets\.env` to `C:\vedic\vedic-secrets\server.env`. In the copy, set these four lines:

```text
VEDIC_PG_PORT=5434
VEDIC_PG_USER=the read-only login
VEDIC_PG_PASSWORD=its password
VEDIC_QDRANT_URL=http://127.0.0.1:6334
```

2. Open the tunnel in one terminal and leave it open.

```powershell
ssh -L 5434:127.0.0.1:5433 -L 6334:127.0.0.1:6333 yourname@SERVER-ADDRESS
```

3. In the terminal where you work, point the project at the second keys file.

```powershell
$env:VEDIC_ENV_FILE = "C:\vedic\vedic-secrets\server.env"
uv run poe doctor
```

Every `vedic` command in that terminal now uses the server. Close the terminal to go back to your local mini library. A Claude Code tab sees this setting only if you start VS Code from that same terminal with `code .`, and then every tab in that window uses the server.

## Part 10. The setup kickoff prompt

Claude Code can do parts 4 and 5 for you, and part 3 on the lead's laptop. Do part 2 yourself first, and part 4 step 3, the keys file.

Open the folder `C:\vedic\vedic-chatbot` in VS Code, start Claude Code there and paste this. Change the first two lines.

```text
LAPTOP: DATA          (write ANSWER on the lead's laptop)
ROLE: MEMBER          (write LEAD on the lead's laptop)

Set up this laptop for the Vedic chatbot project by following SETUP.md in this folder.
Do the setup only. Do not start any task from a track file.

This folder, vedic-chatbot, is the only checkout on this laptop. Its parent folder holds
vedic-local and vedic-secrets. Never create, open, list or print anything in
vedic-secrets. I fill in the keys file myself. Never create another checkout, another
folder for code, a worktree or an extra branch.

1. Report: operating system, Git, GitHub CLI and whether I am signed in to it, uv, Docker
   and whether it is running, free disk (25 GB needed) and memory. If this folder is
   inside OneDrive, Dropbox or Google Drive, or its path has a space, stop and tell me.
2. Check that ANTHROPIC_API_KEY is not set in this shell or in my user environment. If it
   is, tell me how to remove it and wait.
3. Create ../vedic-local/data, work, evalsets and reports if they are missing.
4. LEAD only, and only if this folder is not yet a Git repo: follow SETUP.md part 3
   exactly. Add files by name. Stop if the GitHub repo would be public. Finish this step
   before step 8, because step 8 turns on the hooks that refuse every commit on main.
5. Run: uv sync, then uv run poe check. Tell me how many tests passed.
6. Run: uv run poe doctor. If it says the keys file is missing or a value is empty, tell
   me to do SETUP.md part 4 step 3 myself, and wait until I say it is done.
7. Run: uv run poe up, uv run poe migrate, uv run poe doctor. It reports the count of
   Excel files. 155 are expected on both laptops.
8. Name the laptop. On the DATA laptop: uv run poe laptop data
   On the ANSWER laptop: uv run poe laptop answer
   Then run: uv run poe doctor and uv run poe status. They must show that the laptop is
   on its own branch and that the Git hooks are on.
9. Confirm with "gh repo view --json visibility" that the repo is private. Then run
   "gh repo view --json mergeCommitAllowed,squashMergeAllowed,rebaseMergeAllowed,deleteBranchOnMerge".
   Only mergeCommitAllowed may be true. If anything else is true, tell me to fix it with
   SETUP.md part 3 step 5.
10. Give me a checklist of what passed and what did not. End with my next steps from
    SETUP.md parts 6 and 7: which tabs I open in this window, the name I give each tab,
    and that I paste the phase prompt from docs/PHASE_PROMPT.md into the lead tab. Then stop.
```

When it has finished, close that conversation and open the tabs of part 6.

## Part 11. Every day

| When | What |
|---|---|
| Start | Start Docker. Open the folder in VS Code. Close yesterday's Claude Code tabs |
| Start | Open one new tab per session, name each, and set each to Auto mode |
| Start | Paste the phase prompt from `docs/PHASE_PROMPT.md` into the lead tab: `Brain` on the Answer laptop, `B` on the Data laptop |
| Any time | Ask the tab `Brain` where the work stands. `gh issue list --label to-l --state open` lists what waits for you |
| End | The lead tab tells you when the phase has ended on its laptop. `uv run poe status` should then show nothing unsaved and nothing unpushed |

`docs/WORKFLOW.md` section 11 has the rules of phase mode. Sections 4 and 9 describe manual mode: one task under your eye, started with the kickoff prompt of a track file.

## If something goes wrong

| Problem | Fix |
|---|---|
| `uv` is not recognised | Close and reopen PowerShell |
| PowerShell refuses to run a script | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| Docker Desktop asks for WSL 2 | Run `wsl --install` in an administrator PowerShell, then restart |
| `uv run poe up` says the password is not set | Fill in `VEDIC_PG_PASSWORD` in `vedic-secrets\.env` |
| `doctor` cannot reach Postgres or Qdrant | Start Docker Desktop, then `uv run poe up` |
| `doctor` shows FAIL for a key | That line in `vedic-secrets\.env` is empty. Fill it in when you have the key. The rest of the setup does not wait for it |
| Git says "detected dubious ownership" | The folder was made from an administrator window. Run the one command that Git prints, then go on |
| `uv` says a file is in use, or access is denied | A program started from this folder is still running: the API, a test run or a long job. Stop it and run the command again |
| `doctor` says the laptop has no name | Part 5 |
| `doctor` says the laptop is on the wrong branch | When every tab has saved: `git switch data`, or `git switch answer` |
| A commit is refused because it holds other sessions' files | Use `uv run poe save "<letter><task> ..."`. It picks only that session's files |
| A commit is refused because of its message | Start it with the session letter and task: `A1.2 ingest: ...` |
| A commit on `main` or a push to `main` is refused | Correct. `main` changes only by a merged pull request |
| A commit made with VS Code's own Source Control button is refused | The same hooks apply there. Use `uv run poe save` |
| The hook cannot find `uv` | Restart VS Code, so that it sees the PATH that the installer set |
| Hindi text shows as boxes or question marks in the terminal | Run `chcp 65001`, and set the user variable `PYTHONUTF8` to `1` |
| The laptop has 8 GB of memory and slows down | In Docker Desktop, limit memory to 3 GB. Use the shared server for full-size work |
| Port 5433 or 6333 is already in use | Stop the other program, or tell the lead |
| The repo guard fails | It names the file. Move data to `vedic-local`, and never commit a key |
| Claude Code says a command is denied | The command names `vedic-secrets` or breaks a rule in part 6. Use the `uv run poe` commands |
| Two tabs cannot message each other | Part 6 step 6 |

More cases are in `docs/WORKFLOW.md` section 10.
