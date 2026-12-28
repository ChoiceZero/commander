package dev.commander.guest;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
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
import java.util.Map;
import java.util.LinkedHashSet;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Finds a host or asks for its address, then shows the host's guest page full screen. */
public class MainActivity extends Activity {
    private static final Pattern ADDRESS =
            Pattern.compile("(?:https?://)?([A-Za-z0-9][A-Za-z0-9.-]*)(?::(\\d{1,5}))?/?");
    private static final int DISCOVERY_PORT = 47811;
    // T3 Code's palette, dark or light
    private int bg, card, fg, muted, border, input, primary;
    private WebView web;
    private WifiManager.WifiLock wifi;
    private Map<String, ?> shown;  // the preferences the address screen was built from
    private boolean dark;

    @Override
    protected void attachBaseContext(Context base) {
        super.attachBaseContext(Prefs.localized(base));
    }

    @Override
    protected void onResume() {
        super.onResume();
        // The settings pages may have changed the language, the theme or what this screen shows.
        if (web == null && shown != null && !shown.equals(preferences().getAll())) recreate();
    }

    @Override
    public void onConfigurationChanged(Configuration configuration) {
        super.onConfigurationChanged(configuration);
        if (web == null && Prefs.dark(this) != dark) recreate();  // the system switched theme
    }

    private void openPages(String section) {
        startActivity(new Intent(this, PagesActivity.class).putExtra("section", section));
    }

    /** True once, on the very first start. Read before the screen is built. */
    private boolean firstRun() {
        if (preferences().contains("setup") || preferences().contains("address")) return false;
        preferences().edit().putBoolean("setup", true).apply();
        return true;
    }

