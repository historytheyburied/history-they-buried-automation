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
                     thumbnail_path=None, srt_path=None, playlist_name=None,
                     playlist_description=None, comment_text=None, log=print):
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
        # Non-fatal: the video is already uploaded+scheduled. A thumbnail
        # rejection (e.g. 403, channel not eligible for custom thumbnails)
        # must never fail the pipeline or block the ledger update, or the
        # next run re-picks the same topic and uploads a duplicate.
        try:
            with open(thumbnail_path, "rb") as f:
                r = requests.post(f"{UPLOAD}/thumbnails/set?videoId={video_id}",
                                  headers={**_auth(token), "Content-Type": "image/jpeg"},
                                  data=f, timeout=120)
            if r.ok:
                log("[youtube] thumbnail set")
            else:
                hint = ("custom thumbnails need a phone-verified channel: "
                        "owner must verify at youtube.com/verify, then set "
                        "this thumbnail manually in YouTube Studio; code "
                        "cannot fix account verification"
                        if r.status_code == 403 else
                        "set the thumbnail manually in YouTube Studio")
                log(f"[youtube] WARNING thumbnail set failed HTTP {r.status_code}: "
                    f"{r.text[:300]} (video {video_id} stays scheduled; "
                    f"{hint})")
        except Exception as e:  # noqa: BLE001
            log(f"[youtube] WARNING thumbnail set error: {e} "
                f"(video {video_id} stays scheduled)")
    if srt_path:
        meta = {"snippet": {"videoId": video_id, "language": "en",
                            "name": "English", "isDraft": False}}
        with open(srt_path, "rb") as f:
            files = {"file": ("captions.srt", f, "application/octet-stream")}
            r = requests.post(f"{UPLOAD}/captions?part=snippet", headers=_auth(token),
                              data={"resource": __import__("json").dumps(meta)},
                              files=files, timeout=120)
        if r.ok:
            log("[youtube] captions uploaded")
        else:
            log(f"[youtube] WARNING captions failed HTTP {r.status_code}: {r.text[:200]}")
    if playlist_name:
        try:
            pid = find_or_create_playlist(token, playlist_name, log, playlist_description)
            r = requests.post(f"{API}/playlistItems?part=snippet", headers=_auth(token), timeout=60,
                              json={"snippet": {"playlistId": pid,
                                                "resourceId": {"kind": "youtube#video",
                                                               "videoId": video_id}}})
            if r.ok:
                log(f"[youtube] added to playlist {playlist_name}")
            else:
                log(f"[youtube] WARNING playlist add failed HTTP {r.status_code}: {r.text[:200]}")
        except Exception as e:  # noqa: BLE001
            log(f"[youtube] WARNING playlist error: {e}")
    if comment_text:
        post_comment(token, video_id, comment_text, log)
    return video_id

def post_comment(token, video_id, text, log=print):
    """Insert the engagement comment (non-fatal). Pinning is not in
    the YouTube API: owner pins it in Studio after publish."""
    try:
        r = requests.post(f"{API}/commentThreads?part=snippet",
                          headers=_auth(token), timeout=60, json={
                              "snippet": {"videoId": video_id,
                                          "topLevelComment": {"snippet": {
                                              "textOriginal": text}}}})
        if r.ok:
            log("[youtube] engagement comment posted "
                "(pin it in Studio - pinning is not in the API)")
        else:
            log(f"[youtube] WARNING comment failed HTTP {r.status_code}: "
                f"{r.text[:200]} (non-fatal; post manually after publish)")
    except Exception as e:  # noqa: BLE001
        log(f"[youtube] WARNING comment error: {e} (non-fatal)")

def find_or_create_playlist(token, name, log=print, description=None):
    r = requests.get(f"{API}/playlists?part=snippet&mine=true&maxResults=50",
                     headers=_auth(token), timeout=60)
    r.raise_for_status()
    for item in r.json().get("items", []):
        if item["snippet"]["title"] == name:
            if description and not item["snippet"].get("description"):
                requests.put(f"{API}/playlists?part=snippet",
                             headers=_auth(token), timeout=60, json={
                                 "id": item["id"],
                                 "snippet": {"title": name,
                                             "description": description}})
                log(f"[youtube] playlist description set: {name}")
            return item["id"]
    r = requests.post(f"{API}/playlists?part=snippet,status", headers=_auth(token), timeout=60,
                      json={"snippet": {"title": name, "description": description or ""},
                            "status": {"privacyStatus": "public"}})
    r.raise_for_status()
    log(f"[youtube] created playlist {name}")
    return r.json()["id"]
