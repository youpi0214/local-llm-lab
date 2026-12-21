# Clients and private access

All clients share one model and one active generation. A long coding task can delay a chat. Keep the Basalt key and WebUI account password separate.

## Optional Tailscale HTTPS

Sign in on the server and clients, then check `tailscale status` and `tailscale serve status`. Use these commands only if the corresponding routes are free. These examples use Tailscale Serve and leave the backend listeners on loopback.

```bash
sudo tailscale serve --bg --https=443 http://127.0.0.1:18730
tailscale serve status
```

Use the HTTPS name that Serve prints. The root is the dashboard and the API base ends in `/v1`. Access depends on the tailnet policy. Review which devices can reach the server. No router port forwarding or Funnel is needed.

## OpenCode

1. Run `opencode --version` on the client. Choose the example matching your installed schema, [v1](../configs/opencode-v1.json) or [v2](../configs/opencode-v2.json).
2. Merge just the Basalt entry into the existing provider section in your OpenCode settings. Keep your other settings and replace the example hostname with the Serve hostname. On the server itself you can use `http://127.0.0.1:18730/v1`.
3. Transfer the server's `api.key` over a trusted private channel. Save it as `~/.config/basalt/tower.key` on the client with mode 600. Keep the parent directory private.
4. Launch `opencode -m basalt/qwen4`. The example limits input to 232,000 and output to 16,384 tokens.

## Optional Open WebUI

The rootless Podman Quadlet pins Open WebUI v0.14.3 by image digest. It uses CPU embeddings, limits CPU time to two cores and caps RAM at 2.5 GiB. Signups, Ollama and automatic title, tag and follow-up requests are disabled. The container uses host networking and listens on loopback.

Use a recent Podman with Quadlet, cgroup v2 and a systemd user session. Start with a new volume. Choose **one** origin before the first start. For Tailscale use the actual HTTPS hostname from Serve with port 8443. For local-only access use the loopback origin below.

```bash
python3 scripts/setup.py --webui http://127.0.0.1:18731
# For a remote installation use this instead, replacing the example hostname
# python3 scripts/setup.py --webui https://your-server.example.invalid:8443
podman pull "$(sed -n 's/^Image=//p' services/basalt-local-ui.container)"
podman volume create basalt-local-ui-data
install -Dm644 services/basalt-local-ui.container ~/.config/containers/systemd/basalt-local-ui.container
systemctl --user daemon-reload
systemctl --user start basalt-local-ui
curl --retry 60 --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:18731/health
```

For the remote installation, add the WebUI route after startup.

```bash
sudo tailscale serve --bg --https=8443 http://127.0.0.1:18731
tailscale serve status
```

Open the chosen origin in a browser. On a phone, connect Tailscale first. A WebUI mobile client uses the same origin without `/v1`.

The initial admin email is `admin@example.org`. Read the generated password in `~/.local/share/basalt-local/bootstrap.env` privately. Once signed in, change the password and save it in a password manager. Clear the bootstrap file and restart the container to remove the initial password from its environment. Keep the empty file because the Quadlet references it.

```bash
truncate -s 0 ~/.local/share/basalt-local/bootstrap.env
systemctl --user restart basalt-local-ui
```

The Quadlet's install section handles startup at login or with lingering. WebUI stores the account, settings, chats and uploads in `basalt-local-ui-data`. Existing database settings can override environment defaults. If the origin changes, regenerate settings with the new origin, adjust the saved WebUI URL if needed and restart the service.

## Optional OpenCode v2 development tools

On the laptop, install Node.js 22 or later, npm, uv and Chromium or Chrome.
Start from an existing JSON configuration at ~/.config/opencode/opencode.json.
The installer uses the global OpenCode v2 MCP configuration. Run from the checkout.

```sh
uv run --script scripts/setup-tools.py --register
```

Omit `--register` to install and test without changing OpenCode. The installer
pins Context7 MCP 4.9.15 and Playwright MCP 0.0.88 under
~/.local/share/basalt-tools, resolves React documentation, then opens
https://example.com/ in a sandboxed headless browser with an in-memory profile.
The smoke tests require outbound network access. Registration saves the first
configuration backup as ~/.config/opencode/opencode.json.before-tools and
reloads OpenCode. Verify all expected servers with `opencode mcp list`.

Context7 sends library names and documentation queries to its hosted service.
Use public documentation questions and exclude secrets or private source.
Anonymous access can be rate limited. Playwright has network access from the
laptop. Its isolated profile keeps personal browser cookies separate. Review
browser actions before authorizing sensitive work.

Try asking OpenCode to use Context7 to check React useState examples, or
Playwright to inspect a local development page. For upgrades, review package
versions in scripts/setup-tools.py and rerun the tests. To remove the tools,
delete only context7 and playwright under mcp.servers in the global config
and run `opencode reload`. Keep the searxng entry. Restore the entire backup
only if no other settings have changed since installation.

## Optional hybrid coding

Follow the [OpenCode consultation module](../modules/opencode/README.md) after the primary endpoint works. It starts in local mode. A Zed custom ACP agent can use the same OpenCode executable as the terminal. Preserve other agent servers and review the selected model on new threads. Open WebUI conversations use their own client configuration.
