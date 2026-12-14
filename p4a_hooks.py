"""python-for-android build hooks (wired in through buildozer.spec p4a.hook).

The qt bootstrap preloads the PySide6 modules (QtCore.abi3.so, QtGui.abi3.so,
QtWidgets.abi3.so) from the app's native library directory. Android's package
installer only extracts files named lib*.so into that directory, so those
modules were never on disk and QtLoader failed at startup with
"Can't find .../lib/arm64/QtWidgets.abi3.so". Give them a lib prefix in the
dist and point libs.xml at the new names. Python still imports PySide6 from
the bundled site-packages copy; this only fixes the Java-side preload.

It also fixes two problems in the bootstrap's activity (see below): it swallowed the
Back key, and it never passed activity results (the file picker) on to Qt.

Finally it adds sermon recording support: copies android/java (RecordingService, a
microphone foreground service, and RecordingWatcher, which starts it when the app
creates files/recording.flag), starts the watcher from the activity, and declares the
service plus Qt's background_running flag in the manifest so recording continues while
the screen is off. Qt Multimedia's backend plugins and Java classes are not part of the
dist the PySide6 recipe produced, so they are copied in from the bundled PySide6 too.
"""
import os
import re
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join("src", "main", "AndroidManifest.xml")
JAVA_DIR = os.path.join("src", "main", "java")

LIBS_XML = os.path.join("src", "main", "res", "values", "libs.xml")
ACTIVITY_JAVA = os.path.join("src", "main", "java", "org", "kivy", "android", "PythonActivity.java")

# The bootstrap's activity swallows the Back key ("Click again to close the app") before
# Qt sees it, so the app's own Back handling never ran and a second press quit the app.
# Hand Back to Qt instead; the app closes itself when Back is pressed on the reader.
BACK_INTERCEPT_RE = re.compile(
    r"(if \(keyCode != KeyEvent\.KEYCODE_BACK\) \{\s*return super\.onKeyDown\(keyCode, event\);\s*\})"
    r".*?(return super\.onKeyDown\(keyCode, event\);)",
    re.S,
)

# The activity's onActivityResult never calls super, so Qt never hears back from the
# system file picker (QFileDialog): the chosen document is created but stays empty.
ACTIVITY_RESULT = (
    "protected void onActivityResult(int requestCode, int resultCode, Intent intent) {\n"
)
ACTIVITY_RESULT_FIX = ACTIVITY_RESULT + "        super.onActivityResult(requestCode, resultCode, intent);\n"

ON_CREATE_ANCHOR = '        Log.v(TAG, "Did super onCreate");\n'
WATCHER_START = "        RecordingWatcher.start(this);\n"

SERVICE_XML = (
    '        <service android:name="org.kivy.android.RecordingService"\n'
    '                 android:foregroundServiceType="microphone"\n'
    '                 android:exported="false" />\n'
)
# Without this Qt suspends the app when the screen turns off, which would stop the
# recorder even though the service keeps the process alive.
BACKGROUND_META = '<meta-data android:name="android.app.background_running" android:value="true"/>'


def before_apk_assemble(toolchain):
    # Runs with the dist directory as the working directory.
    renamed = set()
    for arch in os.listdir("libs"):
        arch_dir = os.path.join("libs", arch)
        if not os.path.isdir(arch_dir):
            continue
        for name in os.listdir(arch_dir):
            if name.endswith(".so") and not name.startswith("lib"):
                src = os.path.join(arch_dir, name)
                dst = os.path.join(arch_dir, "lib" + name)
                os.replace(src, dst)
                renamed.add(name)
                print(f"[p4a_hooks] {src} -> {dst}")

    with open(LIBS_XML, encoding="utf-8") as f:
        xml = f.read()
    # Items look like <item>arm64-v8a;QtWidgets.abi3.so</item>.
    fixed = re.sub(r"(<item>[^;<]+;)(?!lib)([^<]+\.so</item>)", r"\1lib\2", xml)
    if fixed != xml:
        with open(LIBS_XML, "w", encoding="utf-8") as f:
            f.write(fixed)
        print(f"[p4a_hooks] lib-prefixed load_local_libs in {LIBS_XML}")
    if not renamed and fixed == xml:
        print("[p4a_hooks] nothing to rename")

    with open(ACTIVITY_JAVA, encoding="utf-8") as f:
        java = f.read()
    if "Click again to close the app" in java:
        patched, n = BACK_INTERCEPT_RE.subn(r"\1\n        \2", java)
        if n != 1:
            raise RuntimeError("p4a_hooks: PythonActivity.onKeyDown changed upstream; update BACK_INTERCEPT_RE")
        with open(ACTIVITY_JAVA, "w", encoding="utf-8") as f:
            f.write(patched)
        print(f"[p4a_hooks] Back key handed to Qt in {ACTIVITY_JAVA}")
        java = patched
    if ACTIVITY_RESULT_FIX not in java:
        if java.count(ACTIVITY_RESULT) != 1:
            raise RuntimeError("p4a_hooks: PythonActivity.onActivityResult changed upstream; update ACTIVITY_RESULT")
        java = java.replace(ACTIVITY_RESULT, ACTIVITY_RESULT_FIX)
        with open(ACTIVITY_JAVA, "w", encoding="utf-8") as f:
            f.write(java)
        print(f"[p4a_hooks] onActivityResult forwarded to Qt in {ACTIVITY_JAVA}")

    add_recording_support(java)


