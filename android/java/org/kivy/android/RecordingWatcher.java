package org.kivy.android;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import java.io.File;

/**
 * Starts and stops RecordingService when the Python app creates or deletes
 * files/recording.flag. PySide has no JNI bindings, so a flag file is how the Qt side
 * asks for the foreground service Android requires to keep the microphone working
 * while the screen is off or another app is open. Copied into the build by p4a_hooks.py.
 */
public final class RecordingWatcher implements Runnable {
    private static final String TAG = "VerseLensRecording";
    private static RecordingWatcher instance;

    private final Activity activity;
    private final File flag;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private static final int NOTIFICATION_REQUEST = 0x5e70;
    private boolean running;
    private boolean askedForNotifications;

    private RecordingWatcher(Activity activity) {
        this.activity = activity;
        this.flag = new File(activity.getFilesDir(), "recording.flag");
    }

    public static void start(Activity activity) {
        if (instance != null) {
            return;
        }
        instance = new RecordingWatcher(activity);
        // Nothing can be recording while the activity is being created; a flag left by
        // a crash must not start the service.
        instance.flag.delete();
        instance.handler.post(instance);
    }

    @Override
    public void run() {
        boolean wanted = flag.exists();
        if (wanted != running) {
            Intent intent = new Intent(activity, RecordingService.class);
            try {
                if (wanted) {
                    askForNotifications();
                    if (Build.VERSION.SDK_INT >= 26) {
                        activity.startForegroundService(intent);
                    } else {
                        activity.startService(intent);
                    }
                } else {
                    activity.stopService(intent);
                }
                running = wanted;
            } catch (RuntimeException e) {
                Log.e(TAG, "Could not " + (wanted ? "start" : "stop") + " the recording service", e);
            }
        }
        handler.postDelayed(this, 500);
    }

    /** Android 13+ hides the "recording" notification unless the app may post notifications. */
    private void askForNotifications() {
        if (askedForNotifications || Build.VERSION.SDK_INT < 33) {
            return;
        }
        askedForNotifications = true;
        String permission = "android.permission.POST_NOTIFICATIONS";
        if (activity.checkSelfPermission(permission) != PackageManager.PERMISSION_GRANTED) {
            activity.requestPermissions(new String[] {permission}, NOTIFICATION_REQUEST);
        }
    }
}
