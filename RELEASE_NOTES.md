Email alerts for previously unseen DHCPv4 devices on OPNsense.
Supports Dnsmasq, Kea memfile, and ISC DHCP. Includes persistent history,
SMTP TLS, retry queue, and a settings page.

Version 0.1.2 fixes standalone package compatibility with older OPNsense pkg
readers by using SHA-256 file checksums in the manifest. File permissions and
payloads are preserved; repository catalogues remain signed.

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
