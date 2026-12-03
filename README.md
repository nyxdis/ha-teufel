# Teufel for Home Assistant

[![CI](https://github.com/nyxdis/ha-teufel/actions/workflows/ci.yml/badge.svg)](https://github.com/nyxdis/ha-teufel/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/nyxdis/ha-teufel/badge)](https://scorecard.dev/viewer/?uri=github.com/nyxdis/ha-teufel)

A Home Assistant integration for Teufel speakers and soundbars that run
StreamUnlimited's **StreamSDK** firmware, such as the Cinebar Pro 2 or the
Motiv Home. It talks to the device's local HTTP API through
[aiostreamsdk](https://github.com/nyxdis/aiostreamsdk), follows changes through
the device's event queue (push), and re-reads everything every 60 seconds as
a fallback.

This is a community project. It is not made, endorsed or supported by
Lautsprecher Teufel GmbH; "Teufel" and the Teufel logo are their trademarks
and are used here only to show which devices the integration works with.

## Features

- **Media player**: on/off (network standby), volume, mute, input selection
  (HDMI, optical, line-in, …), stored presets, sound mode, play/pause/skip,
  now-playing information with track position for streams, and TuneIn stations via
  `media_player.play_media`.
- **Settings as entities**: every setting the device exposes and allows to be
  changed becomes a switch, number, select or text entity (bass, treble, lip
  sync, equalizer, speaker levels and distances, Dolby/DTS options, display
  brightness, standby timer, Bluetooth options, …).
- **Sensors**: decoder, sample rate, channels, wireless speaker connections,
  battery level and charging (Motiv Home), Wi-Fi signal, firmware versions.
- **Firmware updates**: an update entity that downloads and installs
  firmware the device has found.
- **Buttons**: reboot, check for firmware updates, factory reset.
- **Discovery**: devices are found automatically via zeroconf.

Entities only appear if the device has the setting. Rarely used ones
(diagnostics, speaker calibration, reboot, factory reset, …) are created
disabled; enable them in the device page if you need them.

### Tested devices

| Device | Firmware |
| --- | --- |
| Cinebar Pro 2 | 1.0.201 |
| Motiv Home | 1.0.36 |

Other Teufel StreamSDK devices should work. Devices that announce themselves
as `_teufelstreaming._tcp` (for example the Stereo M 2) run a different
firmware without this API and are not supported. For Raumfeld devices, see
[teufel_raumfeld](https://github.com/B5r1oJ0A9G/teufel_raumfeld).

## Installation

Through Marketplace (formerly HACS):

1. Marketplace → ⋮ → *Custom repositories* → add
   `https://github.com/nyxdis/ha-teufel` as type *Integration*.
2. Install **Teufel** and restart Home Assistant.
3. Discovered devices show up under *Settings → Devices & services*. To add
   one by hand, choose *Add integration → Teufel* and enter its IP address.

If the device's IP address changes, discovery updates it. You can also change
it with *Reconfigure*.

## Things to know

- **Changing anything wakes the device.** StreamSDK counts every write as
  user activity, so turning a switch, changing the volume or pressing a button
  takes the device out of standby. Reading state does not. The integration
  never writes on its own.
- **No automatic firmware checks.** The device looks for updates by itself;
  the integration only reports what it found. The *Check for firmware update*
  button triggers a check on demand (and wakes the device).
- **Presets** appear as sources of the media player once a preset is stored
  on the device (with the Teufel app or the device's buttons).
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
