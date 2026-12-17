import os, re, shutil, tempfile, threading
from urllib.parse import urlparse, quote

import yt_dlp
from flask import Flask, request, jsonify, send_file, after_this_request
from flask_cors import CORS
from werkzeug.middleware.proxy_fix import ProxyFix

app = Flask(__name__)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
CORS(app)  # Production: CORS(app, origins=["https://your-site.com"])

# Only these sites are accepted (also blocks abuse of the server).
ALLOWED = ("tiktok.com", "instagram.com", "facebook.com", "fb.watch",
           "pinterest.com", "pin.it", "x.com", "twitter.com",
           "youtube.com", "youtu.be")
MAX_MB = 200

OPTS = {
    "quiet": True,
    "no_warnings": True,
    "noplaylist": True,
    "format": "best[ext=mp4]/best",  # ready-made mp4, no ffmpeg needed
    "max_filesize": MAX_MB * 1024 * 1024,
    "socket_timeout": 20,
}


def allowed(u):
    try:
        p = urlparse(u)
    except Exception:
        return False
    host = (p.hostname or "").lower()
    return p.scheme in ("http", "https") and any(
        host == d or host.endswith("." + d) for d in ALLOWED)


@app.get("/")
def health():
    return jsonify(ok=True)


@app.get("/api/download")
def info():
    u = request.args.get("url", "").strip()
    if not allowed(u):
        return jsonify(error="unsupported link"), 400
    try:
        with yt_dlp.YoutubeDL(OPTS) as y:
            d = y.extract_info(u, download=False)
    except Exception:
        return jsonify(error="could not read this video"), 422
    link = request.host_url.rstrip("/") + "/api/file?u=" + quote(u, safe="")
    return jsonify(title=d.get("title"), url=link)


@app.get("/api/file")
def file():
    u = request.args.get("u", "").strip()
    if not allowed(u):
        return jsonify(error="unsupported link"), 400
    tmp = tempfile.mkdtemp()
    try:
        opts = dict(OPTS, outtmpl=os.path.join(tmp, "%(id)s.%(ext)s"))
        with yt_dlp.YoutubeDL(opts) as y:
            d = y.extract_info(u, download=True)
            path = y.prepare_filename(d)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        return jsonify(error="download failed"), 422

    @after_this_request
    def cleanup(resp):
        threading.Timer(120, shutil.rmtree, args=(tmp,),
                        kwargs={"ignore_errors": True}).start()
        return resp

    title = re.sub(r"[^\w\- ]", "", d.get("title") or "video")[:60].strip() or "video"
    ext = os.path.splitext(path)[1] or ".mp4"
    return send_file(path, as_attachment=True, download_name=title + ext)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
