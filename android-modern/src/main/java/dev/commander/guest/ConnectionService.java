package dev.commander.guest;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.drawable.Icon;
import android.os.Build;
import android.os.IBinder;
import android.os.PowerManager;

/**
 * Keeps the app's process, and so its connection, alive while it is in the background.
 * The page itself asks the host to pause the video then; sound keeps playing.
 */
public class ConnectionService extends Service {
    static final String DISCONNECT = "dev.commander.guest.DISCONNECT";
    private PowerManager.WakeLock awake;

    @Override
    protected void attachBaseContext(Context base) {
        super.attachBaseContext(Prefs.localized(base));
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel("connection", getString(R.string.channel), NotificationManager.IMPORTANCE_LOW));
        Intent open = new Intent(this, MainActivity.class);
        Intent disconnect = new Intent(this, MainActivity.class).setAction(DISCONNECT);
        Notification notification = new Notification.Builder(this, "connection")
                .setSmallIcon(R.drawable.stat)
                .setContentTitle(getString(R.string.staying, intent.getStringExtra("host")))
                .setContentText(getString(R.string.paused))
                .setContentIntent(PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_IMMUTABLE))
                .addAction(new Notification.Action.Builder(
                        Icon.createWithResource(this, android.R.drawable.ic_menu_close_clear_cancel),
                        getString(R.string.disconnect),
                        PendingIntent.getActivity(this, 1, disconnect, PendingIntent.FLAG_IMMUTABLE)).build())
                .setOngoing(true)
                .build();
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(1, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE);
        } else {
            startForeground(1, notification);
        }
        if (awake == null) {
            // With the screen off the processor would sleep and the connection time out.
            awake = getSystemService(PowerManager.class)
                    .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "commander:connection");
            awake.acquire();
        }
        return START_NOT_STICKY;
    }

    /** Swiping the app away ends the connection. */
    @Override
    public void onTaskRemoved(Intent rootIntent) {
        stopSelf();
    }

    @Override
    public void onDestroy() {
        if (awake != null) awake.release();
        awake = null;
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }
}
