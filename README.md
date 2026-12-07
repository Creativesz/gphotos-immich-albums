# <img src="frontend/public/icon.svg" width="40" align="top" alt=""> GPhotos Immich Albums

**Sync your Google Photos albums to [Immich](https://immich.app): organise once, get the same albums in both.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
![Immich 3.x](https://img.shields.io/badge/Immich-3.x-4250af)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ed)
![Self-hosted](https://img.shields.io/badge/self--hosted-yes-success)

Add a photo to an album in Google Photos and this tool adds the same file to the album with the same name in
Immich, creating the album if needed. Private albums included. It is a self-hosted Docker container that you set
up and watch in your browser.

It is meant for people who already have their photos in Immich (for example as a backup of Google Photos).
It does **not** copy photos.

![Status page](docs/images/status.jpg)

> [!WARNING]
> Google has no official API for this. The tool uses the **undocumented web API** with your **browser
> cookies**. It can stop working at any time and may not be allowed by Google's terms. Those cookies give broad
> access to your Google account, so run this only on a server you control. Use at your own risk.

## Contents

- [Features](#features)
- [How it works](#how-it-works)
- [Requirements](#requirements)
- [Installation](#installation)
- [Remote access with HTTPS](#remote-access-with-https)
- [Settings](#settings)
- [Updating, backup and removal](#updating-backup-and-removal)
- [Troubleshooting](#troubleshooting)
- [Security](#security)
- [Limitations](#limitations)
- [Development](#development)
- [Contributing](#contributing)

## Features

- Mirrors album membership, including private and shared albums
- Setup wizard on first start, no config files to write
- Dashboard with runs, durations, errors and changes per day
- Choose per album what is synchronised
- Preview a run without changing anything
- Optionally follows album renames
- Keeps the Google session alive and shows how old your cookies are
- E-mail alerts you can switch on or off: choose what triggers them, how often to remind, and an optional summary
- Light and dark mode: follows your system, or pick one with the button
- Add-only: never uploads or deletes anything

| Dashboard | Albums | Settings |
|---|---|---|
| ![Dashboard](docs/images/dashboard.jpg) | ![Albums page](docs/images/albums.jpg) | ![Settings page](docs/images/settings.jpg) |

## How it works

```mermaid
flowchart LR
    G[Google Photos<br>albums + file checksums] --> T[gphotos-immich-albums]
    T -->|which of these files do you have?| I[Immich]
    T -->|create album, add assets| I
```

Google stores the SHA-1 checksum of every file you uploaded, and so does Immich. Equal checksum means same
file. Changed albums are checked on your schedule, and all albums once a day (so photos that reach Immich later
are still picked up).

## Requirements

- A Linux machine with **Docker** and **Docker Compose**, that can reach your Immich
- **Immich 3.x** (developed against 3.4.2)
- Firefox on a desktop computer, to export your Google cookies
- Your photos already in Immich **as the original files** (see [Limitations](#limitations))

## Installation

### Step 1: create an Immich API key

In Immich, open **Account Settings → API Keys → New API Key** and select:

| Permission | Used for |
|---|---|
| `asset.upload` | looking up files by checksum (nothing is uploaded) |
| `album.read` | finding your albums |
| `album.create` | creating missing albums |
| `albumAsset.create` | adding photos to albums |
| `album.update` | only if you want renames to be followed |

Copy the key; Immich shows it only once. Use the account that owns the photos.

### Step 2: download and start

```sh
git clone https://github.com/Creativesz/gphotos-immich-albums.git
cd gphotos-immich-albums
cp .env.example .env
mkdir -m 700 data
```

If `id -u` and `id -g` are not `1000`, set `PUID` and `PGID` in `.env`. Then:

```sh
docker compose up -d --build
```

Check that it runs with `docker compose ps`.

### Step 3: get your Google cookies ready

**Use Firefox.** Chrome can tie a Google session to your computer, and a copy of such a session stops working
within a few hours.

1. In Firefox, install an extension that exports cookies in Netscape format, for example
   [Get cookies.txt LOCALLY](https://addons.mozilla.org/firefox/addon/get-cookies-txt-locally/),
   and allow it in private windows.
2. Open a **private window** and sign in at <https://photos.google.com>.
3. Export the cookies **of this site** (not of all sites).
4. Close the private window **without signing out**.

### Step 4: run the setup wizard

> [!IMPORTANT]
> Do this **right after starting**. Until the account exists, anyone who can reach the page can create it.
> The setup can be done only once.

The page listens on `127.0.0.1:8095` of the server only. From your own computer, open an SSH tunnel:

```sh
ssh -L 8095:127.0.0.1:8095 user@your-server
```

Keep that window open and browse to <http://127.0.0.1:8095>. The wizard asks for:

| Step | What to enter |
|---|---|
| Account | a user name and a password of at least 12 characters |
| Immich | the address (on the same machine usually `http://127.0.0.1:2283`) and your API key |
| Behaviour | how often to check, new albums automatically, follow renames |
| Cookies | the file from step 3; delete it from your computer afterwards |
| E-mail | optional but recommended: SMTP server, e.g. port `587` with STARTTLS, and an address to warn |

The first sync starts when you click **Finish**. To choose albums by hand first, turn off
**Synchronise new albums automatically** in the Behaviour step, then tick albums on the **Albums** page.

## Remote access with HTTPS

To reach the page without a tunnel, put a reverse proxy **running on the same machine** in front of it.
Never publish port 8095 directly.

<details>
<summary><b>Caddy</b></summary>

```
photos-sync.example.com {
    reverse_proxy 127.0.0.1:8095
}
```

</details>

<details>
<summary><b>nginx</b> (inside your HTTPS server block)</summary>

```nginx
location / {
    proxy_pass http://127.0.0.1:8095;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
}
```

</details>

If you can, add a second barrier such as a VPN or your proxy's own authentication.

## Settings

| Setting | Default | Meaning |
|---|---|---|
| Check for changes | every hour | 15 minutes to once a day |
| Synchronise new albums automatically | on | off: new albums wait until you tick them |
| Rename the Immich album... | off | follow renames, see below |
| E-mail: send | on once a server is filled in | switch all messages off without losing the settings |
| E-mail: when | expired cookies, repeated errors, recovery | pick any of these |
| E-mail: reminder | every day | once, every 6 hours, day, 3 days or week |
| E-mail: summary | never | daily or weekly overview of what was added |
| Login | set in the wizard | change the user name or password |

Variables in `.env`:

| Variable | Default | Meaning |
|---|---|---|
| `PUID` / `PGID` | 1000 | owner of `./data` |
| `HOST` / `PORT` | `127.0.0.1` / `8095` | where the page listens |
| `HEARTBEAT_URL` | empty | called after each successful run, e.g. an Uptime Kuma push monitor |

### Dashboard

Shows photos added, albums created or renamed, failed runs and run duration per day over the last 30 days,
plus the latest runs and the age of your cookies. History is kept for 90 days.

### Keeping the session alive

Google stops accepting an exported session after a while unless it is refreshed, which a browser does in the
background. Every 9 minutes the tool asks `accounts.google.com` for fresh cookies in the same way. This works
with cookies exported from Firefox (see step 3); the **Dashboard** shows when Google last sent a new session
cookie. All of this is undocumented: Google can still end a session, and then you upload new cookies.

### Following renames

An Immich album is renamed only when that is unambiguous. It is **not** renamed (a new album is used instead) if:

- an album with the new name already exists in Immich,
- you renamed or deleted the album in Immich yourself,
- several Google albums share that Immich album.

Renames are followed for albums that have been synchronised at least once by this version.

## Updating, backup and removal

```sh
git pull
docker compose up -d --build
```

Everything the tool remembers is in `./data` (settings, cookies, state). It contains secrets, so protect any
backup of it.

To remove: `docker compose down`, delete the folder, delete the API key in Immich, and sign out the exported
session at <https://myaccount.google.com/security>. Albums created in Immich stay.

**Forgot your password?** Delete `data/account.json`, run `docker compose restart` and open the page right away:
the account step of the wizard appears again. Your other settings are kept.

Upgrading from an older version with `ADMIN_PASSWORD` in `.env`: it becomes the account `admin` on the first
start. You can then remove that line (and change the login under Settings).

## Troubleshooting

Start with the **Status** page or `docker compose logs --tail 50`.

| Message or symptom | What to do |
|---|---|
| Container keeps restarting | look at the log; most often `./data` is not owned by `PUID` |
| `Not signed in to Google Photos` | the cookies expired: export new ones (step 3) and upload them under **Settings** |
| `HTTP 403 ... Missing required permission` | add that permission to the API key |
| Few files found | the files in Immich differ from those in Google Photos, see below |
| `Permission denied` on `/data` | set `PUID`/`PGID` to the owner of `./data` |
| New photo not in the album yet | if it was not in Immich yet, the daily full check adds it |
| `the API probably changed` | Google changed something: check the issues of this repository |

## Security

- The page requires a login (password stored hashed) and limits guessing. It listens on localhost by default.
- The setup is open until the first account is created, so finish it right after installing.
- API key, mail password and cookies can be entered but never read back through the page.
- Secrets are stored **unencrypted** in `./data`, readable only by its owner. Anyone with root or Docker access
  on the server can read them.
- The container runs read-only, without extra capabilities. It uses host networking to reach an Immich that
  listens on localhost.

Found a vulnerability? Report it privately, see the [security policy](SECURITY.md).

## Limitations

- Matching is on identical files only. Re-encoded copies (for example made by Google's storage saver or by
  a download tool that rewrites metadata) are not found.
- Removing a photo from a Google album is not mirrored.
- Albums with the same name are merged in Immich. Untitled albums are skipped.
- Only assets and albums of the user who owns the API key are seen.
- One Google account per installation.

## Development

```sh
pip install -r requirements.txt httpx
python -m unittest
cd frontend && npm ci && npm run build && cd ..
python -m tests.demo      # web page with fake data, login in tests/demo.py (--setup shows the wizard)
```

`gpia/sync.py` talks to Google and Immich, `gpia/service.py` schedules and alerts, `gpia/web.py` is the API,
`frontend/` the React app.

## Contributing

Issues and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md) and the
[code of conduct](CODE_OF_CONDUCT.md).

## Credits and licence

The Google Photos request and response layout follows
[xob0t/google_photos_web_client](https://github.com/xob0t/google_photos_web_client) (MIT).
This project is [MIT licensed](LICENSE) and not affiliated with Google or Immich.