    @Override
    protected void onCreate(Bundle state) {
        dark = Prefs.dark(this);
        setTheme(dark ? android.R.style.Theme_DeviceDefault_NoActionBar
                : android.R.style.Theme_DeviceDefault_Light_NoActionBar);
        super.onCreate(state);
        bg = dark ? 0xFF000000 : 0xFFFCFCFC;
        card = dark ? 0xFF111111 : 0xFFFFFFFF;
        fg = dark ? 0xFFF5F5F5 : 0xFF18181B;
        muted = dark ? 0xFFA1A1A1 : 0xFF71717B;
        border = dark ? 0xFF262626 : 0xFFE4E4E7;
        input = dark ? 0xFF2E2E2E : 0xFFD4D4D8;
        primary = dark ? 0xFF346BF1 : 0xFF1B4ED8;
        if (Build.VERSION.SDK_INT >= 29) {
            // Wi-Fi power saving adds tens of milliseconds; this turns it off while the app is in front.
            wifi = getApplicationContext().getSystemService(WifiManager.class)
                    .createWifiLock(WifiManager.WIFI_MODE_FULL_LOW_LATENCY, "commander");
        }
        boolean first = firstRun();
        showAddress("");
        if (first) openPages("setup");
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
                && checkSelfPermission("android.permission.POST_NOTIFICATIONS") != PackageManager.PERMISSION_GRANTED
                && !preferences().getBoolean("notify_asked", false)) {
            preferences().edit().putBoolean("notify_asked", true).apply();  // explain and ask once
            new AlertDialog.Builder(this)
                    .setMessage(R.string.notify_why)
                    .setPositiveButton(R.string.ok, (shown, which) ->
                            requestPermissions(new String[] {"android.permission.POST_NOTIFICATIONS"}, 1))
                    .setNegativeButton(R.string.not_now, null)
                    .show();
        }
        startForegroundService(new Intent(this, ConnectionService.class).putExtra("host", host));
    }

    private SharedPreferences preferences() {
        return Prefs.of(this);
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
        getWindow().getDecorView().setSystemUiVisibility(dark ? View.SYSTEM_UI_FLAG_VISIBLE
                : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);

        ImageView mark = new ImageView(this);
        mark.setImageResource(R.drawable.mark);
        mark.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        TextView title = text("Commander", 18, fg);
        title.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        title.setPadding(dp(10), 0, 0, 0);
        LinearLayout header = new LinearLayout(this);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.addView(mark, dp(30), dp(30));
        header.addView(title);

        TextView label = text(getString(R.string.address_long), 13, muted);
        EditText address = new EditText(this);
        address.setId(View.generateViewId());
        label.setLabelFor(address.getId());
        address.setHint("192.168.1.5");
        address.setTextColor(fg);
        address.setHintTextColor(muted);
        address.setTextSize(15);
        address.setSingleLine();
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setText(preferences().getString("address", ""));
        StateListDrawable field = new StateListDrawable();
        field.addState(new int[] {android.R.attr.state_focused}, shape(card, primary, 8));
        field.addState(new int[0], shape(card, input, 8));
        address.setBackground(field);
        address.setPadding(dp(12), dp(12), dp(12), dp(12));
        Button connect = button(getString(R.string.connect), true);
        connect.setOnClickListener(view -> connect(address.getText().toString().trim()));
        TextView status = text(message, 13, muted);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);

        LinearLayout options = new LinearLayout(this);
        options.setOrientation(LinearLayout.VERTICAL);
        options.setBackground(shape(card, border, 12));
        options.setPadding(dp(14), dp(4), dp(14), dp(4));
        options.addView(option(getString(R.string.auto), "auto", false));
        options.addView(option(getString(R.string.background), "background", true));

        Button search = button(getString(R.string.search), false);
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
        Button help = button(getString(R.string.help), false);
        help.setOnClickListener(view -> openPages("about"));
        add(layout, help, 16);
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(bg);
        scroll.setFitsSystemWindows(true);
        scroll.addView(layout);
        getWindow().setStatusBarColor(bg);
        getWindow().setNavigationBarColor(bg);
        setContentView(scroll);
        shown = preferences().getAll();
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

    private Button button(String label, boolean filled) {
        Button button = new Button(this);
        button.setText(label);
        button.setAllCaps(false);
        button.setTextSize(14);
        button.setTextColor(filled ? 0xFFFFFFFF : fg);
        button.setStateListAnimator(null);  // no shadow
        Drawable box = shape(filled ? primary : card, filled ? primary : input, 8);
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(filled || dark ? 0x33FFFFFF : 0x22000000), box, null));
        return button;
    }

    private Switch option(String label, String preference, boolean fallback) {
        Switch option = new Switch(this);
        option.setText(label);
        option.setTextSize(14);
        option.setTextColor(fg);
        option.setMinHeight(dp(48));
        int[][] states = {{android.R.attr.state_checked}, {}};
        option.setThumbTintList(new ColorStateList(states, new int[] {primary, dark ? 0xFFBBBBBB : 0xFFF4F4F5}));
        option.setTrackTintList(new ColorStateList(states, new int[] {dark ? 0xFF1C3A8A : 0xFF9DB4F0, dark ? 0xFF555555 : 0xFFD4D4D8}));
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
            showAddress(getString(R.string.type_address));
            return;
        }
        preferences().edit().putString("address", address).apply();
        String host = match.group(1);
        String port = match.group(2) == null ? "8080" : match.group(2);
        String pinName = "pin:" + host + ":" + port;
        // Once a host was seen encrypted, never fall back to plain HTTP.
        boolean encrypted = address.startsWith("https://") || preferences().contains(pinName);

        web = new WebView(this);
        web.setBackgroundColor(bg);  // no white flash while the page loads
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
                String title = getString(known == null ? R.string.trust_title : R.string.changed_title);
                String body = getString(known == null ? R.string.trust_body : R.string.changed_body);
                AlertDialog dialog = new AlertDialog.Builder(MainActivity.this)
                        .setTitle(title)
                        .setMessage(body + ":\n\n" + fingerprint)
                        .setCancelable(false)
                        .setPositiveButton(known == null ? R.string.trust : R.string.trust_new, (shown, which) -> {
                            preferences().edit().putString(pinName, fingerprint).apply();
                            handler.proceed();
                        })
                        .setNegativeButton(R.string.cancel, (shown, which) -> {
                            handler.cancel();
                            if (view == web) showAddress("");  // rather than a black screen
                        })
                        .show();
                dialog.getWindow().setBackgroundDrawable(shape(card, input, 12));
                for (int which : new int[] {AlertDialog.BUTTON_POSITIVE, AlertDialog.BUTTON_NEGATIVE}) {
                    dialog.getButton(which).setTextColor(primary);
                    dialog.getButton(which).setAllCaps(false);
                }
            }

            /** Android takes a page's process away when memory is short; unhandled, the app dies too. */
            @Override
            public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
                view.post(() -> {
                    if (view == web) showAddress(getString(R.string.page_stopped));
                });
                return true;
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    view.post(() -> {
                        if (view == web) {
                            showAddress(getString(encrypted && !address.startsWith("https://")
                                    ? R.string.was_encrypted : R.string.unreachable));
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
        web.loadUrl((encrypted ? "https://" : "http://") + host + ":" + port + "/?app=android&theme=" + (dark ? "dark" : "light")
                + "&lang=" + Prefs.language(this) + "&name=" + Uri.encode(Build.MODEL));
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