def add_multimedia_backend():
    """Qt on Android loads plugins only from the native library directory (files named
    libplugins_<type>_*.so); the multimedia ones exist only inside the Python bundle."""
    for arch in os.listdir("libs"):
        arch_dir = os.path.join("libs", arch)
        pyside = os.path.join(f"_python_bundle__{arch}", "_python_bundle", "site-packages", "PySide6")
        plugins = os.path.join(pyside, "Qt", "plugins", "multimedia")
        if not os.path.isdir(arch_dir) or not os.path.isdir(plugins):
            continue
        for name in sorted(os.listdir(plugins)):
            if name.startswith("libplugins_multimedia_") and name.endswith(".so"):
                shutil.copyfile(os.path.join(plugins, name), os.path.join(arch_dir, name))
                print(f"[p4a_hooks] bundled {name}")
        # Qt Multimedia sets up its Java side (audio devices, the app context) in
        # JNI_OnLoad, which runs only when Java loads the library. Python's import uses
        # dlopen, so have Qt's loader load it at startup, as androiddeployqt would.
        if os.path.exists(os.path.join(arch_dir, f"libQt6Multimedia_{arch}.so")):
            with open(LIBS_XML, encoding="utf-8") as f:
                xml = f.read()
            for lib in (f"Qt6Network_{arch}", f"Qt6Multimedia_{arch}"):
                item = f"<item>{arch};{lib}</item>"
                if item not in xml:
                    core = f"<item>{arch};Qt6Core_{arch}</item>"
                    if xml.count(core) != 1:
                        raise RuntimeError("p4a_hooks: Qt6Core not found in libs.xml qt_libs")
                    xml = xml.replace(core, core + "\n        " + item)
                    print(f"[p4a_hooks] {lib} added to qt_libs")
            with open(LIBS_XML, "w", encoding="utf-8") as f:
                f.write(xml)
        jar = os.path.join(pyside, "jar", "Qt6AndroidMultimedia.jar")
        if os.path.exists(jar):
            shutil.copyfile(jar, os.path.join("src", "main", "libs", "Qt6AndroidMultimedia.jar"))
    with open("build.gradle", encoding="utf-8") as f:
        gradle = f.read()
    line = "    implementation files('src/main/libs/Qt6AndroidMultimedia.jar')\n"
    anchor = "    implementation files('src/main/libs/Qt6AndroidBindings.jar')\n"
    if os.path.exists(os.path.join("src", "main", "libs", "Qt6AndroidMultimedia.jar")) and line not in gradle:
        if gradle.count(anchor) != 1:
            raise RuntimeError("p4a_hooks: Qt jars not found in build.gradle")
        with open("build.gradle", "w", encoding="utf-8") as f:
            f.write(gradle.replace(anchor, anchor + line))
        print("[p4a_hooks] Qt6AndroidMultimedia.jar added to build.gradle")


def add_recording_support(java):
    add_multimedia_backend()
    src_root = os.path.join(HERE, "android", "java")
    for dirpath, _, files in os.walk(src_root):
        for name in files:
            if name.endswith(".java"):
                rel = os.path.relpath(os.path.join(dirpath, name), src_root)
                dst = os.path.join(JAVA_DIR, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(os.path.join(dirpath, name), dst)
                print(f"[p4a_hooks] copied {rel}")

    if WATCHER_START not in java:
        if java.count(ON_CREATE_ANCHOR) != 1:
            raise RuntimeError("p4a_hooks: PythonActivity.onCreate changed upstream; update ON_CREATE_ANCHOR")
        java = java.replace(ON_CREATE_ANCHOR, ON_CREATE_ANCHOR + WATCHER_START)
        with open(ACTIVITY_JAVA, "w", encoding="utf-8") as f:
            f.write(java)
        print("[p4a_hooks] RecordingWatcher started from PythonActivity.onCreate")

    with open(MANIFEST, encoding="utf-8") as f:
        manifest = f.read()
    changed = False
    if "RecordingService" not in manifest:
        if manifest.count("</application>") != 1:
            raise RuntimeError("p4a_hooks: unexpected AndroidManifest.xml layout")
        manifest = manifest.replace("</application>", SERVICE_XML + "    </application>")
        changed = True
    if BACKGROUND_META not in manifest:
        # Qt reads it from the activity's meta-data, not the application's.
        anchor = "        </activity>"
        if manifest.count(anchor) != 1:
            raise RuntimeError("p4a_hooks: expected exactly one </activity> in AndroidManifest.xml")
        manifest = manifest.replace(anchor, "            " + BACKGROUND_META + "\n" + anchor)
        changed = True
    if changed:
        with open(MANIFEST, "w", encoding="utf-8") as f:
            f.write(manifest)
        print("[p4a_hooks] recording service + background_running added to AndroidManifest.xml")
