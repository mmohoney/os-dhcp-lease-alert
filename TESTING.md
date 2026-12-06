# Isolated appliance validation

Validated on 2026-12-05 using a dedicated Hyper-V Generation 1 VM running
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
- All 23 regression tests and structure checks passed locally.

## Fixes found by appliance testing

Version 0.1.0's daemon supervisor inherited the installing command's standard
streams. An SSH package-install command therefore appeared to hang even after
installation completed. Version 0.1.1 adds `daemon -f`; real service start and
status commands then returned successfully in the guest.

The test-email Message-ID issue identified in local review is also fixed in
0.1.1, with a regression test. The runtime checks above used the installed 0.1.0
package plus these two patched files. A normal reboot subsequently verified
autostart, history retention and no duplicate alerts. Runtime Kea/ISC file
fixtures also passed, including suppression of known devices across migration.
Actual native 0.1.1 package upgrade and uninstall/reinstall remain pending.

## Repeatable harness

See [integration/README.md](integration/README.md) for the single-command Source
and Package suites. Each run uses separate captures, backs up/reset lab data,
logs commands/results and saves the VM on completion or failure. Offline runner
checks pass; its first orchestrated live execution is pending. Preparing the
harness did not resume the saved VM or run additional appliance tests.

## Coverage limits

The capture SMTP service used a lab-only unauthenticated relay, not a commercial
mail provider. TLS certificate verification is covered by regression tests;
provider-specific authentication and delivery are not established by this lab.
Kea and ISC parsers have regression coverage, but the actual Kea/ISC DHCP server
daemons have not yet been exercised by these appliance tests. GUI form requests
were tested programmatically; visual layout has not been browser-reviewed.
