# AADHI Browser mobile previews

Android uses Android WebView and iPhone uses WKWebView. Both provide an address
bar and HTTPS browsing, back and forward navigation, reload, and an AI workspace
shortcut to aadhi.online. Both can open, switch, and close up to 12 tabs in the current session. They use the website's existing sign-in flow. The AI Assistant shortcut opens the
authenticated AADHI workspace assistant in a separate tab and preserves the
current page.

Both apps start in Child Mode. Set a local parent PIN before switching to Adult
Mode. Mode changes close all open tabs. Child Mode restricts navigation to
`https://aadhi.online`. Pages on that origin depend on the workspace's own content
controls.

The Android artifact contains a debug APK for test devices. The iPhone artifact
contains a simulator app built without Apple device signing. A physical iPhone
build needs an authorized Apple signing team and a provisioning profile or
TestFlight distribution. Download management is pending.

## Ask AI (AI-first browsing)

Both apps have an **Ask AI** action. Sign in once with your Aadhi workspace
account, then pick Summarise, Key facts, Explain simply, Translate or Action
items, or type a question. The app reads the current page and sends its text
(up to about 4,000 characters, with your instruction) to your Aadhi workspace
assistant only when you choose an action. Android keeps the session in app
private storage; iPhone keeps it in the Keychain. Sign out from the Ask AI screen.
