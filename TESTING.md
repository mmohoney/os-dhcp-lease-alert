# Isolated appliance validation

Validated on 2026-12-05 and 2026-12-06 using the same Hyper-V Generation 1 VM running
OPNsense 26.7 amd64 from its own UFS disk. No production firewall was accessed.
The WAN had no uplink; the LAN connected only the guest and its test host.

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

## Exact published package validated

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
Kea and ISC parsers have regression coverage, but the actual Kea/ISC DHCP server
daemons have not yet been exercised by these appliance tests. GUI form requests
were tested programmatically; visual layout has not been browser-reviewed.
The actual appliance tested was 26.7; 26.1 has hosted build/static/regression
coverage only. Guest internet access to GitHub Pages was not exercised: the
isolated guest used a signed local mirror, and the host separately verified the
published HTTPS files against the exact hosted artifacts.
