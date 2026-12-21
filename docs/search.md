# Private web search

Run these from the repository root on the server with rootless Podman. The setup flag preserves an existing search configuration. For a new WebUI installation, add `--searxng` to the usual `--webui ORIGIN` command to set search defaults. Keep that flag when regenerating the environment.

```sh
python3 scripts/setup.py --searxng
podman pull "$(sed -n 's/^Image=//p' services/basalt-search.container)"
install -Dm644 services/basalt-search.container ~/.config/containers/systemd/basalt-search.container
systemctl --user daemon-reload
systemctl --user restart basalt-search
curl -fsS --retry 5 --retry-connrefused 'http://127.0.0.1:18732/search?q=python&format=json' | python3 -c 'import json,sys; rows=json.load(sys.stdin)["results"]; print(len(rows)); sys.exit(not rows)'
```

For existing WebUI databases, open Admin Panel → Settings → Web Search. Enable search, select SearXNG, use `http://127.0.0.1:18732/search?q=<query>`, set result count to 5 and concurrency to 2, then save. Enable web search in the chat. Search queries reach upstream providers. Avoid sensitive inputs.

## Laptop

On the server, check that port 8444 is unused in `tailscale serve status`, then run
`sudo tailscale serve --bg --https=8444 http://127.0.0.1:18732`.
Tailnet users allowed to reach that port can search without additional authentication. Restrict access in tailnet policy as needed.

On the laptop with uv and OpenCode v2, use the HTTPS origin printed by Serve. From a copy of this checkout run

```sh
origin=https://your-server.example.invalid:8444
curl -fsS "$origin/healthz"
python3 scripts/setup-client.py "$origin"
```

Ask OpenCode to use the SearXNG search tool. If it fails, check the laptop's Tailscale connection and certificate hostname, then test the JSON query above. If results decline, inspect `podman logs basalt-search` for blocked engines. To upgrade, review a new image digest, change the Quadlet pin and repeat the pull, install, reload, restart and query steps. Keep the previous digest for rollback. The secret stays in ~/basalt-search/settings.yml.
