from flask import Flask, jsonify, make_response, redirect, render_template
from get_url import get_injected_roku_feed, get_vimeo_live_url, get_offline_content
from cloudflare import get_live_stream, retain_roku_examples
import dotenv
import os
from flask_cors import CORS
dotenv.load_dotenv(dotenv_path='secrets.env')
app = Flask(__name__)

CORS(app)

@app.route('/rokufeed')
def roku_feed():
    return retain_roku_examples(get_injected_roku_feed())


@app.route('/appletvfeed')
def appletv_feed():
    response = make_response(jsonify(get_injected_roku_feed(stream_format='hls', apple_tv=True)))
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@app.route('/reactfeed')
def amazonfire_feed():
    return get_injected_roku_feed(hd=True)


@app.route('/')
def home():
    return render_template('index.html')


@app.route('/live.m3u8')
def hls_live():
    live_feed_url = get_live_stream('hls')
    response = redirect(live_feed_url, code=302)
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '0'
    return response


@app.route('/live.mpd')
def dash_live():
    live_feed_url = get_live_stream('dash')
    if live_feed_url:
        return redirect(live_feed_url, code=302)
    else:
        offline_url = get_live_stream('dash')
        return redirect(offline_url, code=302)


if __name__ == '__main__':
    app.run()
