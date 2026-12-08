# AADHI Browser mobile previews

Android uses Android WebView and iPhone uses WKWebView. Both provide an address
bar and HTTPS browsing, back and forward navigation, reload, and an AI workspace
shortcut to aadhi.online. Both can open, switch, and close up to 12 tabs in the current session. They use the website's existing sign-in flow.

Both apps start in Child Mode. Set a local parent PIN before switching to Adult
Mode. Mode changes close all open tabs. Child Mode restricts navigation to
`https://aadhi.online`. Pages on that origin depend on the workspace's own content
controls.

The Android artifact contains a debug APK for test devices. The iPhone artifact
contains a simulator app built without Apple device signing. A physical iPhone
build needs an authorized Apple signing team and a provisioning profile or
TestFlight distribution. Download management and in-page AI are pending.
