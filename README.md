# Sendspin to WLED Bridge

Small architecture-validation prototype:

```text
Music Assistant -> official aiosendspin visualizer@v1 -> WLED AudioSync V2 UDP -> stock WLED
```

It requests server-generated visualizer features only. It does not receive or decode audio,
run an FFT, select effects, or control WLED over HTTP.

## Quick Start

1. In stock WLED, enable the AudioReactive usermod, set **Audio Sync** to **Receive**, and
   confirm its port (normally `11988`). Select an AudioReactive effect manually.
2. In Music Assistant, make this visualizer a follower of an audio-capable player/group.
   Start playback on the audio player, not directly on this visualizer-only client.
3. Configure and start the bridge:

```bash
cp .env.example .env
# Edit SENDSPIN_URL and WLED_HOSTS in .env.
docker compose up --build
```

Use the Music Assistant LAN address in `SENDSPIN_URL`, normally
`ws://<music-assistant-ip>:8927/sendspin`. The bridge requests loudness, spectrum, dominant
frequency/amplitude, transient, beat, and downbeat information at up to 30 FPS, with 16
logarithmic spectrum bins spanning 43-9259 Hz.

Stop with `Ctrl+C` or `docker compose down`. View logs with `docker compose logs -f bridge`.

## Pairing

The official client requires an explicit trust policy. For the shortest isolated-LAN test,
`.env.example` enables `SENDSPIN_ALLOW_UNPAIRED=true`. The client identity and pairing store
still persist in the `sendspin-data` Docker volume.

To test persistent pairing instead:

```text
SENDSPIN_ALLOW_UNPAIRED=false
SENDSPIN_PAIRING_WINDOW=true
```

Restart the bridge, follow Music Assistant's pairing prompt, and use the pairing code printed
in the bridge log. After pairing succeeds, set `SENDSPIN_PAIRING_WINDOW=false`; the stored
long-term record is reused. Logs never print identities, PSKs, pairing records, or tokens.

## Docker Networking

Normal Docker bridge networking supports both the outbound WebSocket connection and unicast
UDP, so host networking is not used. Set `WLED_HOSTS` to one or more comma-separated hosts;
the bridge resolves each once at startup and sends identical packets to all of them. Existing
single-device configurations may use `WLED_HOST` instead. Setting both variables is rejected.
Docker's DNS commonly does not resolve `.local` mDNS
names; use LAN IP addresses if that occurs. Ensure the host firewall permits outbound UDP to
the configured WLED address and that Music Assistant and WLED are reachable from Docker's
network.

Stock WLED's documented AudioSync sender uses multicast `239.0.0.1:11988`, while this first
prototype deliberately sends the same packet format by unicast to each configured host.
Confirming that stock WLED accepts these unicast packets is the first hardware interoperability
check. Do not switch to multicast or add host networking unless that check actually fails.

## Tests

```bash
docker compose run --rm bridge pytest
```

The tests verify the current ESP32 compatibility formulas, every AudioSync V2 field offset, and
multi-device UDP fan-out and failure isolation.

## Mapping And Timing

- Loudness and each spectrum bin use rounded direct mapping: `(value + 128) / 257`.
- AudioSync `sampleRaw` and the pre-limiter `sampleSmth` target both use the directly mapped
  loudness. Stock WLED's receiver then applies its 80 ms attack, 1400 ms decay, and 196-unit
  dynamics limiter exactly once.
- Sendspin `peak` (energy onset/transient), not tempo beat, drives AudioSync `samplePeak`.
  Onset strength remains diagnostic because AudioSync V2 carries only a boolean peak.
- `f_peak` frequency is constrained to 1-11025 Hz; amplitude is divided by 64.
- Beat/downbeat remain diagnostic and are not encoded into unrelated AudioSync fields.
- `aiosendspin` invokes visualizer callbacks as future frames arrive. The bridge uses
  `SendspinClient.compute_play_time()` and its synchronized clock, coalesces equal-timestamp
  feature messages, then sends UDP at presentation time. Slightly late frames send immediately.
  The official client itself rejects frames already stale when received after clock sync.

## Manual A/B QA

Compare the ESP32 `sendspin-cpp` path and this bridge using the same song, strip, LED count,
effect, palette, brightness, segment/layout, and visualizer configuration. Check brightness
dynamics, spectrum motion, bass response, transient response, dominant-frequency behavior,
consistent offset, jitter, and missed/early/late flashes. If timing is acceptable but behavior
differs, compare the periodic mapped values in the bridge logs (`DEBUG=true`) before changing
networking or signal processing.

## Current Limits

- One or more explicit WLED IPv4 destinations; UDP unicast is intentionally the first
  interoperability test even though stock WLED's sender uses multicast.
- Basic reconnect with bounded backoff; no retransmission or adaptive jitter buffer.
- No AudioSync timestamps, WLED clock synchronization, effect control, discovery, or rendering.
- Stream end, clear, disconnect, or 500 ms without delivered visualizer data sends one silence
  packet so stale nonzero values are not retained.
- Hardware behavior and Music Assistant interoperability must be validated on the target LAN.

Protocol references used for this prototype:

- [aiosendspin 10.2.1](https://github.com/Sendspin/aiosendspin/tree/10.2.1)
- [Sendspin visualizer v1](https://github.com/Sendspin/spec/blob/main/roles/visualizer/v1.md)
- WLED packet declaration: `usermods/audioreactive/audio_reactive.cpp` in the source tree used
  during development. The bridge has no runtime dependency on that tree.

Future work, deliberately not implemented: timestamped AudioSync, a Music Assistant in-process
provider, and richer feature transport.
