# VPN Setup and Troubleshooting

Use the VPN whenever you work outside an Ondaru office and need internal systems. Company laptops come with the VPN client, Ondaru Link, already installed.

## First-time setup

1. Open Ondaru Link from the applications folder.
2. Enter the gateway address `vpn.ondaru.example`.
3. Sign in with your company username and password.
4. Approve the push notification in your sign-in app.
5. Choose a profile. Pick Full Tunnel unless you have a reason to use another one.

## Profiles

- Full Tunnel: all traffic goes through the company network. This is the default.
- Split Tunnel: only internal traffic goes through the VPN. Use it for video calls on slow home connections.
- Lab Access: reaches the instrument network in the calibration lab. It must be requested in the IT service portal and approved by the lab manager, and it is valid for 90 days at a time.

## Common errors

- `VX-31`: your device certificate has expired. Connect once from the office network, or choose Refresh certificate from the tray menu.
- `VX-52`: too many active sessions. Each user can have 2 VPN sessions at once, so sign out on your other device and try again.
- `VX-70`: the network is blocking the VPN. Some hotel and airport networks do this. Switch to Compatibility mode, which uses TCP port 443.

## Session limits

A session disconnects after 30 minutes without activity and has a hard limit of 10 hours. Save your work before long meetings.

## Getting help

Open a ticket in the IT service portal under Network and VPN. Include the error code, the time it happened and a screenshot of the status window.
