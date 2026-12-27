**Alpha version**: it works, but it has not been used much yet. Keep backups of your projects.

## Download

- **Windows**: `Cutlery-…-windows.exe`, a single file: no installation needed.
- **macOS** (Apple Silicon, M1 and newer): `Cutlery-…-macos.dmg`, open it and drag Cutlery into Applications.

## Updates

When a new version is out, Cutlery asks at start whether to download it.
It downloads the new version, replaces itself and reopens, on Windows and on macOS.
To check right away, open **About** (under the tool list) and press **Check for updates**.

## First launch

The app is not signed yet, so the system asks for confirmation the first time:

- **Windows**: SmartScreen shows "Windows protected your PC": click **More info > Run anyway**.
- **macOS**: open the app, close the warning, then go to **System Settings > Privacy & Security** and click **Open Anyway**.
  If macOS says the app "is damaged", run this in Terminal once:
  `xattr -dr com.apple.quarantine /Applications/Cutlery.app`

## Tools

- **Project Manager**: copies a project, all its media and its masks into one folder, without changing anything; can also remove Content Credentials from the copies
- **Convert to older version**: saves a copy of a project that an older Premiere (2026 back to 2020) can open
- **Remove Content Credentials**: removes C2PA metadata from PNG images and MP4/MOV videos (e.g. from Gemini/Veo) without recompressing: in a folder, or every one imported in a project
- **Clean media cache**: empties Premiere's media cache and peak files, and After Effects' disk cache (you choose which versions)
