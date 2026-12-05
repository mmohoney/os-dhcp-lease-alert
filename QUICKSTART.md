# Simple GitHub build and installation

No build server, self-hosted runner, SSH secrets, signing keys, or GitHub Pages
setup is required. The prepared workflow uses a temporary FreeBSD VM on a
standard GitHub-hosted Ubuntu runner.

1. When back at your computer, log into GitHub and publish this directory as
   the root of a **public** repository named `os-dhcp-lease-alert`.
2. Open **Actions > Build installable package (free hosted runner)**. It runs
   automatically when `main` changes, or choose **Run workflow**.
3. Download the artifact matching your firewall's series. Extract the ZIP to
   obtain its `.pkg`. Builds currently target OPNsense 26.1/FreeBSD 14 and
   OPNsense 26.7/FreeBSD 15, both amd64. These targets are build configurations,
   not a claim of successful live testing on those releases.
4. Copy the `.pkg` to the firewall and install in a root shell:

   ```sh
   pkg add ./os-dhcp-lease-alert-VERSION-opnsense-SERIES-amd64.pkg
   ```

5. Refresh the GUI, open **Services > DHCP Lease Alert**, configure email,
   send a test, and enable monitoring.

For a public download link that doesn't require visitors to log into Actions,
push a version tag matching `PLUGIN_VERSION`, for example `v0.1.0`. The workflow
builds both target packages and publishes an **experimental GitHub prerelease**
with the packages, checksums and installation instructions. GitHub supplies the
workflow token automatically; no personal access token secret is required.

Standard hosted runner compute is free for public repositories. Artifact
storage has a separate allowance; these small package artifacts expire after
five days and VM caching is disabled. Private repositories consume the account's
included Actions allowance. Keep account spending controls in place if you
want to prevent paid overages.

The first workflow run cannot be tried until the source is on GitHub. Native
package creation and live OPNsense installation remain unverified until those
runs and lab tests succeed. The action builds the package without connecting
to your firewall. Nothing is automatically installed on it.

The signed repository/Pages workflow in PUBLISHING.md is optional and more
involved. It is not needed for this first install. A future hosted signed
repository can use one repository signing-key secret if automatic plugin
updates are desired.

References:
- https://docs.github.com/en/billing/concepts/product-billing/github-actions
- https://github.com/vmactions/freebsd-vm
- https://github.com/opnsense/plugins
