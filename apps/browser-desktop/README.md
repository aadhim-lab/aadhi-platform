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
