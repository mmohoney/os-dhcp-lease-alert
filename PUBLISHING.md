# Optional: self-hosted signed package repository

For the simpler GitHub-hosted package download, use [QUICKSTART.md](QUICKSTART.md).
The self-hosted infrastructure below is not needed for that route.

Prepared locally: source-check workflow, manually triggered package-build and
Pages-deploy workflow, signed catalogue builder, and generated bootstrap package
`os-dhcp-lease-alert-repo`. Nothing is published until GitHub and the build VM
are configured and the publish workflow is run successfully.

## Prerequisites

Use a **dedicated OPNsense build VM**, not the production firewall. Match its
OPNsense series and architecture to your firewall. Install Git and ensure PHP,
Python 3, OpenSSL, make and pkg are available. The build never installs the
generated plugins; it stages packages in a temporary directory. Upstream make
may install dependencies if future versions declare them.

The package build workflow runs on a dedicated self-hosted **Linux** Actions
runner, labeled `opnsense-build`, and uses SSH to the VM over your network.
A native FreeBSD GitHub runner is not required. The runner and build VM are
separate from the production firewall. SSH host-key verification is mandatory.
The Pages deployment job runs on GitHub's hosted Ubuntu runner and only receives
the public repository artifact; it does not need access to your network.

## One-time setup

1. Create a GitHub repository from this directory. It must be the repository
   root so `.github/workflows/` is recognized. A public Pages site is needed for
   unauthenticated pkg downloads; GitHub plan eligibility varies for private
   source repositories.
   In **Settings > Actions > Runners > New self-hosted runner**, choose Linux
   and follow GitHub's generated registration commands on your dedicated Linux
   build-runner VM. Assign it the custom label `opnsense-build`. Install Python
   3, Git, OpenSSH client, Bash and tar there. Run the runner as an unprivileged
   service account. The workflow deliberately has no pull-request trigger for
   builds using the SSH/signing infrastructure.
2. On the build VM, as the dedicated build account, generate the repository
   signing key once:

   ```sh
   umask 077
   mkdir -p "$HOME/.config/dhcpleasealert"
   openssl genrsa -out "$HOME/.config/dhcpleasealert/repo.key" 3072
   openssl rsa -in "$HOME/.config/dhcpleasealert/repo.key" -pubout > "$HOME/.config/dhcpleasealert/repo.pub"
   ```

   Back up this key securely. Keep it on the VM, outside the source checkout.
   Reusing the same key allows existing firewalls to verify future updates.
3. Enable GitHub Pages with **GitHub Actions** as the publishing source.
4. Create the GitHub environment `package-build`. Restrict it to your default
   branch and trusted maintainers. Add these environment secrets:

   | Secret | Value |
   | --- | --- |
   | `BUILD_HOST` | Build VM hostname or IPv4 address, reachable from the runner |
   | `BUILD_USER` | Build account owning the signing key |
   | `BUILD_SSH_KEY` | SSH private key authorized for that build account |
   | `BUILD_KNOWN_HOSTS` | Verified OpenSSH known_hosts entry for the VM |

   Enter secrets in GitHub settings, never in chat or source files. Verify the
   VM's SSH fingerprint through its console before trusting a known_hosts entry.
5. Set repository variables:

   | Variable | Example |
   | --- | --- |
   | `PACKAGE_BASE_URL` | `https://YOUR-ACCOUNT.github.io/os-dhcp-lease-alert` |
   | `PACKAGE_MAINTAINER` | Your actual maintainer email |

6. Run **Source checks**. Then manually run **Build signed package repository**,
   providing the target series and a full commit SHA from `opnsense/plugins`
   appropriate for that series. Do not blindly use the development branch for
   an older firewall.

The publish workflow targets `[self-hosted, linux, opnsense-build]`; it will
queue until a runner with all three labels is online. Do not install the Actions
runner on the production firewall. Use environment branch restrictions to
limit which trusted source can access the build VM and signing service.

The build runs PHP lint, shell syntax, XML/configd checks and Python tests on
the VM, creates both packages, signs the catalogue, then verifies it using an
isolated pkg database. Only public packages, catalogue files, public key and
build metadata are copied to GitHub. The private signing key stays on the VM.
The workflow does not install or runtime-test the service/GUI; that still needs
the lab acceptance tests in README.md.

Publishing currently supports **one target series/architecture per site**.
Each successful deployment replaces the site with that target's repository.
Do not use this workflow unchanged to maintain multiple concurrent targets.
Temporary source builds remain under `/tmp/dhcpleasealert-ci.*` on the build VM
for inspection; remove those verified temporary directories periodically.

## Initial installation on the firewall

After a successful deployment, download the
`os-dhcp-lease-alert-repo-VERSION.pkg` file from the published ABI/series path.
For example, the shape of the URL is:

```text
https://YOUR-ACCOUNT.github.io/os-dhcp-lease-alert/FreeBSD:MAJOR:amd64/SERIES/os-dhcp-lease-alert-repo-VERSION.pkg
```

Use `build.json` at the site root to find the actual ABI and version. Verify
the initial bootstrap package through a trusted channel before `pkg add`;
the repository's own signing key is not yet trusted during that first install.
The GitHub Actions artifact supplies the same package for comparison. On a lab
firewall, install the downloaded bootstrap package and then the main plugin:

```sh
pkg add ./os-dhcp-lease-alert-repo-VERSION.pkg
pkg update -f -r dhcpleasealert
pkg install -r dhcpleasealert os-dhcp-lease-alert
```

The bootstrap installs the public key and repository template. OPNsense's
firmware repository hook regenerates its config using the current series;
future upgrades therefore select a matching series rather than silently
using an older repository. A package for the new series must be published
before upgrading. It does not replace OPNsense's official repository.

Refresh **System > Firmware > Plugins** to manage the plugin. Validate service
startup and real email delivery before relying on it. For updates, increment
`PLUGIN_VERSION`, pass checks, build and republish with the same signing key.

## Local VM build without Actions

```sh
python3 tools/build_repository.py \
  --series YOUR-SERIES \
  --plugins-ref FULL-UPSTREAM-COMMIT-SHA \
  --base-url https://YOUR-ACCOUNT.github.io/os-dhcp-lease-alert \
  --maintainer YOU@example.com \
  --key "$HOME/.config/dhcpleasealert/repo.key" \
  --output /absolute/path/to/new-site-directory
```

Publish the resulting directory as the Pages artifact. The output path must
not exist. Never disable package signature verification to work around an
incorrect key or catalogue.
