# Remote access with Tailscale (optional, personal)

Separate from timetrack: Tailscale gives SSH into the laptop and the dashboard from the
phone, anywhere. It runs alongside the relay and is never used for sync; nothing in
timetrack depends on it.

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up --ssh            # log in; Tailscale SSH on this laptop
sudo tailscale set --operator=$USER   # once, so serve works without sudo
tailscale serve --bg 8501          # dashboard → https://<laptop>.<tailnet>.ts.net
```

- Phone: install Tailscale from the Play Store and log in with the same account.
- In the Tailscale admin console, **disable key expiry** for the laptop, or it drops off the
  tailnet every 180 days.
- Keep the dashboard running: `~/.config/systemd/user/timetrack-dashboard.service`
  (`python -m timetrack dashboard`, enabled with `systemctl --user enable --now`).
- The first `serve` may print a link to enable Serve for your tailnet: open it once.
- The dashboard keeps binding `127.0.0.1`; `tailscale serve` proxies it to your tailnet only.
- SSH from the phone with any SSH app to `<user>@<laptop>`.
- Caveats: Android has a single VPN slot (another VPN app turns Tailscale off); the laptop must
  be awake; test from outside home (e.g. campus) with `tailscale ping <phone>`.

`timetrack phone-view` (the dashboard over a USB/ADB tunnel) is superseded by this; the
command still exists.
