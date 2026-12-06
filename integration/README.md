# Repeatable Hyper-V lab tests

This harness is prepared for the existing dedicated Windows lab. It never
connects to the production firewall. Invocation without `-Run` prints a plan
and leaves the VM paused. The full Source suite passed on 2026-12-06, including
uninstall/reinstall and reboot. Native package validation is recorded separately
in TESTING.md and per-run result manifests.

From `C:\WIP\OPNsense`:

```powershell
# Preview only; safe while conserving usage.
.\lab\Invoke-LabTests.ps1

# Explicitly resume the isolated VM and test the current source.
.\lab\Invoke-LabTests.ps1 -Run

# Include Kea/ISC fixture migration, uninstall/reinstall and reboot.
.\lab\Invoke-LabTests.ps1 -Run -Suite Full

# Test a native package already built for the guest's OPNsense release/ABI.
.\lab\Invoke-LabTests.ps1 -Run -Mode Package -Suite Full -PackagePath C:\path\os-dhcp-lease-alert-0.1.1.pkg

# Optionally verify a real version upgrade before running the same checks.
.\lab\Invoke-LabTests.ps1 -Run -Mode Package -Suite Full -PackagePath C:\path\new.pkg -UpgradeFrom C:\path\old.pkg
```

The canonical entry point is `integration/Invoke-LabTests.ps1`. It accepts
`-LabRoot` and `-Python` overrides; the local lab wrapper forwards its arguments.
Use an elevated PowerShell session for Hyper-V operations. Python needs the
existing `lab/python` Paramiko dependencies, `lab/known_hosts` must contain the
verified guest SSH key, and the existing scoped host firewall rules and lab
adapter address `192.168.1.2` must remain configured. The guest uses its isolated
default test login. Guest Python is expected at `/usr/local/bin/python3`.

Before starting, the runner verifies the dedicated VM's ID/path, both expected
NIC MACs, and Internal LAN/Private WAN switch types. It refuses a running VM,
unexpected identity/networking, occupied capture ports or missing host key file.
It does not create VMs, change host networking, restore checkpoints or contact
GitHub. Package mode accepts a local native package; signed repository installation
and wrong-key rejection remain separate checks (`test-repository-trust.py`).

Each explicit live run backs up the previous guest configuration, alert history
and Dnsmasq leases under `/root/codex-lab-runs/<run-id>`, then resets disposable
lease/history data so fixed synthetic MACs can be reused. Source mode replaces
the installed plugin with the current checkout; Package mode replaces it with
the supplied package. This intentionally modifies only the disposable lab.
`-UpgradeFrom` installs the supplied older package first, then checks that the
target package increases the installed version; both hashes/versions are logged.
Backups can include lab configuration: keep them private.

Results, exact host commands, guest commands, source snapshot/package hashes,
captured synthetic mail and output logs are stored outside Git in
`lab/results/<run-id>/`. Old captures cannot satisfy a new run's assertions.
`result.json` records stage success/failure and cleanup errors. The runner saves
its VM and stops its own capture service in `finally`, including test failures.
Forced termination or host shutdown can bypass cleanup: check the VM state then.

Quick covers regressions, actual GUI requests, real Dnsmasq DHCP, silent baseline,
new-device alert, renewal suppression, SMTP failure/retry and service restart.
Full adds runtime Kea/ISC **file fixtures**, uninstall/reinstall history retention
and normal reboot/autostart. Actual Kea/ISC daemons and provider SMTP/TLS remain
outside this suite. No captured mail is forwarded.

Offline validation, without starting the VM:

```powershell
python -B -m unittest discover -s integration -p test_runner.py -q
python -B -m unittest discover -s tests -q
```
