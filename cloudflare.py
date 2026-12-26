import json
import os
import re
import threading
import time

import requests
from pprint import pprint
from dotenv import load_dotenv
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET
from xml.dom import minidom


load_dotenv('secrets.env')

_video_cache = None
_video_cache_expires_at = 0
_video_cache_lock = threading.Lock()


def verify_token(token: str):
    """
    Takes a token and verifies that it is good.
    :param token:
    :return: True if token is good, False if it's bad.
    """

    headers = {
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json',
    }

    response = requests.get('https://api.cloudflare.com/client/v4/user/tokens/verify', headers=headers)

    return response.json()['success']


def upload_by_link(url: str, title: str):
    token = os.getenv('CLOUDFLARE_TOKEN')
    account = os.getenv('CLOUDFLARE_ACCOUNT')
    headers = {
        'Authorization': f"Bearer {token}",
        'Content-Type': 'application/x-www-form-urlencoded',
    }

    data = {"url": url,
            "meta": {"name": title}
            }

    response = requests.post(f'https://api.cloudflare.com/client/v4/accounts/{account}/stream/copy', headers=headers,
                             data=json.dumps(data))

    pprint(response.json())


def get_live_stream(type, videos_response=None):
    if videos_response is not None:
        videos = videos_response
    elif type == 'hls':
        videos = get_all_videos_cached()
    else:
        videos = get_all_videos()
    for video in videos.get('result', {}).get('videos', []):
        if video.get('status', {}).get('state') == 'live-inprogress':
            playback = video.get('playback', {})
            if type in playback:
                return playback[type]
        """https://videodelivery.net/76d46e1adafe66552d3eb93a4de1376b/manifest/video.m3u8"""
    if type == 'dash':
        return 'https://cloudflarestream.com/5a18891c41abda848b3f14197c15374b/manifest/video.mpd'
    if type == 'hls':
        return 'https://cloudflarestream.com/5a18891c41abda848b3f14197c15374b/manifest/video.m3u8'


def is_live_stream(videos_response):
    return any(
        video.get('status', {}).get('state') == 'live-inprogress'
        for video in videos_response.get('result', {}).get('videos', [])
    )


def get_all_videos():
    token = os.getenv('CLOUDFLARE_TOKEN')
    headers = {
        'Authorization': f"Bearer {token}",
        'Content-Type': 'application/json',
    }

    response = requests.get(
        f'https://api.cloudflare.com/client/v4/accounts/{os.getenv("CLOUDFLARE_ACCOUNT")}/stream?include_counts=true',
        headers=headers
    )

    data = response.json()
    if not data.get('success'):
        raise Exception(f"Cloudflare API error: {data.get('errors', data)}")
    return data


def get_all_videos_cached(ttl_seconds=15):
    global _video_cache, _video_cache_expires_at
    with _video_cache_lock:
        now = time.monotonic()
        if _video_cache is not None and now < _video_cache_expires_at:
            return _video_cache
        _video_cache = get_all_videos()
        _video_cache_expires_at = now + ttl_seconds
        return _video_cache


def delete_all_videos():
    token = os.getenv("CLOUDFLARE_TOKEN")
    account = os.getenv("CLOUDFLARE_ACCOUNT")
    headers = {
        'Authorization': f"Bearer {token}",
        'Content-Type': 'application/json',
    }
    videos = get_all_videos()['result']['videos']

    for video in videos:
        print(f"DELETE {video['uid']}")

        response = requests.delete(
            f'https://api.cloudflare.com/client/v4/accounts/{account}/stream/{video["uid"]}',
            headers=headers)


def _infer_apple_metadata(video):
    meta = video.get('meta') or {}
    title = re.sub(r'\.(?:mp4|mov|m4v)$', '', str(meta.get('name') or '').strip(), flags=re.IGNORECASE)
    normalized_title = title.lower()

    content_type = meta.get('contentType') or meta.get('content_type') or video.get('contentType')
    series = meta.get('series')
    if series is None:
        series = video.get('series')
    week = meta.get('week')
    if week is None:
        week = video.get('week')

    is_offline = video.get('uid') == '478125860' or normalized_title in {
        'live stream offline', 'offline live stream'
    }
    week_match = re.search(
        r'^(?P<series>.*?)(?:\s*[-–—:|]\s*|\s+)(?:week|wk)\s*#?(?P<week>\d+)\b',
        title,
        flags=re.IGNORECASE,
    )
    if week is None and week_match:
        week = int(week_match.group('week'))
    if series is None and week_match:
        inferred_series = week_match.group('series').strip(' -–—:|')
        series = inferred_series or None
    if week is not None:
        try:
            week = int(week)
        except (TypeError, ValueError):
            week = None

    if not content_type:
        if is_offline:
            content_type = 'offline'
        elif any(term in normalized_title for term in (
                'christmas eve', 'easter', 'good friday', 'vbs', 'funeral', 'wedding',
                'concert', 'special event')):
            content_type = 'special'
        elif any(term in normalized_title for term in ('sermon', 'message', 'teaching')):
            content_type = 'message'
        elif week_match or any(term in normalized_title for term in ('service', 'worship', 'sunday morning')):
            content_type = 'service'
        else:
            content_type = 'special'

    return {
        'contentType': content_type,
        'series': series,
        'week': week,
    }


