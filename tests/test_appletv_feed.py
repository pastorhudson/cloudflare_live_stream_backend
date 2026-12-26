import unittest
from unittest.mock import patch

import cloudflare
from cloudflare import generate_cloudflare_roku_feed, get_live_stream
from get_url import get_injected_roku_feed
from roku_feed import app


def make_video(uid, title, state='ready', extra_meta=None):
    meta = {'name': title}
    if extra_meta:
        meta.update(extra_meta)
    return {
        'uid': uid,
        'meta': meta,
        'created': '2026-12-20T16:45:58Z',
        'duration': 4259,
        'thumbnail': f'https://customer.cloudflarestream.com/{uid}/thumbnails/thumbnail.jpg',
        'status': {'state': state},
        'playback': {
            'dash': f'https://customer.cloudflarestream.com/{uid}/manifest/video.mpd',
            'hls': f'https://customer.cloudflarestream.com/{uid}/manifest/video.m3u8',
        },
    }


class FeedFormatTests(unittest.TestCase):
    def setUp(self):
        self.videos_response = {
            'result': {
                'videos': [
                    make_video('archive1', 'Christmas with God - Week 3'),
                    make_video('archive2', 'Sermon on Hope'),
                ]
            }
        }

    def test_roku_feed_keeps_dash_shape_and_urls(self):
        feed = generate_cloudflare_roku_feed(videos_response=self.videos_response)

        self.assertEqual(feed['movies'][0]['id'], 'archive1')
        self.assertEqual(feed['movies'][0]['content']['videos'][0]['videoType'], 'DASH')
        self.assertTrue(feed['movies'][0]['content']['videos'][0]['url'].endswith('/manifest/video.mpd'))
        self.assertNotIn('contentType', feed['movies'][0])
        self.assertEqual(feed['movies'][0]['content']['duration'], 4259)

    def test_apple_feed_uses_hls_and_preserves_archive_order(self):
        roku_feed = generate_cloudflare_roku_feed(videos_response=self.videos_response)
        apple_feed = get_injected_roku_feed(
            stream_format='hls',
            apple_tv=True,
            videos_response=self.videos_response,
        )

        self.assertEqual(
            [movie['id'] for movie in apple_feed['movies']],
            [movie['id'] for movie in roku_feed['movies']],
        )
        for movie in apple_feed['movies']:
            self.assertEqual(movie['content']['videos'][0]['videoType'], 'HLS')
            self.assertTrue(movie['content']['videos'][0]['url'].endswith('/manifest/video.m3u8'))
        self.assertEqual(apple_feed['movies'][0]['contentType'], 'service')
        self.assertEqual(apple_feed['movies'][0]['series'], 'Christmas with God')
        self.assertEqual(apple_feed['movies'][0]['week'], 3)
        self.assertEqual(apple_feed['movies'][1]['contentType'], 'message')
        self.assertIn('-05:00', apple_feed['movies'][0]['releaseDate'])

    def test_live_status_uses_cloudflare_broadcast_state(self):
        live_inventory = {
            'result': {'videos': [make_video('live1', 'Sunday Morning', state='live-inprogress')]}
        }
        offline_inventory = {'result': {'videos': [make_video('archive1', 'Sunday Morning')]}}

        live_feed = get_injected_roku_feed(apple_tv=True, videos_response=live_inventory)
        offline_feed = get_injected_roku_feed(apple_tv=True, videos_response=offline_inventory)

        self.assertTrue(live_feed['liveFeeds'][0]['isLive'])
        self.assertFalse(offline_feed['liveFeeds'][0]['isLive'])
        self.assertEqual(live_feed['liveFeeds'][0]['schedule'], 'Sundays at 10:00 AM ET')
        self.assertEqual(live_feed['liveFeeds'][0]['timezone'], 'America/New_York')
        self.assertEqual(live_feed['liveFeeds'][0]['content']['videos'][0]['videoType'], 'HLS')

    def test_title_and_explicit_metadata_classification(self):
        videos = [
            make_video('special', 'Christmas Eve Service'),
            make_video('offline', 'Live Stream Offline'),
            make_video('unknown', 'Untitled recording'),
            make_video('null_type', 'Another untitled recording', extra_meta={'contentType': None}),
            make_video('sunday', 'Sunday Morning'),
            make_video('explicit', 'Romans 8', extra_meta={
                'contentType': 'message', 'series': 'Romans', 'week': '4'
            }),
        ]

        feed = generate_cloudflare_roku_feed(
            stream_format='hls',
            apple_tv=True,
            videos_response={'result': {'videos': videos}},
        )

        self.assertEqual(feed['movies'][0]['contentType'], 'special')
        self.assertEqual(feed['movies'][1]['contentType'], 'offline')
        self.assertEqual(feed['movies'][2]['contentType'], 'special')
        self.assertIsNone(feed['movies'][2]['series'])
        self.assertIsNone(feed['movies'][2]['week'])
        self.assertEqual(feed['movies'][3]['contentType'], 'special')
        self.assertEqual(feed['movies'][4]['contentType'], 'service')
        self.assertEqual(feed['movies'][5]['contentType'], 'message')
        self.assertEqual(feed['movies'][5]['series'], 'Romans')
        self.assertEqual(feed['movies'][5]['week'], 4)


class HlsLiveTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_live_and_offline_hls_stream_selection(self):
        live_inventory = {
            'result': {'videos': [make_video('live1', 'Sunday Morning', state='live-inprogress')]}
        }
        offline_inventory = {'result': {'videos': [make_video('archive1', 'Sunday Morning')]}}

        live_url = get_live_stream('hls', live_inventory)
        offline_url = get_live_stream('hls', offline_inventory)

        self.assertTrue(live_url.endswith('/manifest/video.m3u8'))
        self.assertEqual(
            offline_url,
            'https://cloudflarestream.com/5a18891c41abda848b3f14197c15374b/manifest/video.m3u8',
        )

    def test_hls_redirect_is_temporary_and_non_cacheable(self):
        urls = [
            'https://customer.cloudflarestream.com/live/manifest/video.m3u8',
            'https://cloudflarestream.com/5a18891c41abda848b3f14197c15374b/manifest/video.m3u8',
        ]
        for hls_url in urls:
            with self.subTest(hls_url=hls_url), \
                    patch('roku_feed.get_live_stream', return_value=hls_url) as get_stream:
                response = self.client.get('/live.m3u8')

            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.headers['Location'], hls_url)
            self.assertIn('no-store', response.headers['Cache-Control'])
            get_stream.assert_called_once_with('hls')

    def test_dash_live_route_remains_a_temporary_dash_redirect(self):
        dash_url = 'https://customer.cloudflarestream.com/live/manifest/video.mpd'
        with patch('roku_feed.get_live_stream', return_value=dash_url) as get_stream:
            response = self.client.get('/live.mpd')

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers['Location'], dash_url)
        get_stream.assert_called_once_with('dash')

    def test_appletv_endpoint_returns_utf8_json_hls_feed(self):
        inventory = {'result': {'videos': [make_video('archive1', 'Untitled recording')]}}
        with patch('get_url.get_all_videos_cached', return_value=inventory):
            response = self.client.get('/appletvfeed')

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.content_type.startswith('application/json'))
        self.assertIn('no-store', response.headers['Cache-Control'])
        payload = response.get_json()
        self.assertEqual(payload['movies'][0]['content']['videos'][0]['videoType'], 'HLS')
        self.assertEqual(payload['movies'][0]['contentType'], 'special')
        self.assertEqual(payload['liveFeeds'][0]['content']['videos'][0]['url'],
                         'https://roku.cbcfamily.church/live.m3u8')
        self.assertFalse(payload['liveFeeds'][0]['isLive'])
        self.assertIn('-05:00', payload['lastUpdated'])

    def test_rokufeed_endpoint_retains_dash_output(self):
        inventory = {'result': {'videos': [make_video('archive1', 'Sunday Service')]}}
        with patch('cloudflare.get_all_videos', return_value=inventory):
            response = self.client.get('/rokufeed')

        payload = response.get_json()
        movie = payload['movies'][0]
        self.assertEqual(response.status_code, 200)
        self.assertEqual(movie['content']['videos'][0]['videoType'], 'DASH')
        self.assertTrue(movie['content']['videos'][0]['url'].endswith('/manifest/video.mpd'))
        self.assertEqual(
            set(movie),
            {'id', 'title', 'shortDescription', 'thumbnail', 'releaseDate', 'genres', 'tags', 'content'},
        )
        self.assertEqual(payload['liveFeeds'][0]['content']['videos'][0]['videoType'], 'DASH')

    def test_hls_inventory_cache_refreshes_after_ttl(self):
        cached_inventory = cloudflare._video_cache
        cache_expiry = cloudflare._video_cache_expires_at
        self.addCleanup(setattr, cloudflare, '_video_cache', cached_inventory)
        self.addCleanup(setattr, cloudflare, '_video_cache_expires_at', cache_expiry)
        cloudflare._video_cache = None
        cloudflare._video_cache_expires_at = 0
        inventory = {'result': {'videos': []}}
        with patch('cloudflare.get_all_videos', return_value=inventory) as get_all, \
                patch('cloudflare.time.monotonic', side_effect=[100, 101, 116]):
            cloudflare.get_all_videos_cached()
            cloudflare.get_all_videos_cached()
            cloudflare.get_all_videos_cached()

        self.assertEqual(get_all.call_count, 2)


@patch.dict('os.environ', CLOUDFLARE_ACCOUNT='account', CLOUDFLARE_TOKEN='test')
class RokuPinTests(unittest.TestCase):
    @patch('cloudflare.requests.get')
    def test_only_missing_public_pin_is_appended(self, get):
        first, second = cloudflare.ROKU_PINS
        inventory = {'result': {'videos': [make_video(first, 'Service')]}}
        video = dict(make_video(second, 'Message'), readyToStream=True)
        get.return_value.json.return_value = {'result': video}
        with patch('cloudflare.get_all_videos', return_value=inventory):
            feed = app.test_client().get('/rokufeed').get_json()
        self.assertEqual([m['id'] for m in feed['movies']], [first, second])
        self.assertEqual(get.call_count, 1)
        self.assertTrue(get.call_args.args[0].endswith('/' + second))
        cloudflare.retain_roku_examples(feed)
        self.assertEqual(get.call_count, 1)

    @patch('cloudflare.requests.get')
    def test_private_or_missing_pins_do_not_break_feed(self, get):
        video = dict(make_video(cloudflare.ROKU_PINS[0], 'Private'),
                     readyToStream=True, requireSignedURLs=True)
        get.return_value.json.side_effect = [{'result': video}, cloudflare.requests.Timeout()]
        self.assertEqual(cloudflare.retain_roku_examples({'movies': []})['movies'], [])


if __name__ == '__main__':
    unittest.main()
