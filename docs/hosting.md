# Put Homebrew Tracker on the internet

This guide puts the tracker on a small rented server (a "VPS"), so you can use it from your phone or any computer. You don't need to know Linux or own a domain name. You fill in the host's create-server page, paste in a short script, and the server sets itself up in about five minutes.

You need a password of 12 characters or more, and an account with a company that rents servers. DigitalOcean, Vultr, Hetzner and Akamai (Linode) all have a place to paste the script. Most small servers cost a few dollars a month.

## 1. Copy this script

Paste it into a notes app and change the password. Use letters, numbers and dashes, and keep the quotes around it. Change the time zone too if you're not on Pacific time ([list of names](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones)).

```bash
#!/bin/bash
export TRACKER_PASSWORD='put-your-password-here'
export TRACKER_TIMEZONE='America/Los_Angeles'
command -v curl || { apt-get update; apt-get install -y curl; }
curl -fsSL https://raw.githubusercontent.com/nicatempleton/homebrew-tracker/main/docs/hosting/install.sh | bash
```

## 2. Create the server

On your host's website, choose to create a new server (some call it a Droplet, instance or Linode) and pick:

| Question | Answer |
| --- | --- |
| Operating system | **Debian**, the newest version. Fedora works too. |
| Size | The cheapest one with at least **1 GB of memory** |
| Location | The one nearest you |
| Public IPv4 address | **Yes**, if it asks |
| Password or SSH key | Whatever the host suggests. This is for managing the server, not for the tracker. |
| Startup script | **Paste your script here** |

The startup script box is often under advanced or additional options. Hosts call it different things:

- **DigitalOcean:** Additional Options, then Startup scripts
- **Vultr:** Additional Features, then Cloud-Init User-Data
- **Hetzner:** Cloud config
- **Akamai (Linode):** Add User Data

Then create the server. No box for a script? See [If your host has no script box](#if-your-host-has-no-script-box).

## 3. Open the tracker

1. Wait about five minutes.
2. Copy the server's **IP address** from your host's website. It looks like `203.0.113.5`.
3. In your browser, type `http://` followed by that address, such as `http://203.0.113.5`. It switches to a secure `https://` address by itself.
4. Sign in with the user name **brewer** and your password.

Bookmark it, and you're done. **It must ask for a password.** If the tracker ever opens without one in a private browser window, turn the server off and [report it](https://github.com/nicatempleton/homebrew-tracker/issues).

Already have data in another copy? There, choose **Export / Backup**, then **Full ZIP Backup**. In the new one, choose that file under **Restore**.

## If it doesn't open

- **Wait a little longer.** Small servers can take ten minutes.
- **A message says setup stopped.** It tells you what to change. Delete the server and create it again with the corrected script.
- **Nothing loads at all.** Some hosts, including AWS, Azure and Google, block web traffic until you allow it. In the server's firewall or networking settings, allow **HTTP (port 80)** and **HTTPS (port 443)**.
- **Still stuck?** [Open an issue](https://github.com/nicatempleton/homebrew-tracker/issues) and say which host you used. Don't include your password.

## If your host has no script box

Create the server without it. Then open the server's **console** or **terminal** from the host's website and sign in. Type `sudo -i` and press Enter, then paste the script from step 1 and press Enter. This also works on a Debian or Fedora server you already have, as long as nothing else on it is a website.

## Calendar feed

Calendar apps can't type in your password, so the feed has its own secret link. While signed in, add `/calendar-link` to the end of your tracker's address, such as `https://203.0.113.5/calendar-link`, and copy the link it shows into your calendar app. Use this one rather than the link under **Export / Backup**. Anyone who has it can see your calendar, but nothing else.

## Backups and updates

Every week, the server backs up your data and installs updates to the tracker. On Debian it also installs security updates for the server itself. On Fedora, run `sudo dnf upgrade` now and then.

Those backups are on the same server, so you'd lose them if you closed your account. Download a **Full ZIP Backup** from **Export / Backup** now and then, and keep it on your own computer.

## Changing things later

Open the server's console, type `sudo -i` and press Enter, then paste the script again with your changes. Your data stays as it is. Do this to:

- **Change your password.**
- **Use your own domain name.** First point the name at the server's IP address with an A record. Then add this line under the password line: `export TRACKER_DOMAIN='beer.example.com'`
- **Fix the address** if your server's IP address changes.

## How it works

For the curious: [install.sh](hosting/install.sh) installs Docker and runs the tracker behind [Caddy](https://caddyserver.com/), which adds the password and a free HTTPS certificate from Let's Encrypt. The tracker has no login of its own, so its own port is never opened to the internet. Everything is in `/opt/homebrew-tracker` on the server. Everyone who signs in shares the same data.
