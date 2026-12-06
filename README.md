# DHCP Lease Alert for OPNsense

An independent, experimental plugin that emails when a previously unseen
**DHCPv4 device** receives a lease. Includes a settings page under
**Services > DHCP Lease Alert**. Appliance testing uses an isolated OPNsense lab
VM; no production firewall has been accessed. See [TESTING.md](TESTING.md) for
executed checks and remaining coverage limits.

## Easiest installation: GitHub-built package

The [quick start](QUICKSTART.md) describes the new hosted build: publish the
source to GitHub, let Actions create the `.pkg`, then install that downloaded
file. No self-hosted runner or build VM is needed. Hosted builds for OPNsense 26.1
and 26.7, signed catalogue verification, and GitHub Pages deployment passed.
Isolated OPNsense appliance test results are recorded in TESTING.md. The manual source installer and advanced
signed-repository instructions below remain available.

## Behavior

- Dnsmasq, Kea's standard persistent memfile database, and legacy ISC DHCP.
- Automatic selection follows enabled servers in `config.xml`; an explicit
  backend selection and file path overrides are also available.
  Dnsmasq is selected automatically only when enabled with an IPv4 DHCP range;
  DNS-only and IPv6-only configurations do not block other DHCP backends.
- The first successful scan silently records all currently active devices.
  Subsequent discoveries generate email, grouped into batches of up to 100.
- Identity is the MAC address, with a DHCP client identifier fallback when
  available. The same MAC remains known across DHCP backend migrations,
  lease renewals, IP changes, service restarts and firewall reboots.
- Device history and the persistent outgoing queue live in
  `/conf/dhcpleasealert/state.json`. They are not automatically pruned.
- Polls every 30 seconds by default (configurable from 10 to 3600). SMTP or
  parsing failures use exponential backoff, capped at 15 minutes.
- SMTP STARTTLS and implicit TLS verify certificates and hostnames using the
  firewall's system trust store. Plain SMTP is available for an unauthenticated
  relay. SMTP credentials cannot be used without TLS.
- Failed messages remain queued, including when the DHCP database becomes
  unavailable. Delivery is **at least once**: SMTP acceptance followed by a
  crash before the state save can cause a duplicate. Partial recipient failures
  retry the batch, so recipients that already accepted it may see it again.
- Reads lease databases without changing DHCP settings or lease files.

This detects a device's first observed DHCP lease, not each network connection.
Known devices reconnecting will not generate alerts. MAC randomization can make
one device appear new again. Reservations count when an actual lease is present.
IPv6, static-IP-only devices, remote DHCP servers, and Kea SQL databases are
outside this release. A short-lived lease that appears and disappears between
successful polls can be missed. HA nodes maintain independent device history.

## Install the source release

This archive is a source release with a manual installer, **not a prebuilt
FreeBSD `.pkg`**, and will not appear as a managed package in Firmware > Plugins.
Use a lab firewall first. Save a configuration backup before installing.

1. Copy `os-dhcp-lease-alert-0.1.3.tar.gz` to the OPNsense firewall yourself.
2. In a root shell on that firewall:

   ```sh
   tar -xzf os-dhcp-lease-alert-0.1.3.tar.gz
   cd os-dhcp-lease-alert
   sh validate.sh
   sh install.sh
   ```

3. Refresh the GUI and open **Services > DHCP Lease Alert**. If necessary,
   log out and back in to refresh the menu. Administrators have access;
   delegated users need the `Services: DHCP Lease Alert` privilege, which allows
   changing SMTP credentials.
4. Set the SMTP hostname, port, sender and recipients. Use an SMTP app password
   if your mail provider requires one. Save with monitoring disabled, then
   select **Send test using saved settings**.
5. Select **Enable monitoring**, leave backend on **Automatic**, and save.
   Existing active leases are baselined silently on the first successful poll.
6. After a successful initial scan, connect a device whose MAC has never been
   observed by the plugin. Expect an alert after the next poll and SMTP delivery.

The installer copies only this plugin's files into `/usr/local`, reloads
configd, and starts the plugin's monitor. Reloading configd is necessary to
register the new actions. No DHCP daemon is restarted. SMTP settings are stored
in `/conf/config.xml`, including the password; treat firewall configuration
exports as sensitive.

The monitor remains running while disabled, but does not scan or send queued
alerts until enabled. The test-email button works while disabled and uses only
saved settings. Settings and errors use OPNsense's normal authenticated GUI and
system logging. No third-party Python packages are required.

### Build a managed OPNsense package

