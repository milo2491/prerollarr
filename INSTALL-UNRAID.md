# Installing Prerollarr on Unraid

These steps build the Docker image on your Unraid server, so you don't need GitHub or Docker Hub. It takes about 10 minutes.

> If any step gives an error, please [open an issue](https://github.com/milo2491/prerollarr/issues) with the full output.

## 1. Put your pre-roll videos in a share

Use subfolders, for example:

```
/mnt/user/media/prerolls/christmas/...
/mnt/user/media/prerolls/halloween/...
/mnt/user/media/prerolls/general/...
```

Any share works. The rest of this guide assumes `/mnt/user/media/prerolls`.

## 2. Let Plex see the same folder

Plex plays the pre-roll files itself, so they must be visible inside the Plex container too.

1. In the Unraid **Docker** tab, click your Plex container → **Edit**.
2. Click **Add another Path, Port, Variable…** and fill in:
   - Config Type: **Path**
   - Name: `Prerolls`
   - Container Path: `/prerolls`
   - Host Path: `/mnt/user/media/prerolls`
   - Access Mode: **Read Only**
3. Click **Apply**. Plex restarts.

Plex now sees the videos at `/prerolls/...`.

> If your Plex container already maps a parent folder, such as `/mnt/user/media` → `/data`, you can skip this step. Plex already sees the videos at `/data/prerolls`. Use that path in step 5.

## 3. Copy the project to the server

1. Unzip `prerollarr.zip` on your PC.
2. Copy the `prerollarr` folder to any share on the server, for example `\\TOWER\appdata\prerollarr-src`. Any share that shows up on your network is fine.

## 4. Build the image

Open the Unraid terminal (the **>_** icon at the top right of the web UI) and run:

```sh
cd /mnt/user/appdata/prerollarr-src      # wherever you copied the folder
docker build -t prerollarr:latest .
```

The last line of output should mention `prerollarr:latest`.

## 5. Create the container

### Option A: Unraid template (recommended)

Still in the terminal, run this. It installs the template and points it at the image you just built:

```sh
sed 's#<Repository>.*</Repository>#<Repository>prerollarr:latest</Repository>#' \
  unraid/prerollarr.xml > /boot/config/plugins/dockerMan/templates-user/my-Prerollarr.xml
```

Then:

1. Go to **Docker** → **Add Container**.
2. In the **Template** dropdown, choose **Prerollarr** under *User templates*.
3. Fill in:

   | Field | Value |
   |---|---|
   | WebUI Port | `7979`, or any free port |
   | Config | `/mnt/user/appdata/prerollarr` |
   | Pre-rolls | `/mnt/user/media/prerolls` |
   | Plex URL | `http://<your-server-ip>:32400` |
   | Plex Token | see "Finding your Plex token" below |
   | Pre-roll path inside Plex | `/prerolls` (or `/data/prerolls`, see step 2) |

4. Click **Apply**.

Unraid may show an error that it couldn't *pull* the image. That's expected, because the image only exists on this server. The container should still be created and started. The Docker tab may also show "update not available" for it, which is harmless.

### Option B: from the terminal

Use this if Option A doesn't create the container. Change the values in `< >` and the time zone:

```sh
docker run -d --name prerollarr --restart unless-stopped \
  -p 7979:7979 \
  -e TZ="America/New_York" \
  -e PLEX_URL="http://<your-server-ip>:32400" \
  -e PLEX_TOKEN="<your-token>" \
  -e PLEX_PREROLL_ROOT="/prerolls" \
  -v /mnt/user/appdata/prerollarr:/config \
  -v /mnt/user/media/prerolls:/prerolls:ro \
  prerollarr:latest
```

## 6. Set it up in the web UI

Open `http://<your-server-ip>:7979`.

1. **Settings**
   - Click **Test connection**. It should say *Connected to <your server>*.
   - Under **Path mapping**, check that the two folders match steps 1–2: `/prerolls` here, and the path Plex uses.
   - Pick a **Default pre-roll** for times when no schedule is active, and click **Save settings**.
2. **Schedules** → **+ Add schedule**, or choose **From preset…**.
   - Choose dates, days and/or times.
   - Click **Browse…** and add a folder or individual videos.
   - Click **Preview** to see the exact paths Plex will receive. Each should start with Plex's path, such as `/prerolls/...`.
3. Click **Apply now** at the top. In Plex, open **Settings → Extras → Movie pre-roll video**. The field should now contain those paths.

From then on, Prerollarr checks every minute and updates Plex whenever the active schedule changes.

## Finding your Plex token

In Plex Web, open any movie → **⋯** → **Get Info** → **View XML**. Copy the value after `X-Plex-Token=` at the end of the address bar. Use the server owner's account.

## Updating later

If you get a new version, replace the folder from step 3 with the new one, then run:

```sh
cd /mnt/user/appdata/prerollarr-src
docker build -t prerollarr:latest .
docker restart prerollarr        # with Option A, you can also Edit → Apply in the Docker tab
```

Your settings and schedules are kept in `/mnt/user/appdata/prerollarr`.

## Troubleshooting

| Problem | Fix |
|---|---|
| Test connection fails | Use the server's LAN IP, not `localhost`. Check the token. |
| Preview shows no videos | The **Pre-rolls** path in step 5 doesn't point at your videos. |
| Plex field updates but nothing plays | The paths Plex received don't exist inside the Plex container. Recheck step 2 and the path mapping. |
| Wrong schedule at the wrong hour | Check the time zone shown on the Status page. Unraid normally sets it automatically. |
| Pre-roll doesn't play on TV episodes | Plex only plays pre-rolls before movies, and some apps never play them. |

Logs: Docker tab → Prerollarr icon → **Logs**.
