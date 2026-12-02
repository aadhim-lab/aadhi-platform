# AADHI Browser mobile previews

Android uses Android WebView and iPhone uses WKWebView. Both provide an address
bar and HTTPS browsing, back and forward navigation, reload, and an AI workspace
shortcut to aadhi.online. Both can open, switch, and close up to 12 tabs in the current session. They use the website's existing sign-in flow.

The Android artifact contains a debug APK for test devices. The iPhone artifact
contains a simulator app built without Apple device signing. A physical iPhone
build needs an authorized Apple signing team and a provisioning profile or
TestFlight distribution. Download management and in-page AI are pending.
