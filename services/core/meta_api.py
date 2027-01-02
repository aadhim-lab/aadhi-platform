"""Facebook Pages and Instagram through Meta's Graph API: sign-in, the pages a person manages, and publishing.

Aadhi is registered with Meta once (AADHI_META_APP_ID, AADHI_META_APP_SECRET). Each organization then signs in with
its own Facebook account and chooses its own pages. Nothing here is retried: social.py knows what may be sent again.
"""
import hashlib
import hmac
import json
import os
from urllib.parse import urlencode

from . import connector_http
from .social_api import Busy, SignInEnded, SocialError, Unsure

SCOPES = ("pages_show_list", "pages_read_engagement", "pages_manage_posts", "instagram_basic", "instagram_content_publish", "business_management")
_LIMITED = {4, 17, 32, 341, 613, 80001, 80002, 80006}


def configured():
    return bool(os.environ.get("AADHI_META_APP_ID") and os.environ.get("AADHI_META_APP_SECRET"))


def _version():
    return os.environ.get("AADHI_META_API_VERSION") or "v26.0"


def _base():
    # The address changes only in tests, against a stand-in for Meta.
    return (os.environ.get("AADHI_META_GRAPH_URL") or "https://graph.facebook.com").rstrip("/") + "/" + _version()


def login_url(redirect, state):
    values = {"client_id": os.environ["AADHI_META_APP_ID"], "redirect_uri": redirect, "state": state, "response_type": "code"}
    if os.environ.get("AADHI_META_CONFIG_ID"):  # Facebook Login for Business keeps the permissions in a configuration
        values["config_id"] = os.environ["AADHI_META_CONFIG_ID"]
    else:
        values["scope"] = ",".join(SCOPES)
    return f"https://www.facebook.com/{_version()}/dialog/oauth?" + urlencode(values)


def _call(method, path, token=None, timeout=60, **values):
    values = {k: v for k, v in values.items() if v is not None}
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
        values["appsecret_proof"] = hmac.new(os.environ["AADHI_META_APP_SECRET"].encode(), token.encode(), hashlib.sha256).hexdigest()
    url, body = _base() + path, None
    if method == "GET":
        url += "?" + urlencode(values)
    else:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = urlencode(values).encode()
    changes = method != "GET"
    try:
        status, _, raw = connector_http.request(method, url, headers=headers, body=body, timeout=timeout)
    except connector_http.EgressError as exc:
        raise Busy("Meta could not be reached") from exc  # refused before anything was sent
    except OSError as exc:
        raise (Unsure if changes else Busy)("The connection to Meta broke") from exc
    try:
        data = json.loads(raw)
    except ValueError:
        data = None
    if status < 400 and isinstance(data, dict) and "error" not in data:
        return data
    error = data.get("error") if isinstance(data, dict) and isinstance(data.get("error"), dict) else {}
    code, said = error.get("code"), str(error.get("error_user_msg") or error.get("message") or f"HTTP {status}")[:300]
    if code in _LIMITED or status == 429:
        raise Busy("Meta is limiting how often this account can be used")
    if code in (102, 190):
        raise SignInEnded("Facebook ended the connection to this account. Connect it again.")
    if status >= 500 or status < 400:
        raise (Unsure if changes else Busy)("Meta did not answer properly: " + said)
    raise SocialError("Meta refused this: " + said)


def pages_of(code, redirect):
    """The pages (and their Instagram accounts) that the person who just signed in allowed Aadhi to use."""
    app = {"client_id": os.environ["AADHI_META_APP_ID"], "client_secret": os.environ["AADHI_META_APP_SECRET"]}
    short = _call("GET", "/oauth/access_token", redirect_uri=redirect, code=code, **app)["access_token"]
    # Pages found with a long-lived token get tokens that do not run out by themselves.
    long = _call("GET", "/oauth/access_token", grant_type="fb_exchange_token", fb_exchange_token=short, **app)["access_token"]
    found, after = [], None
    for _ in range(10):
        answer = _call("GET", "/me/accounts", long, fields="id,name,access_token,instagram_business_account{id,username}", limit=100, after=after)
        for page in answer.get("data") or []:
            if not page.get("access_token"):
                continue
            instagram = page.get("instagram_business_account") or {}
            found.append({"id": str(page["id"]), "name": str(page.get("name") or "Page")[:120], "token": page["access_token"],
                          "instagram": {"id": str(instagram["id"]), "name": str(instagram.get("username") or "Instagram")[:120]} if instagram.get("id") else None})
        paging = answer.get("paging") or {}
        after = (paging.get("cursors") or {}).get("after") if paging.get("next") else None
        if not after:
            break
    return found


def post_to_page(page, token, text, media=None, video=False):
    """Publishes now. Returns the id of the post."""
    if not media:
        made = _call("POST", f"/{page}/feed", token, message=text)
    elif video:
        made = _call("POST", f"/{page}/videos", token, file_url=media, description=text, timeout=180)
    else:
        made = _call("POST", f"/{page}/photos", token, url=media, caption=text, timeout=120)
    return str(made.get("post_id") or made.get("id") or "")


def prepare_instagram(account, token, text, media, video=False):
    """Hands the picture or video to Instagram. Nothing is visible until publish_instagram."""
    made = _call("POST", f"/{account}/media", token, caption=text, timeout=120, **({"media_type": "REELS", "video_url": media} if video else {"image_url": media}))
    return str(made["id"])


def instagram_state(container, token):
    """IN_PROGRESS, FINISHED, PUBLISHED, ERROR or EXPIRED."""
    return str(_call("GET", f"/{container}", token, fields="status_code").get("status_code") or "IN_PROGRESS")


def publish_instagram(account, token, container):
    return str(_call("POST", f"/{account}/media_publish", token, creation_id=container, timeout=120)["id"])


def link_of(network, post, token):
    """The address of a published post, or None: the post is there either way."""
    try:
        field = "permalink" if network == "instagram" else "permalink_url"
        link = str(_call("GET", f"/{post}", token, fields=field, timeout=20).get(field) or "")
    except SocialError:
        return None
    if link.startswith("/"):
        link = "https://www.facebook.com" + link
    return link if link.startswith(("https://www.facebook.com/", "https://www.instagram.com/")) else None
