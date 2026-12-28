package dev.commander.guest;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.content.SharedPreferences;
import android.net.Uri;
import android.net.http.SslCertificate;
import android.net.http.SslError;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.InputDevice;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.Switch;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.IOException;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Finds a host or asks for its address, then shows the host's guest page full screen. */
public class MainActivity extends Activity {
    private static final Pattern ADDRESS =
            Pattern.compile("(?:https?://)?([A-Za-z0-9][A-Za-z0-9.-]*)(?::(\\d{1,5}))?/?");
    private static final int DISCOVERY_PORT = 47811;
    // T3 Code's dark palette
    private static final int BG = 0xFF000000, CARD = 0xFF111111, FG = 0xFFF5F5F5, MUTED = 0xFFA1A1A1;
    private static final int BORDER = 0xFF262626, INPUT = 0xFF2E2E2E, PRIMARY = 0xFF346BF1;
    private WebView web;
    private WifiManager.WifiLock wifi;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (Build.VERSION.SDK_INT >= 29) {
            // Wi-Fi power saving adds tens of milliseconds; this turns it off while the app is in front.
            wifi = getApplicationContext().getSystemService(WifiManager.class)
                    .createWifiLock(WifiManager.WIFI_MODE_FULL_LOW_LATENCY, "commander");
        }
        showAddress("");
        String last = preferences().getString("address", "");
        if (state == null && preferences().getBoolean("auto", false) && !last.isEmpty()
                && !ConnectionService.DISCONNECT.equals(getIntent().getAction())) {
            connect(last);
        }
    }

    /** The notification's Disconnect button. */
    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (ConnectionService.DISCONNECT.equals(intent.getAction())) disconnect();
    }

    @Override
    protected void onDestroy() {
        stopService(new Intent(this, ConnectionService.class));
        if (wifi != null && wifi.isHeld()) wifi.release();
        super.onDestroy();
    }

    private void stayConnected(String host) {
        if (!preferences().getBoolean("background", true)) return;
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission("android.permission.POST_NOTIFICATIONS") != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[] {"android.permission.POST_NOTIFICATIONS"}, 1);
        }
        startForegroundService(new Intent(this, ConnectionService.class).putExtra("host", host));
    }

    private SharedPreferences preferences() {
        return getPreferences(MODE_PRIVATE);
    }

    private void showAddress(String message) {
        if (wifi != null && wifi.isHeld()) wifi.release();
        stopService(new Intent(this, ConnectionService.class));
        if (web != null) {
            ((ViewGroup) web.getParent()).removeView(web);
            web.destroy();
            web = null;
        }
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_VISIBLE);

        ImageView mark = new ImageView(this);
        mark.setImageResource(getResources().getIdentifier("mark", "drawable", getPackageName()));
        mark.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        TextView title = text("Commander", 18, FG);
        title.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        title.setPadding(dp(10), 0, 0, 0);
        LinearLayout header = new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.addView(mark, dp(30), dp(30));
        header.addView(title);

        TextView label = text("Host address (shown on the host computer)", 13, MUTED);
        EditText address = new EditText(this);
        address.setId(View.generateViewId());
        label.setLabelFor(address.getId());
        address.setHint("192.168.1.5");
        address.setTextColor(FG);
        address.setHintTextColor(0xFF6F6F6F);
        address.setTextSize(15);
        address.setSingleLine();
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setText(preferences().getString("address", ""));
        StateListDrawable field = new StateListDrawable();
        field.addState(new int[] {android.R.attr.state_focused}, shape(CARD, PRIMARY, 8));
        field.addState(new int[0], shape(CARD, INPUT, 8));
        address.setBackground(field);
        address.setPadding(dp(12), dp(12), dp(12), dp(12));
        Button connect = button("Connect", true);
        connect.setOnClickListener(view -> connect(address.getText().toString().trim()));
        TextView status = text(message, 13, MUTED);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);

        LinearLayout options = new LinearLayout(this);
        options.setOrientation(LinearLayout.VERTICAL);
        options.setBackground(shape(CARD, BORDER, 12));
        options.setPadding(dp(14), dp(4), dp(14), dp(4));
        options.addView(option("Connect automatically", "auto", false));
        options.addView(option("Stay connected in background", "background", true));

        Button search = button("Search for hosts", false);
        LinearLayout hosts = new LinearLayout(this);
        hosts.setOrientation(LinearLayout.VERTICAL);
        search.setOnClickListener(view -> discover(hosts));

        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setGravity(Gravity.CENTER_VERTICAL);
        layout.setPadding(dp(24), dp(24), dp(24), dp(24));
        add(layout, header, 0);
        add(layout, label, 24);
        add(layout, address, 6);
        add(layout, connect, 10);
        add(layout, status, 6);
        add(layout, options, 10);
        add(layout, search, 16);
        add(layout, hosts, 0);
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(BG);
        scroll.addView(layout);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        setContentView(scroll);
        discover(hosts);
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void add(LinearLayout parent, View child, int gapAbove) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        params.topMargin = dp(gapAbove);
        parent.addView(child, params);
    }

    private TextView text(String content, int size, int colour) {
        TextView view = new TextView(this);
        view.setText(content);
        view.setTextSize(size);
        view.setTextColor(colour);
        return view;
    }

    private GradientDrawable shape(int fill, int border, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(fill);
        shape.setCornerRadius(dp(radius));
        shape.setStroke(dp(1), border);
        return shape;
    }

    private Button button(String label, boolean primary) {
        Button button = new Button(this);
        button.setText(label);
        button.setAllCaps(false);
        button.setTextSize(14);
        button.setTextColor(primary ? 0xFFFFFFFF : FG);
        button.setStateListAnimator(null);  // no shadow
        Drawable box = shape(primary ? PRIMARY : CARD, primary ? PRIMARY : INPUT, 8);
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x33FFFFFF), box, null));
        return button;
    }

    private Switch option(String label, String preference, boolean fallback) {
        Switch option = new Switch(this);
        option.setText(label);
        option.setTextSize(14);
        option.setTextColor(FG);
        option.setMinHeight(dp(48));
        int[][] states = {{android.R.attr.state_checked}, {}};
        option.setThumbTintList(new ColorStateList(states, new int[] {PRIMARY, 0xFFBBBBBB}));
        option.setTrackTintList(new ColorStateList(states, new int[] {0xFF1C3A8A, 0xFF555555}));
        option.setChecked(preferences().getBoolean(preference, fallback));
        option.setOnCheckedChangeListener((box, on) -> preferences().edit().putBoolean(preference, on).apply());
        return option;
    }

    /** Broadcasts on every network, including USB tethering, and lists whoever answers. */
    private void discover(LinearLayout hosts) {
        hosts.removeAllViews();
        new Thread(() -> {
            Set<String> found = new LinkedHashSet<>();
            try (DatagramSocket socket = new DatagramSocket()) {
                socket.setBroadcast(true);
                socket.setSoTimeout(500);
                byte[] question = "commander?".getBytes(StandardCharsets.US_ASCII);
                Set<InetAddress> targets = new LinkedHashSet<>();
                targets.add(InetAddress.getByName("255.255.255.255"));
                for (NetworkInterface network : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                    for (InterfaceAddress address : network.getInterfaceAddresses()) {
                        if (address.getBroadcast() != null) targets.add(address.getBroadcast());
                    }
                }
                for (InetAddress target : targets) {
                    try {
                        socket.send(new DatagramPacket(question, question.length, target, DISCOVERY_PORT));
                    } catch (IOException unreachable) {
                        // try the other networks
                    }
                }
                long end = System.currentTimeMillis() + 1500;
                while (System.currentTimeMillis() < end) {
                    DatagramPacket reply = new DatagramPacket(new byte[512], 512);
                    try {
                        socket.receive(reply);
                        JSONObject host = new JSONObject(
                                new String(reply.getData(), 0, reply.getLength(), StandardCharsets.UTF_8));
                        found.add(host.getString("name") + "\n" + reply.getAddress().getHostAddress()
                                + ":" + host.getInt("port"));
                    } catch (Exception ignored) {
                        // timeout, or not a Commander host
                    }
                }
            } catch (IOException noNetwork) {
                // the list stays empty
            }
            runOnUiThread(() -> {
                hosts.removeAllViews();
                for (String host : found) {
                    Button choose = button(host, false);
                    choose.setOnClickListener(view -> connect(host.substring(host.indexOf('\n') + 1)));
                    add(hosts, choose, 8);
                }
            });
        }).start();
    }

    private void connect(String address) {
        Matcher match = ADDRESS.matcher(address);
        if (!match.matches()) {
            showAddress("Type an address such as 192.168.1.5");
            return;
        }
        preferences().edit().putString("address", address).apply();
        String host = match.group(1);
        String port = match.group(2) == null ? "8080" : match.group(2);
        String pinName = "pin:" + host + ":" + port;
        // Once a host was seen encrypted, never fall back to plain HTTP.
        boolean encrypted = address.startsWith("https://") || preferences().contains(pinName);

        web = new WebView(this);
        web.setBackgroundColor(BG);  // no white flash while the page loads
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);  // remembers the pairing
        web.getSettings().setMediaPlaybackRequiresUserGesture(false);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                // Only the host's own redirect from http to https may navigate.
                return !host.equalsIgnoreCase(request.getUrl().getHost());
            }

            /** The host signs its own certificate, so trust it on first use and remember it. */
            @Override
            public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
                String fingerprint = fingerprint(error.getCertificate());
                String known = preferences().getString(pinName, null);
                if (!host.equalsIgnoreCase(Uri.parse(error.getUrl()).getHost()) || fingerprint == null) {
                    handler.cancel();
                    return;
                }
                if (fingerprint.equals(known)) {
                    handler.proceed();
                    return;
                }
                String warning = known == null ? "" : "WARNING: this host's certificate CHANGED.\n\n";
                AlertDialog dialog = new AlertDialog.Builder(MainActivity.this)
                        .setTitle("Trust this host?")
                        .setMessage(warning + "Compare with the fingerprint in the host app:\n\n" + fingerprint)
                        .setCancelable(false)
                        .setPositiveButton("Trust", (shown, which) -> {
                            preferences().edit().putString(pinName, fingerprint).apply();
                            handler.proceed();
                        })
                        .setNegativeButton("Cancel", (shown, which) -> {
                            handler.cancel();
                            if (view == web) showAddress("");  // rather than a black screen
                        })
                        .show();
                dialog.getWindow().setBackgroundDrawable(shape(CARD, INPUT, 12));
                for (int which : new int[] {AlertDialog.BUTTON_POSITIVE, AlertDialog.BUTTON_NEGATIVE}) {
                    dialog.getButton(which).setTextColor(PRIMARY);
                    dialog.getButton(which).setAllCaps(false);
                }
            }

            /** Android takes a page's process away when memory is short; unhandled, the app dies too. */
            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                view.post(() -> {
                    if (view == web) showAddress("The page stopped. Connect again");
                });
                return true;
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    view.post(() -> {
                        if (view == web) {
                            showAddress(encrypted && !address.startsWith("https://")
                                    ? "No encrypted host there, and this one was encrypted before"
                                    : "Cannot reach the host");
                        }
                    });
                }
            }
        });
        setContentView(web);
        if (wifi != null) wifi.acquire();
        stayConnected(host);
        if (Build.VERSION.SDK_INT >= 30) web.requestUnbufferedDispatch(InputDevice.SOURCE_CLASS_POINTER);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        web.loadUrl((encrypted ? "https://" : "http://") + host + ":" + port + "/?theme=dark&name=" + Uri.encode(Build.MODEL));
    }

    private static String fingerprint(SslCertificate certificate) {
        byte[] der = SslCertificate.saveState(certificate).getByteArray("x509-certificate");
        if (der == null) return null;
        try {
            StringBuilder text = new StringBuilder();
            for (byte b : MessageDigest.getInstance("SHA-256").digest(der)) {
                text.append(text.length() == 0 ? "" : ":").append(String.format("%02X", b));
            }
            return text.toString();
        } catch (NoSuchAlgorithmException impossible) {
            return null;
        }
    }

    /** Back closes the connection and returns to the address screen. */
    @Override
    public void onBackPressed() {
        if (web == null) {
            super.onBackPressed();
            return;
        }
        disconnect();
    }

    private void disconnect() {
        if (web == null) return;
        WebView closing = web;
        closing.loadUrl("about:blank");  // lets the page tell the host it is leaving
        closing.postDelayed(() -> {
            if (closing == web) showAddress("");
        }, 300);
    }
}
