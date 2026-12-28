"""Constants for the LG Heat Pump custom integration."""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import Final

DOMAIN: Final = "lg_heatpump"
LOGGER: Final = logging.getLogger(__package__)

CONF_CONNECTION_TYPE: Final = "connection_type"
CONF_UNIT_ID: Final = "unit_id"
CONF_MODEL: Final = "model"
CONF_DEBUG: Final = "debug"
CONF_MEASUREMENT_INTERVAL: Final = "measurement_interval"
CONF_ORP: Final = "oil_return_pulse"
CONF_ORP_LEAD: Final = "oil_return_pulse_lead_seconds"

# Modbus TCP talks to a gateway that converts to RTU itself. RTU over TCP sends
# the RTU frames unchanged to a transparent serial bridge, such as an ESPHome
# uart_tcp server or a serial device server in transparent mode.
CONNECTION_TCP: Final = "tcp"
CONNECTION_RTU_OVER_TCP: Final = "rtuovertcp"
CONNECTION_TYPES: Final = (CONNECTION_TCP, CONNECTION_RTU_OVER_TCP)

# The bridge sets the real line speed. This is the value Home Assistant gives a
# socket-carried RTU link, so that other users of the bridge can share it.
RTU_BAUD_RATE: Final = 115200

DEFAULT_PORT: Final = 502
DEFAULT_UNIT_ID: Final = 1

MANUFACTURER: Final = "LG"

# A heat pump changes slowly, but the compressor and the pumps do not: poll the
# measurements often and the setpoints rarely. The measurement interval is an
# option, so that owners can try fewer requests (issue #81); no benefit against
# CH03 has been shown. The maximum is kept low, because on one unit CH03 appears
# when the requests stop, after an unknown time (issue #80).
DEFAULT_MEASUREMENT_INTERVAL: Final = 10
MIN_MEASUREMENT_INTERVAL: Final = 10
MAX_MEASUREMENT_INTERVAL: Final = 30
SETTINGS_SCAN_INTERVAL: Final = timedelta(seconds=60)

# After a write the entity re-reads until the device reports the written value,
# waiting this long before each further read. The refresh right after a write
# can come back with the old value: on 08.11.2026 a read 3 s after the previous
# identical one was answered in 1 ms (a real answer takes 36 ms or more) and the
# shift showed the old value for 60 s, until the next settings poll. A gateway
# that answers repeated requests from a cache would do that. The retries run in
# the background, so the service call returns as quickly as before.
WRITE_CONFIRM_DELAYS: Final = (3.0, 6.0)

# Per-request timeout floor, in seconds, asked of the shared Modbus link.
#
# Home Assistant's modbus integration serialises every consumer of one gateway
# behind a single lock, so waiting time adds up instead of overlapping. The
# library default is 10 s. A reply that arrives after the client gave up is read
# as the answer to the NEXT request ("Received unexpected response with
# Transaction ID") and the link drops. 20 s is headroom, not a tuned value:
# replies on the reference unit take well under a second. It is a floor, not an
# assignment: the link takes the largest value any unit on it asks for, so this
# never shortens anyone else's.
REQUEST_TIMEOUT: Final = 20.0

# Pause the shared Modbus link keeps before and after each request to the heat
# pump, in seconds. Some gateways lose a request that follows the previous reply
# too closely: on a Waveshare RS232/485/422 TO POE ETH (B), 24 of 40 reads
# succeeded without a pause and 40 of 40 with 50 ms (#80). Four block reads per
# measurement poll make this about 0.2 s of every 10 s.
MESSAGE_SPACING: Final = 0.05

# Single Modbus requests are lost now and then on a serial gateway (a few an hour
# on one reported installation, all of them answered on the next poll). A sub-system
# that misses a poll keeps its last values and its entities stay available until it
# has missed this many polls in a row, so one lost frame no longer flips them to
# unavailable and back (which a counting helper reads as a state change). A
# sub-system that has never answered is unavailable at once.
UNAVAILABLE_AFTER_MISSED_POLLS: Final = 3

# Input registers that no datapoint covers and the poll never reads, but that
# answer on some units: 14 looks like a temperature channel (a unit without that
# sensor reads -64.9 C there), 15 and 17 lie between known temperatures. The
# diagnostics read them once, on request, to find out what they hold.
UNMAPPED_INPUT_REGISTERS: Final = (14, 15, 17)

# The oil return pulse (ORP): the tracker is off unless asked for, because the
# 60.5 minute trigger is measured on one unit. The warning goes out this long
# before the pulse; the ramp itself (about 50 s) is too short to act on.
DEFAULT_ORP_LEAD: Final = 180
MIN_ORP_LEAD: Final = 30
MAX_ORP_LEAD: Final = 600

# One bus event carries both device triggers, told apart by its ``type``.
EVENT_ORP: Final = f"{DOMAIN}_event"
