# cloudflare_live_stream_backend
Backend for the Roku and Apple TV apps, providing live streams through Cloudflare Stream.

## Feed and live endpoints

- `GET /rokufeed` serves the Roku JSON feed with MPEG-DASH playback URLs. Its existing schema and DASH URLs are unchanged.
- `GET /live.mpd` redirects to the current Cloudflare DASH stream or the existing offline fallback.
- `GET /appletvfeed` serves the same archive in JSON with HLS playback URLs, `videoType: HLS`, ISO 8601 timestamps with timezone offsets, and Apple TV live/archive metadata.
- `GET /live.m3u8` redirects to the active Cloudflare HLS stream or the existing offline HLS fallback. Redirect responses are marked non-cacheable so clients do not retain a stale live destination.

Apple TV archive metadata uses Cloudflare metadata fields `contentType`, `series`, and `week` when present. Otherwise, titles containing a `Week N`/`Wk N` suffix are used to infer series and week; recognizable message, service, special-event, and offline titles are categorized. Unclassified recordings default to `contentType: special`, so `contentType` is never null; uncertain `series` and `week` values are returned as `null`.

HLS feed and live requests share an in-process Cloudflare inventory cache with a 15-second TTL, so live status remains reasonably current without fetching the inventory for every request. Roku requests continue to fetch the inventory as before. No additional Cloudflare credentials or client-side authentication are required.

## Roku certification recordings

Keep both Christmas with God Week 3 videos in Cloudflare Stream. The Roku route checks the inventory first, then retrieves missing public videos in ROKU_PINS by ID. This does not protect recordings against deletion or Cloudflare retention rules. To retire a recording, update the IDs here, in the channel monitor and in Roku Developer Dashboard. The Apple TV feed remains unchanged.
