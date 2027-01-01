# Hosting

Settings go in a file named `.env` next to `compose.yaml`. Run `docker compose up -d` after changing it.

| Setting | Default | What it does |
|---|---|---|
| `BIND_ADDRESS` | `127.0.0.1` | Who can connect. The default is this computer only |
| `PORT` | `8084` | The port |
| `ALLOWED_HOSTS` | none | Extra names the diary may be opened by, separated by commas |
| `DATA_DIR` | a Docker volume | A folder to keep the data in, such as `/home/you/food-diary` |
| `DIARY_USER` | `1000:1000` | Who owns that folder. On Linux, `id -u` and `id -g` tell you |

## Open it on your phone

There is no password, so anyone on a network that can reach the diary can read and change it. Use a network you trust.

**With [Tailscale](https://tailscale.com)** (recommended; works away from home): use the computer's Tailscale address, and its name if you want to open the diary by name.

```sh
BIND_ADDRESS=100.64.0.1
ALLOWED_HOSTS=diary.example-tailnet.ts.net
```

Programs on the same computer then need that address too, because `127.0.0.1` no longer answers.

**On your home network:** `BIND_ADDRESS=0.0.0.0` lets every device on it connect. Docker opens the port past most firewalls, including `ufw`.

Do not forward the port on your router, run this on a public server, or put it behind a public proxy or tunnel.

If the page says *This address is not allowed*, add the name you typed to `ALLOWED_HOSTS`. Private addresses and local names such as `pi.local` always work. This stops other websites from reading your diary through your browser.

## Backups

The diary saves a copy each day, and keeps the last 14. To save one now and copy them all out:

```sh
docker compose exec food-diary food-diary backup
docker compose cp food-diary:/data/backups ./backups
```

Do not copy `food-diary.db` itself while the diary is running; the copy may be broken. Backups hold your whole diary, so keep them private.

To go back to a backup:

```sh
docker compose stop
docker compose run --rm --entrypoint sh -v "$PWD/backups:/from:ro" food-diary \
  -c 'rm -f /data/food-diary.db-* && cp /from/THE-BACKUP.db /data/food-diary.db'
docker compose up -d
```

`http://localhost:8084/api/export` gives you everything as JSON.

`docker compose down` keeps your data. `docker compose down --volumes` deletes it.

## Updates

```sh
git pull
docker compose up -d --build
```

If an update changes the database, the diary first saves a copy named `before-migration-...`.

## Without Docker

With [uv](https://docs.astral.sh/uv/): `uv run food-diary serve`. Data goes in `./data`, or wherever `FOOD_DIARY_DATA` points.
