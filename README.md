# gphotos-immich-albums

Copies your **Google Photos album membership** to [Immich](https://immich.app): add a photo to an album in
Google Photos, and the same file is added to the album with the same name in Immich. Private albums included.
Set up and monitored in a small web page.

For people who already have their photos in Immich (for example as a backup) and organise them in Google Photos.

## Read this first

- Google offers no official API for this. The tool uses the **undocumented web API**, which can break at any
  time and may not be allowed by Google's terms. Use at your own risk.
- It needs your **browser cookies**. They give broad access to your Google account. Run it only on a machine
  you control, never share `cookies.txt`, and do not expose the web page without HTTPS.

## What it does and does not do

- Matches files by SHA-1 checksum. A file that was re-encoded (by Google or anything else) is not found.
- Creates missing albums, reuses albums with the same name. Albums with equal names are merged.
- **Add-only.** It never uploads, deletes or renames. Removing a photo from a Google album, or renaming the
  album, is not mirrored (a renamed album shows up as a new one).
- Skips untitled albums, assets in the Immich trash, and albums that would be empty.
- Only sees assets and albums of the user that owns the API key.
- Checks for changed albums on your schedule and all albums once a day.
- Can e-mail you when it stops working, for example because the cookies expired.

## Setup

Needs Docker with Compose on Linux, and Immich 3.x (developed against 3.4.2).

```sh
git clone https://github.com/Creativesz/gphotos-immich-albums.git
cd gphotos-immich-albums
cp .env.example .env
chmod 600 .env
mkdir -m 700 data
```

Set `ADMIN_PASSWORD` in `.env`, and `PUID`/`PGID` to your `id -u` / `id -g`. Then:

```sh
docker compose up -d --build
```

Open <http://127.0.0.1:8095> and sign in. From another computer, either use an SSH tunnel
(`ssh -L 8095:127.0.0.1:8095 user@server`) or put an HTTPS reverse proxy in front, for example with Caddy:

```
photos-sync.example.com {
    reverse_proxy 127.0.0.1:8095
}
```

On the **Settings** page:

1. **Immich:** the address and an API key with `asset.upload` (needed to look up checksums), `album.read`,
   `album.create` and `albumAsset.create`.
2. **Cookies:** in a private browser window, sign in to https://photos.google.com, export the cookies of that
   site in Netscape format (for example with the "Get cookies.txt LOCALLY" extension), close the window without
   signing out, and upload the file.
3. Optionally the schedule and e-mail.

Use **Preview** on the Status page to see what a run would do, and the **Albums** page to switch albums off.
The first run starts as soon as the settings are complete, so if you want to choose first, turn off
"Synchronise new albums automatically" before uploading the cookies.

## Updating

```sh
git pull
docker compose up -d --build
```

Users of the command-line version: add `ADMIN_PASSWORD` to `.env` first. `IMMICH_URL`, `IMMICH_API_KEY` and
`EXCLUDE_ALBUMS` are taken over on the first start; after that the web page is leading.

## Development

```sh
pip install -r requirements.txt httpx
python -m unittest
cd frontend && npm ci && npm run build && cd ..
python -m tests.demo      # web page with fake Google Photos and Immich on port 8095
```

## Credits

The Google Photos request and response layout follows
[xob0t/google_photos_web_client](https://github.com/xob0t/google_photos_web_client) (MIT).

MIT licensed.
