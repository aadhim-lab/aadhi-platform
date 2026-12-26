"""YouTube through Google's API: sign-in, the person's channel, and uploading a video.

Aadhi is registered with Google once (AADHI_GOOGLE_CLIENT_ID, AADHI_GOOGLE_CLIENT_SECRET). Each organization signs in
with its own Google account. Uploads use a resumable session: after a break, Google says how much it has, so a video
is never uploaded twice.
"""
import json
import os
import re
from urllib.parse import urlencode, urlsplit

from . import connector_http
from .social_api import Busy, SignInEnded, SocialError, Unsure

UPLOAD = "https://www.googleapis.com/auth/youtube.upload"
SCOPES = (UPLOAD, "https://www.googleapis.com/auth/youtube.readonly")
_LIMITED = {"quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded", "uploadLimitExceeded"}


def configured():
    return bool(os.environ.get("AADHI_GOOGLE_CLIENT_ID") and os.environ.get("AADHI_GOOGLE_CLIENT_SECRET"))


def _place(usual):
    # The address changes only in tests, against a stand-in for Google.
    return (os.environ.get("AADHI_GOOGLE_API_URL") or usual).rstrip("/")


def login_url(redirect, state):
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
        "client_id": os.environ["AADHI_GOOGLE_CLIENT_ID"], "redirect_uri": redirect, "response_type": "code", "scope": " ".join(SCOPES), "state": state,
        "access_type": "offline", "prompt": "consent select_account"})  # consent: Google gives the lasting key only then


def _request(method, url, *, headers=None, body=None, timeout=60, changes=False):
    try:
        status, answered, raw = connector_http.request(method, url, headers=headers, body=body, timeout=timeout)
    except connector_http.EgressError as exc:
        raise Busy("Google could not be reached") from exc
    except OSError as exc:
        raise (Unsure if changes else Busy)("The connection to YouTube broke") from exc
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    return status, answered, data if isinstance(data, dict) else {}


def _refuse(status, data, changes=False):
    error = data.get("error")
    if isinstance(error, str):  # the sign-in service
        if error in ("invalid_grant", "unauthorized_client"):
            raise SignInEnded("Google ended the connection to this channel. Connect it again.")
        raise SocialError("Google refused this: " + str(data.get("error_description") or error)[:300])
    error = error if isinstance(error, dict) else {}
    reasons = {str(e.get("reason")) for e in error.get("errors") or [] if isinstance(e, dict)}
    if reasons & _LIMITED or status == 429:
        raise Busy("YouTube takes no more videos from this channel or from Aadhi for now")
    if "youtubeSignupRequired" in reasons:
        raise SocialError("This Google account has no YouTube channel yet. Make one on YouTube first.")
    if status == 401:
        raise SignInEnded("Google ended the connection to this channel. Connect it again.")
    if status >= 500:
        raise (Unsure if changes else Busy)(f"YouTube did not answer properly (HTTP {status})")
    raise SocialError("YouTube refused this: " + re.sub(r"<[^>]+>", "", str(error.get("message") or f"HTTP {status}"))[:300])


def _token(**values):
    body = urlencode({"client_id": os.environ["AADHI_GOOGLE_CLIENT_ID"], "client_secret": os.environ["AADHI_GOOGLE_CLIENT_SECRET"], **values}).encode()
    status, _, data = _request("POST", _place("https://oauth2.googleapis.com") + "/token", headers={"Content-Type": "application/x-www-form-urlencoded"}, body=body)
    if status != 200 or not data.get("access_token"):
        _refuse(status, data)
    return data


def channels_of(code, redirect):
    """The channel of the person who just signed in, with the lasting key to it."""
    given = _token(grant_type="authorization_code", code=code, redirect_uri=redirect)
    if UPLOAD not in str(given.get("scope") or "").split() or not given.get("refresh_token"):
        raise SocialError("Aadhi was not allowed to upload videos. Connect again, and tick every box that Google shows.")
    status, _, data = _request("GET", _place("https://www.googleapis.com") + "/youtube/v3/channels?part=snippet&mine=true", headers={"Authorization": "Bearer " + given["access_token"]})
    if status != 200:
        _refuse(status, data)
    return [{"id": str(c["id"]), "name": str((c.get("snippet") or {}).get("title") or "Channel")[:120], "token": given["refresh_token"]} for c in data.get("items") or [] if c.get("id")]


def access(refresh_token):
    return _token(grant_type="refresh_token", refresh_token=refresh_token)["access_token"]


def revoke(refresh_token):
    _request("POST", _place("https://oauth2.googleapis.com") + "/revoke", headers={"Content-Type": "application/x-www-form-urlencoded"}, body=urlencode({"token": refresh_token}).encode(), timeout=15)


def begin(token, title, description, privacy, kids, kind, size):
    """Opens an upload. Nothing is on YouTube until all of the video has arrived."""
    body = json.dumps({"snippet": {"title": title, "description": description}, "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": kids}}).encode()
    status, answered, data = _request("POST", _place("https://www.googleapis.com") + "/upload/youtube/v3/videos?uploadType=resumable&part=snippet%2Cstatus", body=body,
                                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": kind})
    if status != 200:
        _refuse(status, data)
    place = answered.get("location") or ""
    host = urlsplit(place).hostname or ""
    if not (host.endswith(".googleapis.com") or os.environ.get("AADHI_GOOGLE_API_URL") and place.startswith(_place(""))):
        raise Busy("YouTube did not open the upload")
    return place


def send(token, place, data, kind, started):
    """Uploads what is still missing. Returns the id of the video."""
    headers, first, total = {"Authorization": "Bearer " + token, "Content-Type": kind}, 0, len(data)
    if started:
        status, answered, said = _request("PUT", place, headers={**headers, "Content-Range": f"bytes */{total}"}, body=b"", changes=True)
        if status in (200, 201):
            return str(said["id"])
        if status == 404:
            raise SocialError("The upload to YouTube broke off. Check your channel, then approve this post again.")
        if status != 308:
            _refuse(status, said, changes=True)
        have = re.fullmatch(r"bytes=0-(\d+)", answered.get("range") or "")
        first = int(have.group(1)) + 1 if have else 0
    if first:
        headers["Content-Range"] = f"bytes {first}-{total - 1}/{total}"
    status, _, said = _request("PUT", place, headers=headers, body=data[first:], timeout=300, changes=True)
    if status in (200, 201) and said.get("id"):
        return str(said["id"])
    if status == 308 or status < 400:
        raise Unsure("YouTube has not received the whole video yet")
    return _refuse(status, said, changes=True)
