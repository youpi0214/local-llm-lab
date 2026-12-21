# Tower and laptop

```text
Laptop OpenCode                   Tower (Tailscale Serve → loopback)
  Basalt provider ── HTTPS 443 ── Basalt :18730 /v1
  SearXNG MCP ───── HTTPS 8444 ── SearXNG :18732 ── upstream engines
Browser ─────────── HTTPS 8443 ── Open WebUI :18731
                                    ├─ Basalt :18730
                                    └─ SearXNG :18732
```

OpenCode runs its search adapter on the laptop. WebUI runs with host networking
and uses loopback directly. Basalt handles inference. Each client invokes search
independently. The reference tower uses temperature 1.0, high reasoning,
262144 tokens and a 600 second idle unload. Follow the README to set your own
temperature. Existing installations may have different service names and paths.
Keep existing volumes, keys and settings when adding search.

Follow [networking](networking.md), [client setup](clients.md) and
[search setup](search.md). For unattended startup check user lingering with
`loginctl show-user "$USER" -p Linger` and enable it if needed with
`loginctl enable-linger "$USER"`. After reboot verify Serve routes, SSH aliases
and `python3 scripts/check.py --web` on the tower. Supply `--key-file PATH`
for an existing Basalt key. This check submits the term python to search
providers. Test a search in each client separately.

For recovery restore private files and volumes before starting the services.
See [operations](operations.md) for backups. The [campaign recovery guide](recovery.md)
covers benchmark work only.

The laptop also runs [Context7 and Playwright](clients.md#optional-opencode-v2-development-tools)
as local MCP processes. Context7 contacts a hosted documentation service.
Playwright launches an isolated headless browser on the laptop.
