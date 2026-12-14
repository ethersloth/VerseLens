[app]
title = VerseLens
package.name = app
package.domain = com.verselens
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,qml,js,db
source.exclude_dirs = VerseLens.AppDir, tools, tests, deployment, bin, .venv, .buildozer, __pycache__, android
source.exclude_patterns = VerseLens.png, *.AppImage, *.apk, p4a_hooks.py
version = 0.2.0
android.release_artifact = apk
requirements = python3==3.11.16,hostpython3==3.11.16,shiboken6,PySide6
orientation = portrait, landscape, portrait-reverse, landscape-reverse
osx.python_version = 3
osx.kivy_version = 1.9.1
fullscreen = 0
android.api = 36
# Android 16 (API 36) turns on predictive back for apps targeting it, which stops the Back
# key reaching Qt; opt out so Back keeps going back a page (see p4a_hooks.py).
android.extra_manifest_application_arguments = android/manifest_application_args.txt
# Install SDK parts by hand (sdkmanager "platforms;android-36"); otherwise buildozer pulls
# pre-release build-tools and stops at their license prompt.
android.skip_update = True
android.archs = arm64-v8a
android.allow_backup = True
ios.kivy_ios_url = https://github.com/kivy/kivy-ios
ios.kivy_ios_branch = master
ios.ios_deploy_url = https://github.com/phonegap/ios-deploy
ios.ios_deploy_branch = 1.10.0
ios.codesign.allowed = false
android.ndk_path = /home/gwhitlock/.pyside6_android_deploy/android-ndk/android-ndk-r27c
android.sdk_path = /home/gwhitlock/.pyside6_android_deploy/android-sdk
p4a.bootstrap = qt
p4a.local_recipes = /home/gwhitlock/Desktop/workspace/VerseLens/deployment/recipes
p4a.hook = p4a_hooks.py
p4a.branch = develop
android.permissions = android.permission.INTERNET, android.permission.RECORD_AUDIO, android.permission.FOREGROUND_SERVICE, android.permission.FOREGROUND_SERVICE_MICROPHONE, android.permission.POST_NOTIFICATIONS, android.permission.WAKE_LOCK
android.add_jars = /home/gwhitlock/Desktop/workspace/VerseLens/deployment/jar/PySide6/jar/Qt6Android.jar,/home/gwhitlock/Desktop/workspace/VerseLens/deployment/jar/PySide6/jar/Qt6AndroidBindings.jar
p4a.extra_args = --qt-libs=Widgets,Gui,Core --load-local-libs=plugins_platforms_qtforandroid --init-classes=
icon.filename = /home/gwhitlock/Desktop/workspace/VerseLens/assets/verselens_icon.png

[buildozer]
log_level = 2
warn_on_root = 1
bin_dir = /home/gwhitlock/Desktop/workspace/VerseLens
