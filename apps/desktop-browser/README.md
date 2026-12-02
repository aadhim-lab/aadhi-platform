# AADHI Browser for Windows

AADHI Browser is a WPF desktop preview using the Microsoft Edge WebView2
Chromium runtime. It supports HTTP and HTTPS sites, multiple tabs, and back,
forward, and reload. The AI workspace shortcut opens `https://aadhi.online/` in
a separate tab. It uses the same web workspace authentication as that address.

Download the Windows x64 preview ZIP from the **AADHI Windows browser** Actions
run, extract all files, and launch `Aadhi.Browser.exe`. Windows needs the
Microsoft Edge WebView2 Runtime installed. The ZIP is a development build.
The toolbar provides session-only history (up to 100 distinct pages), the
WebView2 downloads panel, and a confirmation before clearing the browser profile.
Clearing the profile can sign you out of websites. It leaves downloaded files on disk.
A signed installer, persistent history, and in-page AI assistance are still in development.

To build from source on Windows with .NET 8:

```powershell
dotnet run --project apps/desktop-browser/Aadhi.Browser.csproj
```

The browser uses a profile under `%LOCALAPPDATA%\AADHI\Browser`. Website
permission requests are denied and web content has no host object or messaging
bridge. The browser does not send page contents to the AADHI assistant.
