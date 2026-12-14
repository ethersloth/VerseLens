# VerseLens

**King James Bible · Notes & Study** — an offline King James Bible for Android and Linux, built with Python and Qt (PySide6).

<img src="assets/verselens_icon.png" width="96" alt="VerseLens icon">

## Features

- The Authorized King James Version, with the translators' added words in *italics* as in printed editions and the words of Jesus in red (can be turned off)
- Read by chapter, single verse, or verse range; reopens where you left off
- Notes on a verse, a passage (e.g. Romans 8:28–30) or a whole chapter, saved automatically as you type
- A Notes page to find, filter by `#tag`, and jump to any note; export them all as a Markdown document
- Bookmarks and five highlight colours, listed together on one page
- Record a sermon while you follow along: recording continues while you read, take notes, switch apps or turn the screen off; **Time** in a note inserts the recording time; recordings are linked to the chapter you were reading and can be played back, renamed, saved as `.m4a` files or deleted
- Back up and restore notes, bookmarks and highlights to a file
- Fast full-text search: words match their beginnings (*faith* finds *faithful*), "quoted phrases" match exactly, matches are highlighted
- Phone and tablet layouts, portrait and landscape: the text uses the full width of the screen, and on wide screens the note editor opens beside it
- Light and dark themes (follows the system setting by default)
- Everything works offline; your notes and recordings stay on your device (recordings are not part of the notes backup — save copies of the ones you want to keep)

The KJV is public domain in most of the world; in the United Kingdom it is subject to perpetual Crown copyright.

## Install

Download from the [latest release](../../releases/latest):

- **Android:** `VerseLens-<version>.apk` — open it on your phone and allow installing from that source.
- **Linux (x86_64):** `VerseLens-<version>-x86_64.AppImage` — `chmod +x` it and run.

## Run from source

```bash
git clone https://github.com/ethersloth/VerseLens.git
cd VerseLens
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

The scripture text is in `data/bible.db` (KJV only, about 5 MB). User notes, bookmarks, highlights and settings are stored separately in the operating system's application-data directory (`annotations.db`), so replacing `data/bible.db` never touches them. Notes made with VerseLens 0.1.x (which had several translations) are merged into the KJV notes the first time 0.2 starts; the old tables are left in place.

`tools/make_kjv_db.py` rebuilds `data/bible.db` from the multi-translation database published with v0.1.1.

## Build the Linux AppImage

```bash
tools/build_appimage.sh
```

This runs the tests, compiles the app with Nuitka and writes `VerseLens-<version>-x86_64.AppImage` to the repository root. It needs [uv](https://docs.astral.sh/uv/) (the first run creates a build venv beside the repository with uv's portable Python 3.13, PySide6 and Nuitka) and `appimagetool-x86_64.AppImage` from [appimagetool releases](https://github.com/AppImage/appimagetool/releases) in the repository root. The AppImage needs at least the glibc version of the machine that builds it; the script prints it.

## Build for Android

The Android build uses [buildozer](https://buildozer.readthedocs.io/) with PySide6's Qt bootstrap for python-for-android.

1. Build the PySide6 and shiboken6 Android (aarch64, CPython 3.11) wheels from [pyside-setup](https://code.qt.io/cgit/pyside/pyside-setup.git/) and point `wheel_pyside` / `wheel_shiboken` in `pysidedeploy.spec` at them.
2. Run `pyside6-android-deploy` once to download the Android SDK/NDK and generate `deployment/` (Qt jars and recipes).
3. Update the machine-specific paths in `buildozer.spec` and `pysidedeploy.spec` (`android.ndk_path`, `android.sdk_path`, `p4a.local_recipes`, `android.add_jars`, `icon.filename`, `bin_dir`).
4. From a Python 3.11 environment with buildozer installed:

   ```bash
   python -m buildozer android debug
   ```

Run buildozer directly rather than through `pyside6-android-deploy` after the first run: the deploy tool regenerates `buildozer.spec` and drops the `source.exclude_*` and `p4a.hook` lines.

`p4a_hooks.py` (wired in through `p4a.hook`) patches python-for-android Qt bootstrap problems at build time:

- The PySide6 modules `QtCore/QtGui/QtWidgets.abi3.so` are renamed `lib*.abi3.so`, because Android only installs native libraries whose names start with `lib`. Without this the app fails to start ("Can't find …/QtWidgets.abi3.so").
- The bootstrap's "Click again to close the app" Back-key handler is removed so the Back button reaches the app and goes back a page.
- The activity's `onActivityResult` is made to call `super`, so results from the system file picker reach Qt (export, backup and restore).

It also adds what sermon recording needs on Android:

- Qt Multimedia's backend plugins and `Qt6AndroidMultimedia.jar` (only present inside the bundled PySide6) are copied into the APK, and `Qt6Multimedia` is added to the libraries Qt's loader loads at startup, because its Android setup runs in `JNI_OnLoad`, which a Python import never triggers.
- `android/java` (`RecordingService`, a microphone foreground service with a "VerseLens is recording" notification, and `RecordingWatcher`, which starts it while the app holds `files/recording.flag`) is compiled in and started from the activity. PySide6 has no JNI bindings, so the flag file is how Python asks for the service.
- The manifest gets the service and Qt's `android.app.background_running` flag, so Qt doesn't suspend the app (and the recorder) when the screen turns off.

## License

The VerseLens code is released under the [MIT License](LICENSE). The King James text is in the public domain (outside the United Kingdom).