def parse_video(video, height='450', stream_format='dash', apple_tv=False):
    eastern = ZoneInfo("America/New_York")
    stamp_datetime = datetime.fromisoformat(video['created'].split(".")[0]).replace(tzinfo=timezone.utc).astimezone(eastern)
    if apple_tv:
        stamp = stamp_datetime.isoformat(timespec='seconds')
    else:
        stamp = datetime.strftime(stamp_datetime, "%Y-%m-%dT%H:%M:%S%z")
    video_url = video['playback'][stream_format]
    roku_data = {
                    "id": video['uid'],
                    "title": video['meta']['name'],
                    "shortDescription": video['meta']['name'],
                    "thumbnail": video['thumbnail'] + f"?height={height}",
                    # "releaseDate": "2020-11-01T11:11:25-05:00",
                    "releaseDate": stamp,

                    "genres": [
                        "faith"
                    ],
                    "tags": [
                        "faith"
                    ],
                    "content": {
                        "dateAdded": stamp,
                        "duration": int(video['duration']),
                        "videos": [
                            {
                                "url": video_url,
                                "quality": "FHD",
                                "videoType": stream_format.upper(),
                                "bitrate": None
                            }
                        ],
                        "language": "en-US",
                    }
                },
    return roku_data[0]


def generate_cloudflare_roku_feed(hd=False, stream_format='dash', videos_response=None, apple_tv=False):
    videos = videos_response if videos_response is not None else get_all_videos()
    feed = {
        "providerName": "Calvary Baptist Church",
        "lastUpdated": "2022-05-22T13:37:54-04:00",
        "language": "en",
        "movies": [
        ]
    }

    for video in videos.get('result', {}).get('videos', []):
        if hd:
            movie = parse_video(video, height='1080', stream_format=stream_format, apple_tv=apple_tv)
        else:
            movie = parse_video(video, stream_format=stream_format, apple_tv=apple_tv)
        if apple_tv:
            movie.update(_infer_apple_metadata(video))
        feed['movies'].append(movie)

    return feed


def create_xml_structure(json_data):
    # Create root element
    root = ET.Element("feed")

    # Add result length and end index
    ET.SubElement(root, "resultLength").text = str(json_data['result']['total'])
    ET.SubElement(root, "endIndex").text = str(json_data['result']['range'])

    # Process each video
    for video in json_data['result']['videos']:
        item = create_video_item(video)
        root.append(item)

    return root


def create_video_item(video):
    # Create item element
    item = ET.Element("item")

    # Get thumbnail URL
    thumbnail_url = video['thumbnail']
    item.set("sdImg", thumbnail_url)
    item.set("hdImg", thumbnail_url)

    # Extract title from filename, removing extension
    title = video['meta'].get('name', '').replace('.mp4', '')
    ET.SubElement(item, "title").text = title

    # Create unique content ID from video UID (first 5 characters)
    ET.SubElement(item, "contentId").text = video['uid'][:5]

    # Add standard content information
    ET.SubElement(item, "contentType").text = "Video"
    ET.SubElement(item, "contentQuality").text = "HD"
    ET.SubElement(item, "streamFormat").text = "mp4"

    # Add media information
    media = ET.SubElement(item, "media")
    ET.SubElement(media, "streamQuality").text = "HD"
    ET.SubElement(media, "streamBitrate").text = "5000"
    ET.SubElement(media, "streamUrl").text = video['playback']['hls']

    # Add synopsis (using filename as description)
    ET.SubElement(item, "synopsis").text = title

    # Add genres (using a default value)
    ET.SubElement(item, "genres").text = "Church Service"

    # Add runtime (duration in seconds, rounded to nearest integer)
    ET.SubElement(item, "runtime").text = str(int(round(video['duration'])))

    return item


def prettify_xml(elem):
    """Return a pretty-printed XML string for the Element."""
    rough_string = ET.tostring(elem, 'utf-8')
    reparsed = minidom.parseString(rough_string)
    return reparsed.toprettyxml(indent="    ")


def get_xml_feed():
    # Here you would normally fetch your JSON data from your source
    # For this example, we'll assume json_data is available
    json_data = get_all_videos()
    # Create XML structure
    root = create_xml_structure(json_data)

    # Convert to pretty XML
    xml_str = prettify_xml(root)

    return xml_str

if __name__ == "__main__":
    # url = 'https://player.vimeo.com/progressive_redirect/download/714961469/container/1a96868c-8e53-4db8-ace0-a5e10c13ba2c/194cc380/every_day_-_week_5.mp4%20%281080p%29.mp4?expires=1654789709&loc=external&signature=edc0ac34553d41afa2c365e28d652df4c625cdf9f7f617ffb36f63e6ced1ea34'
    # pprint(get_live_stream('dash'))
    # good_token = verify_token(os.getenv('CLOUDFLARE_TOKEN'))
    # print(good_token)
    # pprint(get_all_videos())
    # pprint(generate_cloudflare_roku_feed())
    # clean_names()
    pprint(generate_cloudflare_roku_feed())
    # pprint(get_xml_feed())

# The service and message are also the certification series and episode.
ROKU_PINS = ('cce56ba1122f3a73011f3a66b41a03ad', '8cd8a812e36904cbc673a90e180216c5')


def retain_roku_examples(feed):
    """Recover public recordings outside the inventory window on Roku only."""
    account = os.getenv('CLOUDFLARE_ACCOUNT')
    token = os.getenv('CLOUDFLARE_TOKEN')
    if not account or not token:
        return feed
    present = {movie['id'] for movie in feed['movies']}
    for uid in ROKU_PINS:
        if uid in present:
            continue
        try:
            response = requests.get(
                f'https://api.cloudflare.com/client/v4/accounts/{account}/stream/{uid}',
                headers={'Authorization': f'Bearer {token}'}, timeout=3,
            )
            response.raise_for_status()
            video = response.json()['result']
            if (video['uid'] == uid and video.get('readyToStream')
                    and not video.get('requireSignedURLs') and video['playback']['dash']):
                feed['movies'].append(parse_video(video))
        except (requests.RequestException, KeyError, TypeError, ValueError, AttributeError):
            # The weekly check reports missing pins. Keep the rest of the feed available.
            continue
    return feed
