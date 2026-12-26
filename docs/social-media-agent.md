# Social Media Agent

`/social` (menu: Work, Social Media Agent) writes posts for Facebook, Instagram and YouTube from a sentence, and publishes them after a
person's yes, at once or at a chosen time. It is also in the Marketplace and in the team of Orchestration.

## How a post is made

1. An owner or admin connects the business's own accounts: a Facebook Page, the Instagram professional account linked to it, a YouTube channel.
   They sign in at Meta or Google. Aadhi never sees the password and stores only the access it is given, encrypted.
2. A person says what to post. If they choose, Aadhi also reads one list from a connected system (products, events). Lists about people or
   money are not offered, and private columns are left out.
3. The organization's AI model writes a version for each network. Figures, addresses and phone numbers that nobody gave are marked, so that
   the person checks them. When no model answers, the person's own words are used and the page says so.
4. The browser draws the picture, or the video for YouTube, with the engine of [Video Maker](video-maker.md). People can use their own JPEG, PNG or MP4 file instead.
5. An owner or admin approves here or in Approvals. The approval counts only for the version that was on the screen.
6. The worker publishes it. **Nothing is published without an approval**, and "Stop all agents" stops publishing too.

If the answer of a network is lost, the post becomes **Please check** and is not sent again: the person says if it is there. This prevents double posts.

## Turning it on

Without the settings below, people can write posts, copy the text and save the picture; connecting is not offered. The settings are in
`/etc/aadhi/platform.env`, see [configuration](configuration.md#social-media).

Register both apps in the name of the business, not a person. The redirect address of both is `https://aadhi.online/social`.

**Meta (Facebook and Instagram)**
1. Create a Business app at developers.facebook.com, add Facebook Login (for Business) and enter the redirect address.
2. Set `AADHI_META_APP_ID` and `AADHI_META_APP_SECRET` (and `AADHI_META_CONFIG_ID` with Facebook Login for Business).
3. People with a role in the app can now test with their own Page.
4. For all other businesses, pass Meta's [App Review](https://developers.facebook.com/docs/instagram-platform/app-review) for
   `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `instagram_basic`, `instagram_content_publish` and `business_management`.
   It asks for a privacy policy, a description and a screen recording for each permission.

**Google (YouTube)**
1. Create a project in Google Cloud, turn on YouTube Data API v3, and create an OAuth client of the type Web application with the redirect address.
2. Set `AADHI_GOOGLE_CLIENT_ID` and `AADHI_GOOGLE_CLIENT_SECRET`.
3. While the app is in Testing, only listed test users (up to 100) can connect, and
   [their access ends after 7 days](https://support.google.com/cloud/answer/15549945).
4. For everyone, publish the app and pass Google's
   [verification](https://developers.google.com/identity/protocols/oauth2/production-readiness/sensitive-scope-verification) for
   `youtube.upload` and `youtube.readonly`. It asks for a justification and a demo video.

## Files

| File | Purpose |
|---|---|
| `services/core/social.py` | Tables `social_*`, writing, checks, approvals, publishing (`tick`, run by the worker) |
| `services/core/meta_api.py`, `youtube_api.py`, `social_api.py` | The networks, and the errors they share |
| `apps/workspace/social.jsx` | The page |
| `tests/fake_networks.py` | Stand-in for Meta and Google, used by the tests |

## Limits

- Posts only. Paid ads, WhatsApp, Google Ads, LinkedIn, X and TikTok are not built.
- The browser saves the picture or video when the person approves, so a post without a file of its own can't be approved outside the browser.
- A picture can have 8 MB and a video 40 MB (nginx allows 45 MB, `deploy/vps1/proxy-platform.inc`).
- YouTube allows a project 100 uploads a day by default, for all organizations together.
- Facebook and Instagram fetch files from `/social-media/…`, a secret address that works only while the post goes out and for an hour after it.
