# LG Heat Pump for Home Assistant

[![HACS Default][hacs-shield]][hacs]
[![GitHub Release][release-shield]][releases]
[![License][license-shield]](LICENSE)

[![Lint][lint-shield]][lint]
[![Validate][validate-shield]][validate]
[![Tests][tests-shield]][tests]

Home Assistant integration for **LG heat pumps** — the Therma V family (both R32 and R290) and the
siblings that share its Modbus register map. Set up from the UI, polled locally
over Modbus, with no cloud account and no YAML.

This integration is the successor of the YAML-based
[homeassistant_lg_therma_v_modbus](https://github.com/basti242/homeassistant_lg_therma_v_modbus)
package, whose proven register map it builds on. Home Assistant no longer adds new
integrations to its core (see [here](https://contributors.home-assistant.io/blog/2026/12/01/new-integrations-go-to-the-marketplace/)), so this Marketplace (formerly called HACS) integration is the
long-term home for controlling your LG heat pump.

Compared to the YAML package, you get:

- Setup from the UI, with no YAML files to maintain.
- A proper device with all entities grouped under it.
- Easy updates via the Marketplace.
- A maintained device library (`lg-heatpump-modbus`, vendored) and modern Modbus stack (`modbus-connection` / `tmodbus` 
  instead of `pymodbus`), so it plays nicer with other Modbus communication in Home Assistant.

Things to keep in mind: The integration is still young and may get breaking changes, and it
requires at least Home Assistant 2026.10. Coming from the YAML package? See
[Migrating from the legacy YAML package](#migrating-from-the-legacy-yaml-package).

## What you get

| Platform | Entities |
| :------- | :------- |
| `climate` | One thermostat per water circuit, following the heat pump's own control method |
| `water_heater` | The domestic hot water tank |
| `sensor` | Temperatures, pressures, flow rate (0 while the water pump is off), compressor speed, error code, energy state, and on the energy models the lifetime energy counters (see [Choosing the model](#choosing-the-model)); plus three diagnostic sensors (disabled by default): the time of the last measurement and settings poll, and the flow rate as the unit reports it |
| `binary_sensor` | Compressor, pumps, defrost, backup heater, disinfection, fault flags; plus two debug sensors (disabled by default) that turn on when a measurement or settings poll failed, fully or in part |
| `button` | Refresh data now: polls the measurements and the settings immediately, outside the regular schedule; plus Recheck optional registers (diagnostic, disabled by default): asks the optional limits again |
| `switch` | Power, silent mode, disinfection |
| `number` | Weather-compensation setpoint shift per circuit |
| `select` | Operation mode (auto / heating), control method (water outlet / water inlet) |

Everything is read locally. A full poll of the whole heat pump costs five Modbus
block reads.

## Requirements

* Home Assistant 2026.10.0 or newer.
* The heat pump's Modbus interface (PI485 / third-party control module) wired to
  a gateway reachable from Home Assistant: a **Modbus TCP gateway**, or a
  transparent serial bridge that passes the RTU frames on unchanged, such as the
  ESPHome [UART TCP](https://esphome.io/components/uart_tcp/) component with
  `role: server`. That component serves one client at a time.
* The heat pump's Modbus unit ID, also called its slave or station address.

## Installation

### Marketplace (formerly HACS, recommended)

The integration is part of the Marketplace's default list, so no custom repository is needed.

1. In Home Assistant, go to **Settings → Marketplace**.
2. Search for **LG Heat Pump** and select it.
3. Select **Install**, then confirm in the dialog.
4. Continue with the [configuration](#configuration) below.

[![Open your Home Assistant instance and open the repository inside the Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=lg-heatpump&repository=lg_heatpump&category=Integration)

On older installations (before Home Assistant 2026.11) that use HACS instead of the Marketplace, the procedure differs slightly: The button is called **Download** and a restart is required.

### Manual

1. Download the latest release.
2. Copy `custom_components/lg_heatpump` into your Home Assistant `config/custom_components` directory.
3. Restart Home Assistant.

### Migrating from the legacy YAML package

Coming from [homeassistant_lg_therma_v_modbus](https://github.com/basti242/homeassistant_lg_therma_v_modbus)? See [docs/migration.md](docs/migration.md).

## Configuration

[![Open your Home Assistant instance and start setting up the integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=lg_heatpump)

Go to **Settings → Devices & services → Add integration** and search for
**LG Heat Pump**. You will be asked for:

| Field | Meaning |
| :---- | :------ |
| Connection type | Modbus TCP, or RTU over TCP for a transparent serial bridge |
| Host | Hostname or IP of the gateway |
| Port | TCP port of the gateway, usually 502 for Modbus TCP |
| Modbus unit ID | The heat pump's station address, usually 1 |
| Model | The installation this heat pump is part of |

The integration reads the heat pump once before creating the entry, so a wrong
host, port or unit ID is reported immediately rather than after setup.

All fields can be changed later with **Reconfigure** on the integration's
entry.

### Choosing the model

The **Model** field is what keeps Home Assistant from asking your heat pump for
registers it does not have. An installation without a second circuit or without
a hot water tank should not be polled for one: naming the model narrows both the
read plan and the entities that get created.

| Model | Circuits | Hot water | Solar | Mixing valve |
| :---- | :------: | :-------: | :---: | :----------: |
| LG Therma V | 2 | ✔ | ✔ | ✔ |
| LG Therma V (single circuit) | 1 | ✔ | | |
| LG Therma V (heating only) | 2 | | ✔ | ✔ |
| LG Therma V (single circuit, heating only) | 1 | | | |
| LG Therma V (with energy counters) | 2 | ✔ | ✔ | ✔ |
| LG Therma V (single circuit, with energy counters) | 1 | ✔ | | |

If your installation is not covered, pick the closest match and open an issue —
a variant is added to the device library as data, not as code.

**The two models with energy counters** additionally read the lifetime energy
counters of the heat pump (input registers 38 to 51) and create five sensors for
them: electrical energy in total, for heating, for cooling (disabled by default,
it reads 0 on a unit that does not cool) and for hot water, and the heat produced
in total. They are `total_increasing` energy sensors in kWh, so Home Assistant
keeps long-term statistics for them and the energy dashboard can use them.

Choose one of these models only where your unit serves the counters. LG lists
them in its Application Guide as a new function for units produced after December
2023. They were read successfully on an HM091MR (R32), and another integration
reads them on an HM123HF (R290, 12 kW). A unit that does not serve them stays
silent, and then every poll waits for a request timeout, so check first.

## How it polls

Two independent polls run against the heat pump:

| Poll         | Interval   | Reads |
|:-------------|:-----------| :---- |
| Measurements | 10 seconds, [adjustable](#options) | Input registers and discrete inputs |
| Settings     | 60 seconds | Holding registers and coils |

Setpoints do not change on their own, so re-reading them every 10 seconds only
loads the bus. A write refreshes both polls immediately, so a change you make in
Home Assistant is reflected as soon as the heat pump has taken it.

Each sub-system reads only its own registers. One block the heat pump refuses
makes only that sub-system's entities unavailable; the rest keep updating.

A request is lost now and then, especially on a serial gateway. A sub-system that
misses a poll keeps its last values and its entities stay available. They become
unavailable once it has missed three polls in a row, so after three intervals
(by default 30 seconds for the measurements; 3 minutes for the settings), plus the time a
request waits for its timeout. A sub-system that has not answered once since the
integration started is unavailable at once, and a heat pump that does not answer
at the first poll leaves the setup retrying.

The integration asks the shared Modbus connection to wait up to 20 seconds for each reply.
This is a minimum: it never shortens a longer timeout that another integration on
the same gateway has asked for.

### Optional limits

Some units serve a maximum compressor modulation (holding 23), a power limit
(holding 24) and a switch that makes the unit obey it (coil 6); others serve none
of them. A unit does not refuse an address it lacks, it does not answer, so every
read of one costs a full request timeout.

The integration therefore asks once per register, one per settings poll and only
after that poll answered in full, and remembers the answer. A unit serving none
of them costs three timeouts once, spread over three polls. A register found
served gets its entity after a reload; **these entities are disabled by default**,
because they limit what the heat pump may draw. The maximum compressor modulation
takes 40 to 100 %. The diagnostic sensor **Optional registers** shows each verdict
and where it came from.

The answers are kept for the same unit only: if the unit reports a different
identity (input 9997/9998), they are asked again.

A "not served" is asked again after a week, because a busy gateway can swallow a
request and a silence is then taken for missing hardware. The probe runs in the
background, so the timeout of a silent register does not hold up the settings
poll. A register once found served is kept.

A replaced main board may serve registers the old one did not, while reporting
the same identity. For that case the diagnostic button **Recheck optional
registers** (disabled by default) forgets the answers and reloads the entry; the
three registers are then asked again as after a first setup. The request is
stored first, so a restart in between does not lose it.

### Options

**Configure** on the integration offers:

- **Polling interval for measurements** (10 to 30 s, default 10 s). A longer interval sends
  fewer Modbus requests. The settings are still read every 60 seconds. On at least one unit
  CH03 appears when the requests stop, after an unknown time (see
  [Troubleshooting](#troubleshooting)). If CH03 appears after you raise the interval, lower
  it again.
- **Oil return pulse (ORP) detection** (off by default) and **warning before an ORP**
  (30 to 600 s, default 180 s). See below.

### Oil return pulse (ORP) triggers

Every so often the unit runs the compressor up to 60 Hz for about a minute to return
oil, after 60.5 minutes of uninterrupted running at or below 25 Hz: the oil return
pulse (ORP), also called flush pulse. With the option on, the integration offers two
device triggers, **Before an ORP** (the warning lead time before it) and **After an
ORP**, for use in automations. What to do at those
moments, for example raising the flow temperature, is up to you: the integration only
says when. "After" also fires when an announced pulse did not come (the compressor
stopped, defrosted or did not ramp); its event data then carries `completed: false`, so
whatever an automation did on "before" can always be undone.

The tracker keeps its state in memory only: after a reload of the integration or a
restart of Home Assistant it starts counting again, so the first pulse after that
may come without a warning.

The 60.5 minute trigger is measured on one unit, which is why the option is off by
default. Replaying 48 recorded hours (31 pulses) at the 10-second measurement interval
found all 31. With a longer interval pulses may be missed, and the warning comes up to one
interval later, or not at all if its lead time is short.

## Troubleshooting

**The heat pump shows CH03 and switches off.** On one unit (an HM093HFX outdoor unit
with an HN1639HC hydraulic unit, R290 9 kW), a heat pump that has been polled over
Modbus shows the error CH03 on its display and switches off when the requests stop,
for example when Home Assistant is off for longer. How long that takes is not known.
To get it running again, either resume the Modbus requests (start Home Assistant
again) or restart the heat pump at its fuse; it then runs normally again, also
without Modbus. Someone has to do this, which is worth knowing if you are away for
longer. This is reported for that one unit, and it is not known whether other models
behave the same. A different case, CH03 while the requests kept arriving, was
reported on an HM163MR.U34 in #80 and #81; its cause is not known.

**The entry never finishes setting up.** The heat pump is not answering. Check
the gateway is reachable, the unit ID matches, and no client outside Home Assistant is polling
the bus — a Modbus device answers one request at a time.

**Some entities are unavailable, the rest are fine.** That sub-system's block
read was refused. It usually means one of two things: 
- The model is wrong for your installation: Reconfigure the entry and pick one that matches, or open an issue with the
diagnostics attached.
- Another application is communicating with the heat pump via Modbus at the same time (e.g., legacy YAML integration, different HA installation, HEMS, or manually ran device library)

**A request is lost now and then.** A few single timeouts an hour on a serial
gateway are not a fault of the integration: the entities keep their last values
(see [How it polls](#how-it-polls)), and the diagnostics journal shows them as
`timeout` and as a sub-system `failed` and `recovered … after: 1`. If they come in
series or much more often, check the gateway's serial settings and that nothing
else reads from it.

**"Cooling" is on although the unit heats.** The meaning of this input (discrete input 8)
is not known. On every unit we have data from it reads on practically all the time, also in
pure heating mode. The sensor is therefore disabled by default. On installations that
already have it nothing changes, and you can disable it in its entity settings. If your unit cools,
readings of it during cooling would help (see #66).

**A value is obviously wrong.** Download **Diagnostics** from the integration's
device page and open an issue. The dump contains the raw, undecoded register map,
which is what makes a scaling or address bug fixable.

**No connection was established**, e.g., `read_input_registers(0, 5): Response timeout after 10.0 seconds`.  This is a known issue on the Waveshare RS232/485 TO ETH adapter. In its web interface, set the `ModbusTCP Poll` to disabled.

**Occasional timeouts on a Waveshare RS232/485 TO ETH adapter.** In the RS485 settings, keep `UART Packet Time` at `100` ms and `UART Packet Length` at `128` chars instead of automatic framing (`0` / `0`). On an LG Therma V at 9600 8N1, automatic framing roughly tripled the rate of single request timeouts (about 7.5 instead of 2.4 per hour, see #74). Connecting the cable shield to the gateway's GND made no measurable difference.
 
**Read timeouts when several blocks are read in a row, on a Waveshare RS232/485/422 TO POE ETH (B).** This adapter has no `ModbusTCP Poll` setting. Set **Multi-Host Settings → RS232/485/422 Conflict Time Gap** to `100` ms, which makes the adapter wait between two transactions on the RS485 line. Reported for firmware V1.523 with an LG Therma V at 9600 8N1 and the protocol `Modbus TCP to RTU`: 24 of 40 reads succeeded before, 40 of 40 after (see #80). A single timeout can still occur. According to Waveshare support, the setting has no effect in the `Simple Modbus TCP to RTU` mode.

**Something went wrong a while ago.** The same download carries a **journal**
that is always on: the last 2000 Modbus requests (function, address, duration,
outcome; values only for writes), the last 1000 polls (duration, which
sub-systems failed and why) and the last 300 events worth keeping longer
(setups, sub-systems failing and recovering, timeouts, link errors, writes).
Nothing has to be switched on beforehand, and it does not fill the Home
Assistant log. It is kept in memory: a reload of the entry or a restart of Home
Assistant starts it afresh, so download the diagnostics before either. At a
10-second interval the requests reach back roughly an hour, the polls a few
hours, the events much longer. The gateway's address is redacted from the download,
also where an error text names it.

To collect logs, add this to `configuration.yaml`:

```yaml
logger:
  default: info
  logs:
    custom_components.lg_heatpump: debug
    modbus_connection: debug
```
## Manual Additions

An extra switch to turn on/off warm water can easily be added as a helper -> template -> switch:

```yaml
template:
  - switch:
      - name: Warmwasser
        unique_id: hot_water_toggle
        state: "{{ is_state('water_heater.lg_therma_v_hot_water', 'on') }}"
        turn_on:
          service: water_heater.set_operation_mode
          target:
            entity_id: water_heater.lg_therma_v_hot_water
          data:
            operation_mode: 'on'
        turn_off:
          service: water_heater.set_operation_mode
          target:
            entity_id: water_heater.lg_therma_v_hot_water
          data:
            operation_mode: 'off'
```


## Development

The repository ships a dev container. Open it in VS Code and everything is
installed for you. Otherwise:

```bash
scripts/setup     # install dependencies
scripts/develop   # run Home Assistant with this integration loaded
scripts/lint      # format and lint
scripts/test      # run the test suite
scripts/vendor    # refresh the vendored device library
```

If `lg-heatpump-modbus` is not checked out next to this repository, either run
`scripts/vendor /path/to/lg-heatpump-modbus` or set `LIBRARY_SOURCE` to its
`src/lg_heatpump_modbus` directory before running the vendoring scripts.

The test suite runs against `modbus-connection`'s in-memory mock backend, so it
needs no heat pump, no gateway and no network.

The register map itself lives in the device library, not here. A wrong address,
a wrong scaling or a missing datapoint is fixed in [`lg-heatpump-modbus`][library]
and pulled in with `scripts/vendor`.

## Licence

Apache-2.0. See [LICENSE](LICENSE).

[library]: https://github.com/lg-heatpump/lg-heatpump-modbus
[hacs]: https://hacs.xyz
[hacs-shield]: https://img.shields.io/badge/HACS-Default-41BDF5.svg
[releases]: https://github.com/lg-heatpump/lg_heatpump/releases
[release-shield]: https://img.shields.io/github/release/lg-heatpump/lg_heatpump.svg
[license-shield]: https://img.shields.io/badge/license-Apache--2.0-blue.svg
[lint]: https://github.com/lg-heatpump/lg_heatpump/actions/workflows/lint.yml
[lint-shield]: https://github.com/lg-heatpump/lg_heatpump/actions/workflows/lint.yml/badge.svg
[validate]: https://github.com/lg-heatpump/lg_heatpump/actions/workflows/validate.yml
[validate-shield]: https://github.com/lg-heatpump/lg_heatpump/actions/workflows/validate.yml/badge.svg
[tests]: https://github.com/lg-heatpump/lg_heatpump/actions/workflows/test.yml
[tests-shield]: https://github.com/lg-heatpump/lg_heatpump/actions/workflows/test.yml/badge.svg
