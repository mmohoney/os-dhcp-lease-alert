Email alerts for previously unseen DHCPv4 devices on OPNsense.
Supports Dnsmasq, Kea memfile, and ISC DHCP. Includes persistent history,
SMTP TLS, retry queue, and a settings page.

Version 0.1.3 fixes Automatic backend selection when Dnsmasq provides DNS only
or IPv6 only. Dnsmasq is selected only when enabled with an IPv4 DHCP range,
so an unused Dnsmasq lease database no longer blocks Kea or ISC discovery.
Explicit backend selection and custom lease paths remain available.

The source fix passed appliance tests with real Dnsmasq and real Kea DHCPv4,
including one alert per new device and no duplicates after renewal/restart.
See TESTING.md for exact package validation and remaining coverage limits.

## Install

Choose the `.pkg` matching your OPNsense series and **amd64** architecture.
In a root shell on your OPNsense firewall, install the downloaded file:

```sh
pkg add ./os-dhcp-lease-alert-VERSION-opnsense-SERIES-amd64.pkg
```

Refresh the GUI, open **Services > DHCP Lease Alert**, configure SMTP,
save and send a test, then enable monitoring. Existing active devices are
recorded silently on the initial scan. Later unseen devices generate email.
No repository registration or bootstrap package is needed for this route.

Packages are built using the official OPNsense plugin framework in a temporary
FreeBSD VM. Python tests, PHP lint, shell/XML checks and package payload checks
run before upload. See TESTING.md for executed appliance checks and remaining
coverage limits; this is an experimental prerelease.

Verify the downloaded file against `SHA256SUMS` with `sha256 FILENAME.pkg`.
Checksums detect a mismatched/corrupt download; these release files do not
establish a trusted signed package repository. Download only from the project
release you trust. This route uses a local `pkg add` and does not change package
signature verification settings.

For upgrades, download the next matching version and use `pkg add -f ./FILE.pkg`.
For removal, use `pkg delete os-dhcp-lease-alert`. Settings and device history
are retained. Remove an existing manual source installation with its
`uninstall.sh` before switching to the package.
