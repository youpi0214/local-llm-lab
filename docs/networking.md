# Private networking

Join both Linux hosts to the same tailnet. On each host run
`sudo systemctl enable --now tailscaled` and `sudo tailscale set --ssh`.
Restrict network and SSH grants to the intended devices and accounts. Check
`tailscale status` and verify the peer address and host key on first login.
Test `ssh REMOTE_USER@PEER_TAILSCALE_IP` in each direction.

Merge [the alias example](../configs/ssh-config.example) into ~/.ssh/config
before any wildcard defaults. Use laptop on the tower and tower on the laptop.
Set file permissions to 600. Test with `ssh laptop hostname` or
`ssh tower hostname`. The alias persists across boots. Tailscale can still
require an identity check. Update the address if the peer is re-enrolled.

Check `tailscale serve status` before adding missing routes. Preserve existing
listeners. Run each needed command on the tower.

```sh
sudo tailscale serve --bg --https=443 http://127.0.0.1:18730
sudo tailscale serve --bg --https=8443 http://127.0.0.1:18731
sudo tailscale serve --bg --https=8444 http://127.0.0.1:18732
```

Use the DNS name printed by Serve for HTTPS and the WebUI origin. If DNS
fails, check MagicDNS on the client. Keep certificate verification enabled.
Remove only the search route with `sudo tailscale serve --https=8444 off`.
