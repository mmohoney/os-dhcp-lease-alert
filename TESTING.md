# Isolated appliance validation

Validated on 2026-12-05 and 2026-12-06 using the same Hyper-V Generation 1 VM running
OPNsense 26.7 amd64 from its own UFS disk. No production firewall was accessed.
The WAN had no uplink; the LAN connected only the guest and its test host.

## Latest published package: 0.1.3

Hosted build and signed Pages deployment
[47678279876](https://github.com/mmohoney/os-dhcp-lease-alert/actions/runs/47678279876)
passed for both 26.1 and 26.7 amd64, from source commit `7b86fb0`.
Source checks also passed. The exact hosted 26.7 artifact passed the full
Package suite in run `20261206T172202Z-8cb9897c` (all 13 stages): native upgrade
from the previously validated 0.1.2 package, checksum verification, bootstrap,
signed repository installation and wrong-key rejection, GUI/SMTP, real Dnsmasq
discovery/renewal, SMTP outage/restart/recovery, Kea/ISC fixtures, retained history
after uninstall/reinstall, and reboot/autostart without duplicate notifications.

Main 0.1.3 package SHA-256:
`593c18643f4b4724d633a81340c28db803634a5aa6eb5588a0da54311853ccd5`.
The public HTTPS package, bootstrap, `packagesite.pkg`, `data.pkg` and
`meta.conf` matched the downloaded workflow artifacts byte for byte. The guest
used the signed local mirror; guest internet access to Pages was not tested.
Source mode's prior manual installation was removed with the plugin uninstaller
before switching to package installation. Only test harness/docs changed locally
after the build; the plugin payload was installed directly from the artifact.

The same unmodified artifact also passed Package/DnsOnly run
`20261206T172558Z-5458bcc3` (all eight stages), exercising a real Kea lease while
Dnsmasq served DNS only. Automatic selected only Kea, one discovery email was
captured, and renewal plus monitor restart generated no duplicate. Temporary
settings were restored and the test Kea process stopped. After both runs, the
VM was Saved with zero assigned RAM and owned capture services had stopped.
The VM retains the native 0.1.3 package. The clean-install release test below,
26.1 appliance validation and real mail-provider delivery remain unexecuted.

## Executed successfully

- Installed the repository bootstrap package on the actual appliance.
- Downloaded the published catalogue and packages to a local lab-only mirror;
  the guest verified the signed catalogue with the bootstrap public key.
- Installed the main plugin through `pkg install -r dhcpleasealert` from that
  mirror. This retained signature checking; it did not exercise guest internet
  access to GitHub Pages.
- Authenticated to the actual settings page, saved SMTP settings, invoked the
  test-email action twice and captured both messages locally.
- Verified unique Message-IDs for those two test messages after the 0.1.1 fix.
- A real synthetic client obtained a DHCP lease from Dnsmasq. The monitor
  recorded it silently on initial enable.
- A new client obtained a lease and generated one captured alert. Requesting
  a lease again using the same MAC did not generate another alert.
- A deliberate SMTP 451 response retained the discovery in the outgoing queue.
  Restarting the monitor preserved it; recovery delivered it and cleared the queue.
- Uninstalled/reinstalled the plugin, verifying the stopped service, retained
  history, successful restart, package checksums and no duplicate alerts.
- Rebooted normally: the monitor started automatically, retained its device
  history and did not send duplicate alerts.
- Kea/ISC file fixtures generated alerts for unseen devices and suppressed
  known devices across backend changes.
- All 24 regression tests, 9 offline harness checks, structure checks and workflow
  lint passed. Both hosted 26.1/26.7 package builds and Pages deployment succeeded.

## Historical published 0.1.2 package validation

The final full Package run installed the exact hosted **0.1.2 / 26.7 amd64**
artifact, including the bootstrap and signed repository installation. It also
verified explicit rejection of an unrelated key and absence of queryable packages
from the rejected catalogue. No signature verification setting was disabled.
GitHub Pages served byte-identical main/bootstrap packages and catalogue metadata.

- Hosted build/deployment: [47663274124](https://github.com/mmohoney/os-dhcp-lease-alert/actions/runs/47663274124).
- Main package SHA-256: `bd7998964506432a425add09f2cc42f2b6e1e93308258bdf824834770178f9ca`.
- Full source run: `20261206T143859Z-8f1fe2c2`.
- Full published-package/repository run: `20261206T145820Z-3e67a348` (all 13 stages passed).

An earlier full run upgraded checksum-normalized local 0.1.0/0.1.1 fixtures.
The final run upgraded the normalized 0.1.1 fixture to the unmodified hosted 0.1.2
package. Older fixture packages were transformed locally for compatibility;
they were not published. Upgrade setup resets disposable test history; separate
uninstall/reinstall and reboot stages verify retention with populated history.

## Fixes found by appliance testing

Version 0.1.0's daemon supervisor inherited the installing command's standard
streams. An SSH package-install command therefore appeared to hang even after
installation completed. Version 0.1.1 adds `daemon -f`; real service start and
status commands then returned successfully in the guest.

The test-email Message-ID issue identified in local review is also fixed in
0.1.1, with a regression test. Initial runtime checks used a patched 0.1.0
installation; the later full runs used native packages as described above.

Standalone installation exposed a pkg 2.3.1 compatibility problem: its
[object-form file reader](https://github.com/freebsd/pkg/blob/2.3.1/libpkg/pkg_manifest.c#L544)
accepts only 64-character checksums, whereas the hosted builder emitted longer
versioned BLAKE2 sums. Diagnostic output showed NULL file checksums followed by
a pkg crash. Version 0.1.2 normalizes checksums to SHA-256, preserving native
payload paths/permissions before catalogues are signed. Actual installation and
`pkg check -s` then passed.

The wrong-key helper initially treated a zero exit status as acceptance. This
pkg version reports an invalid signature and removes the catalogue while still
returning zero. The test now uses a fresh database, checks explicit signature
rejection, and queries the resulting catalogue to establish that it is unusable.

## Repeatable harness

See [integration/README.md](integration/README.md) for the single-command Source
and Package suites. Each run uses separate captures, backs up/reset lab data,
logs commands/results and saves the VM on completion or failure. Full Source and
Package suites have both passed on the existing VM. Per-run results/captures,
command logs and guest state backups remain outside the Git checkout. The final
VM is Saved with zero assigned RAM; host capture services have stopped.

## Coverage limits

The capture SMTP service used a lab-only unauthenticated relay, not a commercial
mail provider. TLS certificate verification is covered by regression tests;
provider-specific authentication and delivery are not established by this lab.
Kea and ISC parsers have regression coverage. The original full suites used
file fixtures; the subsequent source regression below also exercised a real
Kea DHCPv4 server. The actual ISC server remains untested. GUI form requests
were tested programmatically; visual layout has not been browser-reviewed.
The actual appliance tested was 26.7; 26.1 has hosted build/static/regression
coverage only. Guest internet access to GitHub Pages was not exercised: the
isolated guest used a signed local mirror, and the host separately verified the
published HTTPS files against the exact hosted artifacts.

## Automatic backend fix: source appliance regression, 2026-12-06

Tested the uncommitted local source fix on the existing isolated OPNsense 26.7
VM, without rebuilding or reinstalling OPNsense and without publishing changes.
This validates the source installation, not a new hosted package artifact.

- Source/Quick run `20261206T170616Z-1e700bca` passed all nine stages: current
  source installation, authenticated GUI/SMTP, real Dnsmasq baseline/discovery,
  renewal suppression, SMTP rejection/recovery and monitor restart.
- Source/DnsOnly run `20261206T171159Z-44e9122e` passed all eight stages. Dnsmasq
  ran without DHCP ranges while the installed Kea 3.0.3 server supplied a real
  lease to synthetic MAC `02:00:00:26:07:31`. Automatic mode selected only Kea
  despite the deliberately absent unused Dnsmasq lease path. One email identified
  Kea as the backend; a renewed lease and monitor restart produced no duplicate.
  The test used a temporary standalone Kea configuration, not Kea GUI provisioning.
- Temporary DHCP/plugin settings were restored, the test Kea process stopped,
  capture services stopped and the VM returned to Saved with zero assigned RAM.
- 27 plugin regressions, 10 offline harness checks, source structure and Python/
  PowerShell parsing passed. Detailed results/captures remain under the local
  `lab/results/<run-id>/` directories outside Git.

The first DnsOnly attempt (`20261206T170916Z-dd18febb`) failed in test setup:
the installed Kea build restricts lease paths to `/var/db/kea`, and the cleanup
helper initially rejected an already-stopped monitor. Settings were restored
with the corrected helper; the successful run used a unique lease filename
under the required directory and tolerant monitor-stop handling. No plugin
code change was needed for these harness corrections.

Repeat the small checks from the workspace root:

```powershell
.\lab\Invoke-LabTests.ps1 -Run
.\lab\Invoke-LabTests.ps1 -Run -Suite DnsOnly
```

## Planned clean-install release test (not yet executed)

Keep the existing saved VM for fast regressions. Before a broader release,
create a separate disposable VM from a verified official OPNsense installer,
using the same isolated Internal LAN and disconnected Private WAN pattern.
Record the installer hash, release/ABI, VM identity and network adapters.
Install OPNsense onto a new disk without restoring the development config or
copying plugin history, packages or manually patched plugin files. A pristine
checkpoint taken before the first plugin installation can speed later repeats;
it tests installation from clean state, while a new OS installation also tests
the provisioning procedure.

Build the final package separately on the hosted builder and record its source
commit, package hash and manifest. Transfer that exact artifact, its bootstrap
and signed catalogue to the isolated test mirror. Verify required dependencies
are supplied by the stock OS or matching official packages; do not preinstall
them silently to make the plugin install pass. Keep catalogue signature and
package checksum verification enabled.

Exercise clean installation, authenticated GUI access, SMTP capture, silent
first baseline, real new-device alerts, renewals, SMTP outage/retry, monitor
restart, reboot/autostart, uninstall/reinstall and history retention. Include
DNS-only Dnsmasq plus real Kea, ordinary Dnsmasq DHCPv4, and real ISC where the
target release supports it. Use separate clean states for each supported target
release (26.1 and 26.7); log unsupported backend combinations explicitly.
Provider-specific SMTP/TLS delivery remains a separate acceptance check.

Implementation follow-up: provision the clean VM independently, then extend
the runner to accept an explicit lab profile with that VM's fixed ID/path,
expected switch types/NICs, guest address and verified SSH host key. The current
runner deliberately accepts only the existing regression VM, so it cannot be
pointed at another guest by changing just its name. Use separate captures and
results, preserve the existing regression VM, stop owned services in finally,
and save or shut down the clean VM after testing. Do not add automatic OS
reinstallation or checkpoint restoration to the ordinary Quick suite.
