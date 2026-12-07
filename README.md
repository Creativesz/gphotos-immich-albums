# gphotos-immich-albums

**Organise in Google Photos, get the same albums in [Immich](https://immich.app).**

Add a photo to an album in Google Photos and this tool adds the same file to the album with the same name in
Immich, creating the album if needed. Private albums included. You set it up and watch it in your browser.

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

## Features

- Mirrors album membership, including private and shared albums
- Choose per album what is synchronised
- Preview a run without changing anything
- Optionally follows album renames
- E-mail when it stops working, with a daily reminder
- Add-only: never uploads or deletes anything

| Albums | Settings |
|---|---|
| ![Albums page](docs/images/albums.jpg) | ![Settings page](docs/images/settings.jpg) |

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
- A desktop browser to export your Google cookies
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

### Step 2: download and configure

```sh
git clone https://github.com/Creativesz/gphotos-immich-albums.git
cd gphotos-immich-albums
cp .env.example .env
chmod 600 .env
mkdir -m 700 data
```

Edit `.env`:

```ini
ADMIN_PASSWORD='a long password of at least 12 characters'
PUID=1000   # output of: id -u
PGID=1000   # output of: id -g
```

### Step 3: start

```sh
docker compose up -d --build
```

Check that it runs with `docker compose ps`.

### Step 4: open the web page

The page listens on `127.0.0.1:8095` of the server only. From your own computer, open an SSH tunnel:

```sh
ssh -L 8095:127.0.0.1:8095 user@your-server
```

Keep that window open, browse to <http://127.0.0.1:8095> and sign in with `ADMIN_PASSWORD`.

### Step 5: connect Immich

On **Settings → Immich** enter the address (on the same machine usually `http://127.0.0.1:2283`) and the API
key. Click **Test connection**, then **Save**.

### Step 6: choose how it behaves

Do this before the next step, because the first run starts as soon as the cookies are in.
To pick albums by hand first, turn off **Synchronise new albums automatically** under
**Schedule and behaviour** and save.

### Step 7: upload your Google cookies

1. Install an extension that exports cookies in Netscape format, for example
   [Get cookies.txt LOCALLY](https://chromewebstore.google.com/detail/get-cookiestxt-locally/cclelndahbckbenkjhflpdbgdldlbecc),
   and allow it in private windows.
2. Open a **private window** and sign in at <https://photos.google.com>.
3. Export the cookies **of this site** (not of all sites).
4. Close the private window **without signing out**.
5. Upload the file under **Settings → Google Photos cookies**, then delete it from your computer.

The tool keeps only the Google cookies from the file and checks that they work.

### Step 8: check the result

On **Albums** you see every album and how many of its files were found in Immich. If you turned off automatic
albums, tick the ones you want and click **Sync now** on the Status page.

### Step 9: turn on e-mail (recommended)

Cookies expire at some point. Under **Settings → E-mail** enter your SMTP server, for example port `587` with
STARTTLS and a mailbox user and password, then click **Send test message** and **Save**.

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
| E-mail | off | mail when syncing breaks and when it recovers |

Variables in `.env`:

| Variable | Default | Meaning |
|---|---|---|
| `ADMIN_PASSWORD` | required | password of the web page |
| `PUID` / `PGID` | 1000 | owner of `./data` |
| `HOST` / `PORT` | `127.0.0.1` / `8095` | where the page listens |
| `HEARTBEAT_URL` | empty | called after each successful run, e.g. an Uptime Kuma push monitor |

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

Upgrading from the command-line version: add `ADMIN_PASSWORD` to `.env` first. `IMMICH_URL`, `IMMICH_API_KEY`
and `EXCLUDE_ALBUMS` are taken over on the first start; after that the web page is leading.

## Troubleshooting

Start with the **Status** page or `docker compose logs --tail 50`.

| Message or symptom | What to do |
|---|---|
| Container keeps restarting | `ADMIN_PASSWORD` is missing or shorter than 12 characters |
| `Not signed in to Google Photos` | the cookies expired: upload new ones (step 7) |
| `HTTP 403 ... Missing required permission` | add that permission to the API key |
| Few files found | the files in Immich differ from those in Google Photos, see below |
| `Permission denied` on `/data` | set `PUID`/`PGID` to the owner of `./data` |
| New photo not in the album yet | if it was not in Immich yet, the daily full check adds it |
| `the API probably changed` | Google changed something: check the issues of this repository |

## Security

- The page requires a password and limits guessing. It listens on localhost by default.
- API key, mail password and cookies can be entered but never read back through the page.
- Secrets are stored **unencrypted** in `./data`, readable only by its owner. Anyone with root or Docker access
  on the server can read them.
- The container runs read-only, without extra capabilities. It uses host networking to reach an Immich that
  listens on localhost.

Found a vulnerability? Open an issue without details and ask for a private way to report it.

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
python -m tests.demo      # web page with fake data, password in tests/demo.py
```

`gpia/sync.py` talks to Google and Immich, `gpia/service.py` schedules and alerts, `gpia/web.py` is the API,
`frontend/` the React app.

## Credits and licence

The Google Photos request and response layout follows
[xob0t/google_photos_web_client](https://github.com/xob0t/google_photos_web_client) (MIT).
This project is [MIT licensed](LICENSE) and not affiliated with Google or Immich.
