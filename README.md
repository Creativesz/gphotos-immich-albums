# gphotos-immich-albums

Copies your **Google Photos album membership** to [Immich](https://immich.app): add a photo to an album in
Google Photos, and the same file is added to the album with the same name in Immich. Private albums included.

For people who already have their photos in Immich (for example as a backup) and organise them in Google Photos.

## Read this first

- Google offers no official API for this. The tool uses the **undocumented web API**, which can break at any
  time and may not be allowed by Google's terms. Use at your own risk.
- It needs your **browser cookies**. They give broad access to your Google account. Run it only on a machine
  you control, and never share or commit `cookies.txt`.

## What it does and does not do

- Matches files by SHA-1 checksum. A file that was re-encoded (by Google or anything else) is not found.
- Creates missing albums, reuses albums with the same name. Albums with equal names are merged.
- **Add-only.** It never uploads, deletes or renames. Removing a photo from a Google album, or renaming the
  album, is not mirrored (a renamed album shows up as a new one).
- Skips untitled albums, assets in the Immich trash, and albums that would be empty.
- Only sees assets and albums of the user that owns the API key.
- Syncs changed albums every hour and all albums once a day.

## Setup

Needs Docker with Compose on Linux, and Immich 3.x (tested against the 3.4.2 API).

1. Clone this repository and create the settings and data directory:

   ```sh
   cp .env.example .env
   mkdir data
   chmod 700 data && chmod 600 .env
   ```

2. In Immich, create an API key with `asset.upload` (needed to look up checksums), `album.read`,
   `album.create` and `albumAsset.create`. Put it in `.env`, and set `PUID`/`PGID` to your `id -u` / `id -g`.
3. In a private browser window, sign in to https://photos.google.com, export the cookies of that site in
   Netscape format (for example with the "Get cookies.txt LOCALLY" extension), and close the window without
   signing out. Save the file as `data/cookies.txt` and `chmod 600` it.
4. Preview. This changes nothing in Immich:

   ```sh
   docker compose build
   docker compose run --rm -e DRY_RUN=true sync
   ```

5. Start:

   ```sh
   docker compose up -d
   docker compose logs -f
   ```

## Maintenance

`Not signed in to Google Photos` in the log means the cookies expired: replace `data/cookies.txt`; no restart
needed. Set `HEARTBEAT_URL` to be warned when runs stop succeeding (give your monitor an interval of a few hours,
because a full run takes time).

## Development

```sh
python -m unittest
```

## Credits

The Google Photos request and response layout follows
[xob0t/google_photos_web_client](https://github.com/xob0t/google_photos_web_client) (MIT).

MIT licensed.
