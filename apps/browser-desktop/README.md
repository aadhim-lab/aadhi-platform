# AADHI Browser for Windows, Linux and macOS

This Electron desktop preview shares the same toolbar, start page, Inter font,
and theme controls across Windows, Linux and macOS. It supports tabs, HTTP and HTTPS navigation, and an AI workspace
shortcut. The profile keeps up to 100 distinct pages across launches. Clear
history removes this list. Website permissions are denied, and remote pages
are separate from the app toolbar and its IPC interface. The Downloads panel shows current-session
transfers, lets you cancel active downloads, and reveals completed files in the
system file manager. Chromium handles the save prompt.

Use the star beside the Bookmarks menu to save or remove the current page.
Select a bookmark from the menu to reopen it in the current tab. Bookmarks
are stored in the local browser profile and survive a restart.

Run `npm ci` then `npm start` in this directory. Desktop CI verifies
the extracted preview archive by launching the packaged executable. It checks
start-page rendering, local navigation and the bundled Inter
font. CI publishes the archive with a start-screen screenshot. Run `npm test`
separately for the source-level downloads, bookmarks, history and isolation suite. On Linux extract the archive and launch `electron`. On macOS extract
the archive and launch `Electron.app`. These are development previews.

On Windows, extract the shared preview archive and launch `electron.exe`.
The separate Windows WebView2 preview lives in `apps/desktop-browser`. Android and iPhone
are separate app targets. The iPhone implementation targets WKWebView. The
five-platform product goal includes consistent browsing and AADHI workspace
access, with platform-appropriate packaging and distribution.

## Windows x64 installer

Download `AADHI-Browser-Setup.exe` from the Windows setup artifact in the
cross-platform desktop browser workflow. Setup installs for the current user
without administrator access, adds Start Menu and desktop shortcuts, and
registers AADHI Browser under Installed apps. Close the browser before
installing a newer build or uninstalling. Uninstall removes the application and
shortcuts and retains the browser profile.

The main-branch workflow signs and verifies the setup executable when both
`AADHI_SIGNING_PFX_BASE64` and `AADHI_SIGNING_PFX_PASSWORD` are configured
with an authorized, exportable Authenticode signing identity. Use an approved
hardware-backed signing service if the publisher key cannot be exported.
Without configured credentials the artifact is an unsigned preview. The
generated uninstaller and bundled binaries are outside this signing step.

### Desktop browsing modes

Every launch starts in Child Mode. Ordinary browsing requests in the child
profile are restricted to the exact HTTPS origin `https://aadhi.online`.
External links and downloads are unavailable. The allowlist limits site access;
content supplied by the allowed workspace still requires its own controls.
An explicit mode change closes open tabs and switches the website session.
Adult Mode allows general browsing. This is a local browsing preference and
can be changed by anyone with access to the browser.

In desktop Child Mode, choose **Set parent PIN** to require a PIN before
switching to Adult Mode. Set it before sharing a browser profile. The PIN is
local to the OS user profile, and a user with access to its files can reset the
profile. It does not sync to other devices.
