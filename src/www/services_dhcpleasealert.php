<?php
// SPDX-License-Identifier: BSD-2-Clause
require_once('guiconfig.inc');
$defaults = [
    'enabled' => '0', 'backend' => 'auto', 'interval' => '30',
    'smtp_host' => '', 'smtp_port' => '587', 'tls' => 'starttls',
    'username' => '', 'password' => '', 'sender' => '', 'recipients' => '',
    'dnsmasq_path' => '/var/db/dnsmasq.leases',
    'kea_path' => '/var/db/kea/kea-leases4.csv',
    'isc_path' => '/var/dhcpd/var/db/dhcpd.leases',
];
$pconfig = array_merge($defaults, $config['dhcpleasealert'] ?? []);
$input_errors = [];
$notice = '';
if ($_SERVER['REQUEST_METHOD'] === 'POST') {
    if (isset($_POST['test'])) {
        $notice = configd_run('dhcpleasealert test');
    } else {
        $oldPassword = $pconfig['password'];
        foreach ($defaults as $key => $value) {
            if ($key !== 'password') {
                $pconfig[$key] = is_string($_POST[$key] ?? null) ? trim($_POST[$key]) : '';
            }
        }
        $pconfig['enabled'] = isset($_POST['enabled']) ? '1' : '0';
        $newPassword = is_string($_POST['password'] ?? null) ? $_POST['password'] : '';
        $pconfig['password'] = isset($_POST['clear_password']) ? '' : ($newPassword !== '' ? $newPassword : $oldPassword);
        if (!in_array($pconfig['backend'], ['auto', 'dnsmasq', 'kea', 'isc'], true)) {
            $input_errors[] = gettext('Invalid DHCP backend.');
        }
        if (!ctype_digit($pconfig['interval']) || (int)$pconfig['interval'] < 10 || (int)$pconfig['interval'] > 3600) {
            $input_errors[] = gettext('Poll interval must be 10 to 3600 seconds.');
        }
        if (!ctype_digit($pconfig['smtp_port']) || (int)$pconfig['smtp_port'] < 1 || (int)$pconfig['smtp_port'] > 65535) {
            $input_errors[] = gettext('Invalid SMTP port.');
        }
        if (!in_array($pconfig['tls'], ['starttls', 'ssl', 'plain'], true)) {
            $input_errors[] = gettext('Invalid SMTP transport.');
        }
        if ($pconfig['tls'] === 'plain' && ($pconfig['username'] !== '' || $pconfig['password'] !== '')) {
            $input_errors[] = gettext('SMTP authentication requires TLS.');
        }
        if ($pconfig['enabled'] === '1') {
            foreach (array_merge([$pconfig['sender']], explode(',', $pconfig['recipients'])) as $address) {
                if (!filter_var(trim($address), FILTER_VALIDATE_EMAIL)) {
                    $input_errors[] = gettext('Enter valid sender and comma-separated recipient addresses.');
                    break;
                }
            }
            if ($pconfig['smtp_host'] === '' || preg_match('/[\s\/\x00]/', $pconfig['smtp_host'])) {
                $input_errors[] = gettext('Enter an SMTP hostname or IP address.');
            }
        }
        foreach (['dnsmasq_path', 'kea_path', 'isc_path'] as $key) {
            if (!str_starts_with($pconfig[$key], '/') || preg_match('/[\r\n\x00]/', $pconfig[$key])) {
                $input_errors[] = gettext('Lease paths must be absolute file paths.');
                break;
            }
        }
        if (!$input_errors) {
            $config['dhcpleasealert'] = $pconfig;
            write_config('Updated DHCP Lease Alert settings');
            configd_run('dhcpleasealert restart');
            $notice = gettext('Settings saved. Monitor restart requested.');
        }
    }
}
$pgtitle = [gettext('Services'), gettext('DHCP Lease Alert')];
include('head.inc');
function dla_escape($value) { return htmlspecialchars((string)$value, ENT_QUOTES, 'UTF-8'); }
if ($input_errors) { print_input_errors($input_errors); }
if ($notice !== '') { ?><div class="alert alert-info"><?=dla_escape($notice)?></div><?php }
?>
<section class="page-content-main">
<div class="content-box col-xs-12">
<p>Emails when a previously unseen DHCPv4 device appears. The first successful scan records existing devices silently.
Device history survives DHCP server migrations. Renewals and IP changes do not trigger repeat alerts.</p>
<form method="post">
<table class="table table-striped">
<tr><th>Enable monitoring</th><td><input type="checkbox" name="enabled" value="1" <?=$pconfig['enabled'] === '1' ? 'checked' : ''?>></td></tr>
<?php
$choices = [
    'backend' => ['DHCP server', ['auto' => 'Automatic (enabled servers)', 'dnsmasq' => 'Dnsmasq', 'kea' => 'Kea (memfile)', 'isc' => 'ISC DHCP']],
    'tls' => ['SMTP transport', ['starttls' => 'STARTTLS (usually 587)', 'ssl' => 'Implicit TLS (usually 465)', 'plain' => 'Plain SMTP relay (no authentication)']],
];
$labels = ['interval' => 'Poll interval (seconds)', 'smtp_host' => 'SMTP server', 'smtp_port' => 'SMTP port',
    'username' => 'SMTP username', 'sender' => 'Sender email', 'recipients' => 'Recipient emails (comma-separated)',
    'dnsmasq_path' => 'Dnsmasq lease file', 'kea_path' => 'Kea lease file', 'isc_path' => 'ISC lease file'];
foreach (['backend', 'interval', 'smtp_host', 'smtp_port', 'tls', 'username', 'sender', 'recipients', 'dnsmasq_path', 'kea_path', 'isc_path'] as $key): ?>
<tr><th><?=dla_escape($choices[$key][0] ?? $labels[$key])?></th><td>
<?php if (isset($choices[$key])): ?>
<select class="form-control" name="<?=dla_escape($key)?>">
<?php foreach ($choices[$key][1] as $value => $label): ?>
<option value="<?=dla_escape($value)?>" <?=$pconfig[$key] === $value ? 'selected' : ''?>><?=dla_escape($label)?></option>
<?php endforeach; ?></select>
<?php else: ?>
<input class="form-control" name="<?=dla_escape($key)?>" value="<?=dla_escape($pconfig[$key])?>">
<?php endif; ?></td></tr>
<?php endforeach; ?>
<tr><th>SMTP password</th><td><input class="form-control" type="password" name="password" autocomplete="new-password" value="">
<p>Leave blank to keep the saved password. Passwords are stored in the firewall configuration and its backups.</p>
<label><input type="checkbox" name="clear_password" value="1"> Clear saved password</label></td></tr>
</table>
<button class="btn btn-primary" type="submit" name="save" value="1">Save and apply</button>
<button class="btn btn-default" type="submit" name="test" value="1">Send test using saved settings</button>
</form>
<p>IPv4 only. Automatic selection follows enabled servers in the OPNsense configuration.
Kea requires its standard persistent memfile database. TLS certificates are always verified.
Monitor errors appear in the system log under dhcpleasealert.</p>
</div></section>
<?php include('foot.inc'); ?>
