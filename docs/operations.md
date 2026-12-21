# Operations

## Startup and shutdown

```bash
systemctl --user status basalt-local --no-pager
journalctl --user -u basalt-local -n 40 --no-pager
python3 scripts/check.py
python3 scripts/check.py --unload
systemctl --user stop basalt-local
systemctl --user start basalt-local
```

Use unload only between requests. A new request loads the model again. Stop the service if another workload needs the GPU. A healthy idle server can report `loaded: false`.

For a user service that starts without desktop login, enable lingering with `sudo loginctl enable-linger "$USER"`. This applies to the user's other enabled services as well. Disk encryption may require a local unlock after reboot. This repository leaves the system boot target and desktop settings unchanged.

## Configuration

The installer writes `~/.local/share/basalt-local/config.json` once. Edit that copy to tune the model and restart `basalt-local`. User units live under `~/.config/systemd/user/` and Quadlets under `~/.config/containers/systemd/`. After unit edits, run `systemctl --user daemon-reload` before restarting affected services.

| Symptom | Check |
|---|---|
| Cold load fails or returns 503 | Run `nvidia-smi`. Close other GPU workloads and check driver and library availability. |
| Missing CUDA libraries | Ensure systemd can find CUDA 13 and cuBLAS. If needed set an absolute LD_LIBRARY_PATH in a service override. |
| API returns 401 | Check the key file and any copies on clients. The WebUI password is a separate credential. |
| An image fails | Use inline image data. Local file paths and URL hosts are restricted. |
| Remote browser cannot connect | Verify both Tailscale connections, Serve routes, configured origin and power state. |
| WebUI stops under load | Inspect `podman stats --no-stream basalt-local-ui` and reduce document batch sizes. |

## Data and removal

Keep `api.key`, `private.env`, any bootstrap password and backups private. On key rotation, update the WebUI copy in `private.env` and client key files, then restart affected services. Check logs for sensitive details before sharing them.

Stop WebUI before exporting its persistent volume. Use a fresh archive name and store it outside this checkout.

```bash
umask 077
systemctl --user stop basalt-local-ui
podman volume export basalt-local-ui-data --output "$HOME/basalt-ui-$(date +%s).tar"
systemctl --user start basalt-local-ui
```

To retire the installation, remove only the routes you created with `sudo tailscale serve --https=8443 off` and `sudo tailscale serve --https=443 off`. Stop the UI, move its Quadlet outside the generator directory and run `systemctl --user disable --now basalt-local.service`. Move the installed service file out of the unit directory and reload the user manager. These steps preserve runtime files and volume data.
