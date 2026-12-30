package dev.commander.guest;

import android.app.Activity;
import android.app.Dialog;
import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.LayerDrawable;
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
import android.view.Window;
import android.view.inputmethod.EditorInfo;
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
import android.widget.ProgressBar;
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

/** Finds a host or asks for its address, then shows the host's guest page full screen. */
public class MainActivity extends Activity {
    private static final int DISCOVERY_PORT = 47811;
    // The colours of the Material 3 Expressive app (android-modern), dark or light
    private int bg, low, high, highest, fg, muted, outline, primary, tonal, onTonal, found, error;
    private String unstarted;  // the host whose background service still has to start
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
        if (unstarted != null) stayConnected(unstarted);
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
        low = dark ? 0xFF111111 : 0xFFFFFFFF;
        high = dark ? 0xFF1A1A1A : 0xFFF1F1F3;
        highest = dark ? 0xFF222222 : 0xFFE9E9EC;
        fg = dark ? 0xFFF5F5F5 : 0xFF18181B;
        muted = dark ? 0xFFA1A1A1 : 0xFF71717B;
        outline = dark ? 0xFF3A3A3A : 0xFFA1A1AA;
        primary = dark ? 0xFF346BF1 : 0xFF1B4ED8;
        tonal = dark ? 0xFF1A2A55 : 0xFFDCE5FF;
        onTonal = dark ? 0xFFDCE5FF : 0xFF0B2070;
        found = dark ? 0xFF22C55E : 0xFF16A34A;
        error = dark ? 0xFFFF5C63 : 0xFFE7000B;
        if (Build.VERSION.SDK_INT >= 29) {
            // Wi-Fi power saving adds tens of milliseconds; this turns it off while the app is in front.
            wifi = getApplicationContext().getSystemService(WifiManager.class)
                    .createWifiLock(WifiManager.WIFI_MODE_FULL_LOW_LATENCY, "commander");
        }
        boolean first = firstRun();
        showAddress("");
        if (first) openPages("setup");
        if (state == null && cable(getIntent())) return;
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
        else if (web == null) cable(intent);
    }

    @Override
    protected void onDestroy() {
        stopService(new Intent(this, ConnectionService.class));
        if (wifi != null && wifi.isHeld()) wifi.release();
        super.onDestroy();
    }

    /**
     * The host opens the app like this when the phone is plugged in. Any app can, so only a port of this phone counts,
     * and it still takes the PIN, or a pairing made there before.
     */
    private boolean cable(Intent intent) {
        String address = intent.getStringExtra("cable");
        if (address == null || !address.matches("127\\.0\\.0\\.1:\\d{1,5}")) return false;
        connect(address);
        return web != null;
    }

    private void stayConnected(String host) {
        if (!preferences().getBoolean("background", true)) return;
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission("android.permission.POST_NOTIFICATIONS") != PackageManager.PERMISSION_GRANTED
                && !preferences().getBoolean("notify_asked", false)) {
            preferences().edit().putBoolean("notify_asked", true).apply();  // explain and ask once
            sheet(null, getString(R.string.notify_why), null, getString(R.string.ok), getString(R.string.not_now),
                    () -> requestPermissions(new String[] {"android.permission.POST_NOTIFICATIONS"}, 1), null, false);
        }
        try {
            startForegroundService(new Intent(this, ConnectionService.class).putExtra("host", host));
            unstarted = null;
        } catch (IllegalStateException asleep) {
            unstarted = host;  // Android 12+ refuses while the screen is off, as when a cable opened the app: onResume retries
        }
    }

    private SharedPreferences preferences() {
        return Prefs.of(this);
    }

    private void showAddress(String message) {
        if (wifi != null && wifi.isHeld()) wifi.release();
        stopService(new Intent(this, ConnectionService.class));
        unstarted = null;
        if (web != null) {
            ((ViewGroup) web.getParent()).removeView(web);
            web.destroy();
            web = null;
        }
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        FastScreen.use(this, false);
        getWindow().getDecorView().setSystemUiVisibility(dark ? View.SYSTEM_UI_FLAG_VISIBLE
                : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);

        ImageView mark = new ImageView(this);
        mark.setImageResource(R.drawable.mark);
        mark.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        TextView title = text("Commander", 36, fg);
        title.setTypeface(medium());
        if (Build.VERSION.SDK_INT >= 28) title.setAccessibilityHeading(true);

        TextView label = text(getString(R.string.address), 12, muted);
        label.setPadding(dp(16), 0, dp(16), 0);
        EditText address = new EditText(this);
        address.setId(View.generateViewId());
        label.setLabelFor(address.getId());
        address.setHint("192.168.1.5");
        address.setTextColor(fg);
        address.setHintTextColor(muted);
        address.setTextSize(16);
        address.setSingleLine();
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setImeOptions(EditorInfo.IME_ACTION_GO);
        address.setText(preferences().getString("address", ""));
        StateListDrawable field = new StateListDrawable();
        field.addState(new int[] {android.R.attr.state_focused}, outlined(bg, primary, 2, 20));
        field.addState(new int[0], outlined(bg, outline, 1, 20));
        address.setBackground(field);
        address.setPadding(dp(16), dp(12), dp(16), dp(12));
        address.setMinHeight(dp(56));
        address.setOnEditorActionListener((view, action, event) -> {
            connect(address.getText().toString().trim());
            return true;
        });
        // What went wrong takes the place of the hint under the field.
        TextView status = text(message.isEmpty() ? getString(R.string.shown_in_host) : message, 12,
                message.isEmpty() ? muted : error);
        status.setPadding(dp(16), 0, dp(16), 0);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        Button connect = button(getString(R.string.connect), primary, 0xFFFFFFFF);
        connect.setTextSize(16);
        connect.setMinHeight(dp(56));
        connect.setOnClickListener(view -> connect(address.getText().toString().trim()));

        ProgressBar searching = new ProgressBar(this);
        searching.setIndeterminateTintList(ColorStateList.valueOf(primary));
        TextView state = text("", 14, muted);
        state.setCompoundDrawablePadding(dp(8));
        state.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        LinearLayout hosts = new LinearLayout(this);
        hosts.setOrientation(LinearLayout.VERTICAL);
        Button search = button(getString(R.string.search_again), Color.TRANSPARENT, primary);
        search.setOnClickListener(view -> discover(searching, state, hosts));
        LinearLayout searched = new LinearLayout(this);
        searched.setGravity(Gravity.CENTER_VERTICAL);
        searched.setMinimumHeight(dp(56));
        LinearLayout.LayoutParams spinner = new LinearLayout.LayoutParams(dp(24), dp(24));
        spinner.setMarginEnd(dp(12));
        searched.addView(searching, spinner);
        searched.addView(state, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1));
        searched.addView(search, LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);

        // Centred, and no wider than a phone so that tablets do not stretch it.
        LinearLayout layout = new LinearLayout(this) {
            @Override
            protected void onMeasure(int width, int height) {
                super.onMeasure(MeasureSpec.makeMeasureSpec(Math.min(MeasureSpec.getSize(width), dp(480)),
                        MeasureSpec.EXACTLY), height);
            }
        };
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setGravity(Gravity.CENTER_VERTICAL);
        layout.setPadding(dp(24), dp(24), dp(24), dp(24));
        layout.addView(mark, dp(56), dp(56));
        add(layout, title, 16);
        add(layout, label, 24);
        add(layout, address, 4);
        add(layout, status, 4);
        add(layout, connect, 16);
        add(layout, option(getString(R.string.auto), "auto", false, 20, 4), 24);
        add(layout, option(getString(R.string.background), "background", true, 4, 20), 2);
        add(layout, searched, 16);
        add(layout, hosts, 0);
        Button help = button(getString(R.string.help), Color.TRANSPARENT, primary);
        help.setOnClickListener(view -> openPages("about"));
        LinearLayout.LayoutParams centred = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        centred.topMargin = dp(16);
        centred.gravity = Gravity.CENTER_HORIZONTAL;
        layout.addView(help, centred);
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(bg);
        scroll.setFitsSystemWindows(true);
        scroll.addView(layout, new ScrollView.LayoutParams(ScrollView.LayoutParams.MATCH_PARENT,
                ScrollView.LayoutParams.WRAP_CONTENT, Gravity.CENTER_HORIZONTAL));
        getWindow().setStatusBarColor(bg);
        getWindow().setNavigationBarColor(bg);
        setContentView(scroll);
        shown = preferences().getAll();
        discover(searching, state, hosts);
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

    private static Typeface medium() {
        return Typeface.create("sans-serif-medium", Typeface.NORMAL);
    }

    private GradientDrawable shape(int fill, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(fill);
        shape.setCornerRadius(dp(radius));
        return shape;
    }

    private GradientDrawable outlined(int fill, int line, int width, int radius) {
        GradientDrawable shape = shape(fill, radius);
        shape.setStroke(dp(width), line);
        return shape;
    }

    /** One row of a segmented list, with a ripple: large corners at the ends of the list, small inside it. */
    private RippleDrawable segment(int top, int bottom) {
        GradientDrawable box = shape(high, 0);
        float a = dp(top), b = dp(bottom);
        box.setCornerRadii(new float[] {a, a, a, a, b, b, b, b});
        return ripple(box);
    }

    private RippleDrawable ripple(GradientDrawable box) {
        return new RippleDrawable(ColorStateList.valueOf(dark ? 0x33FFFFFF : 0x22000000), box, shape(Color.WHITE, 20));
    }

    /** A pill: filled, tonal or, on a transparent fill, text only. */
    private Button button(String label, int fill, int colour) {
        Button button = new Button(this);
        button.setText(label);
        button.setAllCaps(false);
        button.setTextSize(14);
        button.setTypeface(medium());
        button.setTextColor(colour);
        button.setStateListAnimator(null);  // no shadow
        button.setPadding(dp(16), 0, dp(16), 0);
        button.setMinHeight(dp(48));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(fill == primary || dark ? 0x33FFFFFF : 0x22000000),
                shape(fill, 28), shape(Color.WHITE, 28)));
        return button;
    }

    /** Material 3's switch thumb: a circle of `size` in the middle of a 24 by 32 box. */
    private LayerDrawable thumb(int colour, int size) {
        GradientDrawable box = shape(Color.TRANSPARENT, 0), circle = shape(colour, size / 2);
        box.setSize(dp(24), dp(32));
        LayerDrawable thumb = new LayerDrawable(new Drawable[] {box, circle});
        thumb.setLayerSize(1, dp(size), dp(size));
        thumb.setLayerGravity(1, Gravity.CENTER);
        return thumb;
    }

    private GradientDrawable track(int fill, int line) {
        GradientDrawable track = new GradientDrawable() {
            @Override
            public boolean getPadding(Rect padding) {
                padding.set(dp(4), 0, dp(4), 0);
                return true;
            }
        };
        track.setColor(fill);
        track.setCornerRadius(dp(16));
        track.setStroke(dp(2), line);
        track.setSize(dp(56), dp(32));
        return track;
    }

    private Switch option(String label, String preference, boolean fallback, int top, int bottom) {
        Switch option = new Switch(this);
        option.setText(label);
        option.setTextSize(16);
        option.setTextColor(fg);
        option.setMinHeight(dp(64));
        option.setBackground(segment(top, bottom));
        option.setPadding(dp(16), dp(8), dp(16), dp(8));
        option.setSwitchPadding(dp(16));
        int[] checked = {android.R.attr.state_checked};
        StateListDrawable thumbs = new StateListDrawable();
        thumbs.addState(checked, thumb(Color.WHITE, 24));
        thumbs.addState(new int[0], thumb(muted, 16));
        StateListDrawable tracks = new StateListDrawable();
        tracks.addState(checked, track(primary, primary));
        tracks.addState(new int[0], track(highest, outline));
        option.setThumbDrawable(thumbs);
        option.setTrackDrawable(tracks);
        option.setChecked(preferences().getBoolean(preference, fallback));
        option.setOnCheckedChangeListener((box, on) -> {
            preferences().edit().putBoolean(preference, on).apply();
            shown = preferences().getAll();  // this screen shows it already: no rebuild, which would drop a typed address
        });
        return option;
    }

    /** A host that answered: a green dot, its name and its address. */
    private View row(String name, String address) {
        View dot = new View(this);
        dot.setBackground(shape(found, 6));
        TextView title = text(name, 16, fg);
        title.setTypeface(medium());
        TextView where = text(address, 13, muted);
        where.setTypeface(Typeface.MONOSPACE);
        LinearLayout words = new LinearLayout(this);
        words.setOrientation(LinearLayout.VERTICAL);
        words.addView(title);
        words.addView(where);
        LinearLayout row = new LinearLayout(this);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setMinimumHeight(dp(64));
        row.setPadding(dp(16), dp(8), dp(16), dp(8));
        row.addView(dot, dp(12), dp(12));
        words.setPadding(dp(16), 0, 0, 0);
        row.addView(words);
        row.setClickable(true);
        row.setFocusable(true);
        return row;
    }

    /** The dot and words that say what the search found. */
    private void status(TextView view, String words, int colour) {
        GradientDrawable dot = shape(colour, 4);
        dot.setSize(dp(8), dp(8));
        view.setCompoundDrawablesRelativeWithIntrinsicBounds(dot, null, null, null);
        view.setText(words);
    }

    /**
     * A sheet from the bottom edge, with a filled button over a text one. Back means no.
     * `dangerous` marks a warning: its title and the second button are in the error colour.
     */
    private void sheet(String title, String body, String code, String primaryText, String secondaryText,
                       Runnable primaryAction, Runnable secondaryAction, boolean dangerous) {
        Dialog dialog = new Dialog(this);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        LinearLayout sheet = new LinearLayout(this);
        sheet.setOrientation(LinearLayout.VERTICAL);
        sheet.setPadding(dp(24), dp(24), dp(24), dp(24));
        if (title != null) {
            TextView heading = text(title, 24, dangerous ? error : fg);
            heading.setTypeface(medium());
            add(sheet, heading, 0);
        }
        add(sheet, text(body, 14, muted), 8);
        if (code != null) {
            TextView fingerprint = text(code, 15, fg);
            fingerprint.setTypeface(Typeface.MONOSPACE);
            fingerprint.setLineSpacing(dp(8), 1);
            fingerprint.setGravity(Gravity.CENTER_HORIZONTAL);
            fingerprint.setTextIsSelectable(true);
            fingerprint.setPadding(dp(16), dp(16), dp(16), dp(16));
            fingerprint.setBackground(shape(highest, 28));
            add(sheet, fingerprint, 16);
        }
        Button first = button(primaryText, primary, 0xFFFFFFFF);
        first.setMinHeight(dp(56));
        first.setOnClickListener(view -> {
            dialog.dismiss();
            if (primaryAction != null) primaryAction.run();
        });
        add(sheet, first, 24);
        Button second = button(secondaryText, Color.TRANSPARENT, dangerous ? error : primary);
        second.setOnClickListener(view -> {
            dialog.dismiss();
            if (secondaryAction != null) secondaryAction.run();
        });
        add(sheet, second, 8);
        ScrollView scroll = new ScrollView(this);
        scroll.addView(sheet);
        GradientDrawable back = shape(low, 0);
        float r = dp(28);
        back.setCornerRadii(new float[] {r, r, r, r, 0, 0, 0, 0});
        scroll.setBackground(back);
        dialog.setContentView(scroll);
        dialog.setCanceledOnTouchOutside(false);
        // For a warning the filled button is the refusal, so Back runs it.
        dialog.setOnCancelListener(cancelled -> {
            Runnable no = dangerous ? primaryAction : secondaryAction;
            if (no != null) no.run();
        });
        dialog.show();
        Window window = dialog.getWindow();
        window.setBackgroundDrawable(new ColorDrawable(Color.TRANSPARENT));
        window.getDecorView().setPadding(0, 0, 0, 0);
        window.setGravity(Gravity.BOTTOM);
        window.setLayout(Math.min(getResources().getDisplayMetrics().widthPixels, dp(640)),
                ViewGroup.LayoutParams.WRAP_CONTENT);
    }

    /** Broadcasts on every network, including USB tethering, and lists whoever answers. */
    private void discover(ProgressBar searching, TextView state, LinearLayout hosts) {
        hosts.removeAllViews();
        searching.setVisibility(View.VISIBLE);
        state.setCompoundDrawablesRelativeWithIntrinsicBounds(null, null, null, null);
        state.setText(R.string.searching);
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
                if (!state.isAttachedToWindow()) return;
                searching.setVisibility(View.GONE);
                hosts.removeAllViews();
                int index = 0;
                for (String host : found) {
                    String[] parts = host.split("\n", 2);
                    View row = row(parts[0], parts[1]);
                    row.setBackground(segment(index == 0 ? 20 : 4, index == found.size() - 1 ? 20 : 4));
                    row.setOnClickListener(view -> connect(parts[1]));
                    add(hosts, row, index++ == 0 ? 0 : 2);
                }
                if (found.isEmpty()) status(state, getString(R.string.no_host), muted);
                else status(state, found.size() == 1 ? getString(R.string.one_host)
                        : getString(R.string.hosts, found.size()), MainActivity.this.found);
            });
        }).start();
    }

    private void connect(String address) {
        Address target = Address.parse(address);
        if (target == null) {
            showAddress(getString(R.string.type_address));
            return;
        }
        // The port on a cable is no address to come back to.
        if (!address.startsWith("127.")) preferences().edit().putString("address", address).apply();
        String host = target.host;
        // Once a host was seen encrypted, never fall back to plain HTTP.
        boolean encrypted = target.https || target.trusted(preferences()) != null;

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
                String known = target.trusted(preferences());
                if (!host.equalsIgnoreCase(Uri.parse(error.getUrl()).getHost()) || fingerprint == null) {
                    handler.cancel();
                    return;
                }
                if (fingerprint.equals(known)) {
                    handler.proceed();
                    return;
                }
                boolean changed = known != null;
                Runnable trust = () -> {
                    preferences().edit().putString(target.pin(), fingerprint).apply();
                    handler.proceed();
                };
                Runnable refuse = () -> {
                    handler.cancel();
                    if (view == web) showAddress("");  // rather than a black screen
                };
                String accept = getString(changed ? R.string.trust_new : R.string.trust);
                // For a certificate that changed, saying no is the prominent choice.
                sheet(getString(changed ? R.string.changed_title : R.string.trust_title),
                        getString(changed ? R.string.changed_body : R.string.trust_body), Prefs.grid(fingerprint),
                        changed ? getString(R.string.cancel) : accept, changed ? accept : getString(R.string.cancel),
                        changed ? refuse : trust, changed ? trust : refuse, changed);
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
                            showAddress(getString(encrypted && !target.https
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
        FastScreen.use(this, true);
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_FULLSCREEN
                | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        web.loadUrl((encrypted ? "https://" : "http://") + host + ":" + target.port + "/?app=android&theme=" + (dark ? "dark" : "light")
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