On a matching OPNsense/FreeBSD build environment, place the plugin directory
under an OPNsense plugins checkout as `net/dhcp-lease-alert`:

```sh
cd /path/to/plugins/net/dhcp-lease-alert
make package
```

The Makefile uses the upstream `../../Mk/plugins.mk`. Set `PLUGIN_MAINTAINER`
to your real maintainer address before distributing a managed package. Build
and test against your target OPNsense release; the Windows source release does
not establish binary package compatibility. The bundled package lifecycle hooks
start/stop the monitor and reload configd. Do not mix manual and package-managed
installations; uninstall the manual files before switching to a package.

## Migration and backups

Keep `/conf/dhcpleasealert/` when switching between ISC, Dnsmasq and Kea.
Automatic mode follows the newly enabled server, and a known MAC will stay
known. When restoring settings to a replacement firewall, separately restore
this directory with root ownership and permissions `700` for the directory and
`600` for its files. The normal OPNsense XML backup contains plugin settings,
**not** its separate device history. RAM-backed `/var` does not erase history.

The plugin reads these defaults:

| Backend | Lease database |
| --- | --- |
| Dnsmasq | `/var/db/dnsmasq.leases` |
| Kea | `/var/db/kea/kea-leases4.csv`, plus `.2`, `.1` or `.completed` journals |
| ISC | `/var/dhcpd/var/db/dhcpd.leases` |

Automatic mode requires every selected enabled backend's database to be
readable before a discovery scan is committed. Disable obsolete servers in
OPNsense, or select a backend explicitly. Missing files and corrupt history
never silently create a new baseline. Empty, readable lease databases do count
as a successful initial scan.

To deliberately record a fresh baseline, disable monitoring, stop the monitor,
move `state.json` to a backup filename, restart, and re-enable monitoring. This
also discards any queued alerts from the active history. Keep the previous
history if you want to preserve what is known.

## Troubleshooting and validation

```sh
service dhcpleasealert status
configctl dhcpleasealert restart
configctl dhcpleasealert test
```

Look for `dhcpleasealert` in the system log. Errors report the exception class
without logging credentials, server responses or client names. Check selected
DHCP backend, file paths, DNS resolution, SMTP port, certificate trust, mail
provider authentication and outbound connectivity. A test success means the
SMTP server accepted the email; check spam filtering if it is not delivered.
The GUI's save confirmation means restart was requested; verify service status
if monitoring does not begin.

`sh validate.sh` runs PHP lint, shell syntax checks, XML/configd checks, and the
Python regression suite on OPNsense. During development, 27 Python tests passed
on Windows, covering all three parsers, rotation, expiry, renewals, migration,
initial baselining, SMTP retry persistence, certificate verification, partial
delivery failures and automatic backend selection. TESTING.md records appliance
service/GUI request checks and real DHCP with locally captured SMTP. Visual GUI
review and real mail-provider delivery remain coverage gaps.

For acceptance testing on a lab firewall:

1. Confirm the settings page requires login and the correct privilege.
2. Save, test SMTP, enable monitoring, and confirm existing devices stay silent.
3. Obtain a lease using a new MAC; confirm one email with IP, identity and hostname.
4. Renew and change the IP using the same MAC; confirm no additional alert.
5. Interrupt SMTP, discover another device, restart the monitor, restore SMTP,
   and confirm the pending notification is delivered.
6. Migrate the same MAC between DHCP backends and reboot; confirm no repeat alert.
7. Confirm disabling stops notifications and uninstall stops the process.

## Uninstall

For the manual installation, run `sh uninstall.sh` from the extracted directory.
For a managed package, use `pkg delete os-dhcp-lease-alert` instead.
Both retain settings and `/conf/dhcpleasealert/` for reinstall or migration.

## Upstream references

- [OPNsense plugin build framework](https://github.com/opnsense/plugins/blob/master/Mk/plugins.mk)
- [OPNsense Dnsmasq documentation](https://docs.opnsense.org/manual/dnsmasq.html)
- [OPNsense Kea documentation](https://docs.opnsense.org/manual/kea.html)
- [Kea lease-file cleanup and recovery order](https://kea.readthedocs.io/en/latest/arm/lfc.html)

License: BSD-2-Clause.

For the signed GitHub Pages package repository and bootstrap package, see
[PUBLISHING.md](PUBLISHING.md). The hosted signed repository is live at
https://mmohoney.github.io/os-dhcp-lease-alert/. The optional advanced workflow
still supports a separate build VM; it is not required for normal publishing.
