# Teufel for Home Assistant

[![HACS Default](https://img.shields.io/badge/HACS-Default-blue?logo=homeassistantcommunitystore&logoColor=ccc)](https://hacs.xyz)
[![CI](https://github.com/nyxdis/ha-teufel/actions/workflows/ci.yml/badge.svg)](https://github.com/nyxdis/ha-teufel/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/nyxdis/ha-teufel/badge)](https://scorecard.dev/viewer/?uri=github.com/nyxdis/ha-teufel)

A Home Assistant integration for the Teufel speakers and soundbars you control
with the Teufel Home app. Teufel uses two firmware platforms for them, and the
integration speaks both:

- **StreamSDK** (Cinebar Pro 2, Motiv Home, …): the device's local HTTP API
  through [aiostreamsdk](https://github.com/nyxdis/aiostreamsdk), with changes
  pushed through its event queue.
- **TSSDK** (STEREO M 2, …): the device's local WAMP API through
  [aiotssdk](https://github.com/nyxdis/aiotssdk), with changes pushed as events.

Everything is local, and the integration re-reads all values every 60 seconds
as a fallback.

This is a community project. It is not made, endorsed or supported by
Lautsprecher Teufel GmbH; "Teufel" and the Teufel logo are their trademarks
and are used here only to show which devices the integration works with.

## Features

- **Media player**: on/off (standby), volume, mute, input selection
  (HDMI, optical, AUX, …), stored presets, sound mode, play/pause/skip,
  now-playing information with track position and cover art for streams, and
  TuneIn stations via `media_player.play_media`. On TSSDK devices it also plays
  URLs and Home Assistant media (local files, text-to-speech) and only offers
  the playback buttons the current source allows.
- **Settings as entities**: every setting the device exposes and allows to be
  changed becomes a switch, number, select or text entity (bass, treble, lip
  sync, equalizer, speaker levels and distances, Dolby/DTS options, display
  brightness, standby timer, Bluetooth options, speaker placement, button
  lock, proximity sensor, …).
- **Sensors**: decoder, sample rate, channels, wireless speaker connections,
  battery level and charging (Motiv Home), Wi-Fi signal, IP address, connected
  Bluetooth device, firmware versions and update channel.
- **Firmware updates**: an update entity that shows firmware the device has
  found. On StreamSDK devices it also downloads and installs it; on TSSDK
  devices, install with the Teufel Home app.
- **Buttons**: reboot, check for firmware updates, factory reset.
- **Discovery**: devices are found automatically via zeroconf.

Entities only appear if the device has the setting. Rarely used ones
(diagnostics, speaker calibration, reboot, factory reset, …) are created
disabled; enable them in the device page if you need them.

### Tested devices

| Device | Firmware |
| --- | --- |
| Cinebar Pro 2 | 1.0.201 (StreamSDK) |
| Motiv Home | 1.0.36 (StreamSDK) |
| STEREO M 2 | 1.5.1 (TSSDK) |

Other devices of the Teufel Home app should work. TSSDK devices other than the
STEREO M 2 may have settings the integration does not know yet (for example
soundbar calibration); please open an issue with the device's diagnostics.
Raumfeld devices use a different app and platform; see
[teufel_raumfeld](https://github.com/B5r1oJ0A9G/teufel_raumfeld).

## Installation

### Step 1: Install the integration

#### Option 1: Marketplace (formerly HACS)

[![Open your Home Assistant instance and open this repository in Marketplace.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=nyxdis&repository=ha-teufel&category=integration)

1. Click the button above, or search for **Teufel** in Marketplace.
2. Download the integration. The latest release is selected automatically.
3. Restart Home Assistant.

#### Option 2: Manually

1. Download the source code (zip) of the
   [latest release](https://github.com/nyxdis/ha-teufel/releases/latest) and
   unpack it.
2. Copy its `custom_components/teufel` folder into the `custom_components`
   folder of your Home Assistant configuration (next to `configuration.yaml`;
   create the folder if it does not exist).
3. Restart Home Assistant.

### Step 2: Add your devices

Discovered devices show up under *Settings → Devices & services*; confirm
them there. To add one by hand, click the button below or choose
*Add integration → Teufel*, and enter its IP address.

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=teufel)

If the device's IP address changes, discovery updates it. You can also change
it with *Reconfigure*.

## Things to know

- **Changing anything wakes StreamSDK devices.** StreamSDK counts every write as
  user activity, so turning a switch, changing the volume or pressing a button
  takes the device out of standby. Reading state does not. The integration
  never writes on its own.
- **Switched-off devices** (e.g. a Motiv Home running on battery): the
  integration remembers what each device has, so it sets up even when the
  device is off while Home Assistant starts. The media player then shows
  *off*, other entities are unavailable, and everything comes back once the
  device answers again. Switch it on at the device: it cannot be woken over
  the network. A device has to be reachable once, when it is first added or
  for the first time after updating to 0.4.0.
- **No automatic firmware checks.** The device looks for updates by itself;
  the integration only reports what it found. The *Check for firmware update*
  button triggers a check on demand (and wakes the device).
- **Presets** appear as sources of the media player once a preset is stored
  on the device (with the Teufel app or the device's buttons).
- **Play a URL or Home Assistant media** on TSSDK devices with
  `media_player.play_media` (any `http(s)` URL), the media browser, or a
  text-to-speech action targeting the speaker.
- **TuneIn**: play a station with its guide id:

  ```yaml
  action: media_player.play_media
  target:
    entity_id: media_player.cinebar
  data:
    media_content_type: tunein
    media_content_id: s24896
  ```

- **No authentication.** The local API is open to anyone on your network;
  that is how the device works, not something this integration can change.
- **Teufel Motiv Home LAN**: if you use that integration, configure each
  device in only one of the two.

## Development

```sh
uv sync
uv run pytest
uv run ruff check . && uv run mypy
```

Tests run against fixtures recorded from real devices. To record one (read
only; serial numbers, MAC and IP addresses are replaced with placeholders):

```sh
uv run python scripts/record_fixture.py 192.168.1.50 my_device --name "My device"
```

## License

MIT
