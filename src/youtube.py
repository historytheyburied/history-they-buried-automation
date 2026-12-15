import os
import requests

API = "https://www.googleapis.com/youtube/v3"
UPLOAD = "https://www.googleapis.com/upload/youtube/v3"

def access_token():
    r = requests.post("https://oauth2.googleapis.com/token", timeout=60, data={
        "client_id": os.environ["YOUTUBE_CLIENT_ID"],
        "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
        "refresh_token": os.environ["YOUTUBE_REFRESH_TOKEN"],
        "grant_type": "refresh_token"})
    if not r.ok:
        try:
            err = r.json()
            detail = f"{err.get('error', '')}: {err.get('error_description', '')}".strip(': ')
        except Exception:
            detail = r.text[:200]
        raise RuntimeError(
            f"YouTube OAuth token refresh failed HTTP {r.status_code} {detail} "
            "(refresh token revoked/expired or client mismatch; owner must re-authorize)")
    return r.json()["access_token"]

def _auth(token):
    return {"Authorization": f"Bearer {token}"}

def upload_scheduled(video_path, title, description, tags, publish_at_iso, cfg,
                     thumbnail_path=None, srt_path=None, playlist_name=None, log=print):
    """Resumable upload as private + publishAt (scheduled). Returns video id.
    Each upload costs ~1600 quota units; default quota 10,000/day allows 2/day."""
    token = access_token()
    body = {
        "snippet": {"title": title, "description": description, "tags": tags,
                    "categoryId": cfg["channel"]["category_id"],
                    "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "status": {"privacyStatus": "private", "publishAt": publish_at_iso,
                   "selfDeclaredMadeForKids": False, "license": "youtube",
                   "embeddable": True},
    }
    init = requests.post(f"{UPLOAD}/videos?uploadType=resumable&part=snippet,status",
                         headers={**_auth(token), "Content-Type": "application/json",
                                  "X-Upload-Content-Type": "video/mp4"},
                         json=body, timeout=60)
    init.raise_for_status()
    session = init.headers["Location"]
    with open(video_path, "rb") as f:
        up = requests.put(session, headers={"Content-Type": "video/mp4"}, data=f, timeout=1800)
    up.raise_for_status()
    video_id = up.json()["id"]
    log(f"[youtube] uploaded scheduled video {video_id} publishAt={publish_at_iso}")
    if thumbnail_path:
        with open(thumbnail_path, "rb") as f:
            requests.post(f"{UPLOAD}/thumbnails/set?videoId={video_id}",
                          headers={**_auth(token), "Content-Type": "image/jpeg"},
                          data=f, timeout=120).raise_for_status()
        log("[youtube] thumbnail set")
    if srt_path:
        meta = {"snippet": {"videoId": video_id, "language": "en",
                            "name": "English", "isDraft": False}}
        with open(srt_path, "rb") as f:
            files = {"file": ("captions.srt", f, "application/octet-stream")}
            requests.post(f"{UPLOAD}/captions?part=snippet", headers=_auth(token),
                          data={"resource": __import__("json").dumps(meta)},
                          files=files, timeout=120).raise_for_status()
        log("[youtube] captions uploaded")
    if playlist_name:
        pid = find_or_create_playlist(token, playlist_name, log)
        requests.post(f"{API}/playlistItems?part=snippet", headers=_auth(token), timeout=60,
                      json={"snippet": {"playlistId": pid,
                                        "resourceId": {"kind": "youtube#video",
                                                       "videoId": video_id}}}).raise_for_status()
        log(f"[youtube] added to playlist {playlist_name}")
    return video_id

def find_or_create_playlist(token, name, log=print):
    r = requests.get(f"{API}/playlists?part=snippet&mine=true&maxResults=50",
                     headers=_auth(token), timeout=60)
    r.raise_for_status()
    for item in r.json().get("items", []):
        if item["snippet"]["title"] == name:
            return item["id"]
    r = requests.post(f"{API}/playlists?part=snippet,status", headers=_auth(token), timeout=60,
                      json={"snippet": {"title": name},
                            "status": {"privacyStatus": "public"}})
    r.raise_for_status()
    log(f"[youtube] created playlist {name}")
    return r.json()["id"]
