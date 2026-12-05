<?php
// SPDX-License-Identifier: BSD-2-Clause
function dhcpleasealert_services()
{
    return [[
        'name' => 'dhcpleasealert',
        'description' => gettext('DHCP Lease Alert'),
        'pidfile' => '/var/run/dhcpleasealert.pid',
        'configd' => [
            'start' => ['dhcpleasealert start'],
            'stop' => ['dhcpleasealert stop'],
            'restart' => ['dhcpleasealert restart'],
        ],
    ]];
}
