# Install from the signed repository

Repository: https://github.com/mmohoney/os-dhcp-lease-alert
Package hosting: https://mmohoney.github.io/os-dhcp-lease-alert/

GitHub Actions builds both OPNsense 26.1 and 26.7 packages (amd64), generates
and verifies signed catalogues, and publishes them through GitHub Pages.
No self-hosted runner, home server, or SSH access is used by this workflow.
The signing key is stored in the GitHub Actions secret REPO_SIGNING_KEY.
The public verification key is also committed as repo.pub for comparison.

After a successful Pages deployment, install the bootstrap package matching
your firewall. Substitute 14 and 26.1, or 15 and 26.7, as appropriate:

```sh
fetch https://mmohoney.github.io/os-dhcp-lease-alert/FreeBSD:15:amd64/26.7/os-dhcp-lease-alert-repo-0.1.2.pkg
pkg add ./os-dhcp-lease-alert-repo-0.1.2.pkg
pkg update -f -r dhcpleasealert
pkg install -r dhcpleasealert os-dhcp-lease-alert
```

Refresh System > Firmware > Plugins. Open Services > DHCP Lease Alert,
configure SMTP, send a test email, then enable monitoring. Existing active
leases are recorded silently on the first successful scan.

The initial bootstrap package establishes trust; obtain it from this project
and verify its public key against repo.pub. Subsequent repository downloads
are checked against that public key by pkg. No signature checks are disabled.

The hosted workflow runs on pushes to main, manual dispatch, and version tags.
A tag matching PLUGIN_VERSION also publishes an experimental GitHub Release
with downloadable standalone packages. Updating the version and publishing a
new build makes the update available through the registered repository.

Source checks and package builds do not establish live firewall compatibility.
Use a lab firewall for initial service, GUI and email validation. Nothing is
installed on your firewall by the GitHub build or Pages deployment.

The advanced self-hosted workflow remains optional in PUBLISHING.md.
