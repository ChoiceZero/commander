package dev.commander.guest;

import android.content.Context;
import android.content.Intent;
import android.content.res.Configuration;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.drawable.Drawable;
import android.net.Uri;
import android.net.http.SslCertificate;
import android.net.http.SslError;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Bundle;
import android.view.InputDevice;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SslErrorHandler;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.activity.EdgeToEdge;
import androidx.activity.OnBackPressedCallback;
import androidx.activity.SystemBarStyle;
import androidx.activity.result.ActivityResultLauncher;
import androidx.appcompat.app.AppCompatActivity;
import androidx.appcompat.app.AppCompatDelegate;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.core.view.WindowInsetsControllerCompat;

import com.google.android.material.bottomsheet.BottomSheetBehavior;
import com.google.android.material.bottomsheet.BottomSheetDialog;
import com.google.android.material.button.MaterialButton;
import com.google.android.material.color.MaterialColors;
import com.google.android.material.dialog.MaterialAlertDialogBuilder;
import com.google.android.material.listitem.ListItemLayout;
import com.google.android.material.materialswitch.MaterialSwitch;
import com.google.android.material.textfield.TextInputEditText;
import com.google.android.material.textfield.TextInputLayout;
import com.google.zxing.client.android.Intents;
import com.journeyapps.barcodescanner.ScanContract;
import com.journeyapps.barcodescanner.ScanOptions;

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
public class MainActivity extends AppCompatActivity {
    /** What the host app's QR code holds: its address, the PIN and, if encrypted, its certificate. */
    static final Pattern CODE = Pattern.compile(
            "(https?://[A-Za-z0-9][A-Za-z0-9.-]*:\\d{1,5})/#pin=(\\d{6})(?:&fp=([0-9A-F]{64}))?");
    private static final int DISCOVERY_PORT = 47811;
    private String unstarted;  // the host whose background service still has to start
    private WebView web;
    private WifiManager.WifiLock wifi;
    private Map<String, ?> shown;  // the preferences the address screen was built from
    private boolean dark;
    private BottomSheetDialog trust;

    /** Back closes the connection and returns to the address screen. */
    private final OnBackPressedCallback back = new OnBackPressedCallback(false) {
        @Override
        public void handleOnBackPressed() {
            disconnect();
        }
    };

    private final ActivityResultLauncher<ScanOptions> scanner =
            registerForActivityResult(new ScanContract(), result -> {
                Intent data = result.getOriginalIntent();
                if (result.getContents() != null) {
                    pair(result.getContents());
                } else if (data != null && data.hasExtra(Intents.Scan.MISSING_CAMERA_PERMISSION)) {
                    showAddress(getString(R.string.allow_camera));
                }  // otherwise the user backed out
            });

    @Override
    protected void attachBaseContext(Context base) {
        // Set before the theme is resolved: this activity handles uiMode, so a later change would repaint only half.
        String theme = Prefs.of(base).getString("theme", "");
        AppCompatDelegate.setDefaultNightMode(theme.equals("dark") ? AppCompatDelegate.MODE_NIGHT_YES
                : theme.equals("light") ? AppCompatDelegate.MODE_NIGHT_NO : AppCompatDelegate.MODE_NIGHT_FOLLOW_SYSTEM);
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
        SystemBarStyle bar = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT, resources -> Prefs.dark(this));
        EdgeToEdge.enable(this, bar, bar);
        super.onCreate(state);
        dark = Prefs.dark(this);
        getOnBackPressedDispatcher().addCallback(this, back);
        if (Build.VERSION.SDK_INT >= 29) {
            // Wi-Fi power saving adds tens of milliseconds; this turns it off while the app is in front.
            wifi = getApplicationContext().getSystemService(WifiManager.class)
                    .createWifiLock(WifiManager.WIFI_MODE_FULL_LOW_LATENCY, "commander");
        }
        boolean first = firstRun();
        showAddress(null);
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
        if (trust != null) trust.dismiss();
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
            new MaterialAlertDialogBuilder(this)
                    .setMessage(R.string.notify_why)
                    .setPositiveButton(R.string.ok, (shown, which) ->
                            requestPermissions(new String[] {"android.permission.POST_NOTIFICATIONS"}, 1))
                    .setNegativeButton(R.string.not_now, null)
                    .show();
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

    private void showAddress(String error) {
        if (wifi != null && wifi.isHeld()) wifi.release();
        stopService(new Intent(this, ConnectionService.class));
        unstarted = null;
        if (trust != null) trust.dismiss();
        if (web != null) {
            ((ViewGroup) web.getParent()).removeView(web);
            web.destroy();
            web = null;
        }
        back.setEnabled(false);
        getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        FastScreen.use(this, false);
        WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView())
                .show(WindowInsetsCompat.Type.systemBars());
        if (Prefs.dark(this) != dark) {  // the system switched theme during the session
            recreate();
            return;
        }
        setContentView(R.layout.address);
        keepClearOfBars(((ViewGroup) findViewById(android.R.id.content)).getChildAt(0),
                WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout()
                        | WindowInsetsCompat.Type.ime());

        TextInputLayout field = findViewById(R.id.address_field);
        TextInputEditText address = findViewById(R.id.address);
        address.setText(preferences().getString("address", ""));
        field.setError(error);
        Runnable go = () -> connect(String.valueOf(address.getText()).trim());
        findViewById(R.id.connect).setOnClickListener(view -> go.run());
        address.setOnEditorActionListener((view, action, event) -> {
            if (action != EditorInfo.IME_ACTION_GO) return false;
            go.run();
            return true;
        });
        boolean camera = getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY);
        findViewById(R.id.scan).setVisibility(camera ? View.VISIBLE : View.GONE);
        ScanOptions code = new ScanOptions()
                .setDesiredBarcodeFormats(ScanOptions.QR_CODE)
                // The library's own dialog for a refused camera speaks of a broken one.
                .addExtra(Intents.Scan.SHOW_MISSING_CAMERA_PERMISSION_DIALOG, false)
                .setPrompt(getString(R.string.scan_prompt))
                .setBeepEnabled(false)
                .setOrientationLocked(false);
        findViewById(R.id.scan).setOnClickListener(view -> {
            field.setError(null);
            scanner.launch(code);
        });
        ((ListItemLayout) findViewById(R.id.auto_item)).updateAppearance(0, 2);
        ((ListItemLayout) findViewById(R.id.background_item)).updateAppearance(1, 2);
        option(R.id.auto, "auto", false);
        option(R.id.background, "background", true);

        TextView state = findViewById(R.id.found_state);
        LinearLayout hosts = findViewById(R.id.hosts);
        findViewById(R.id.search).setOnClickListener(view -> discover(state, hosts));
        findViewById(R.id.help).setOnClickListener(view -> openPages("about"));
        shown = preferences().getAll();
        // Attached first, so that the result of a search for an earlier screen is dropped.
        state.post(() -> discover(state, hosts));
    }

    private static void keepClearOfBars(View view, int types) {
        ViewCompat.setOnApplyWindowInsetsListener(view, (padded, insets) -> {
            Insets bars = insets.getInsets(types);
            padded.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        ViewCompat.requestApplyInsets(view);
    }

    private void option(int id, String preference, boolean fallback) {
        MaterialSwitch option = findViewById(id);
        option.setChecked(preferences().getBoolean(preference, fallback));
        option.setOnCheckedChangeListener((box, on) -> {
            preferences().edit().putBoolean(preference, on).apply();
            shown = preferences().getAll();  // this screen shows it already: no rebuild, which would drop a typed address
        });
    }

    /** The dot and words that say what the search is doing. */
    private void status(TextView view, String words, int colour) {
        Drawable dot = getDrawable(R.drawable.dot).mutate();
        dot.setTint(getColor(colour));
        view.setCompoundDrawablesRelativeWithIntrinsicBounds(dot, null, null, null);
        view.setText(words);
    }

    /**
     * Asks before trusting a host's certificate. Swiping the sheet away, or Back, means no.
     * For a certificate that changed, saying no is the prominent choice.
     */
    private void askToTrust(boolean changed, String fingerprint, Runnable yes, Runnable no) {
        BottomSheetDialog sheet = new BottomSheetDialog(this);
        sheet.setContentView(R.layout.trust_sheet);
        TextView title = sheet.findViewById(R.id.title);
        title.setText(changed ? R.string.changed_title : R.string.trust_title);
        if (changed) title.setTextColor(MaterialColors.getColor(title, androidx.appcompat.R.attr.colorError));
        ((TextView) sheet.findViewById(R.id.body)).setText(changed ? R.string.changed_body : R.string.trust_body);
        ((TextView) sheet.findViewById(R.id.fingerprint)).setText(Prefs.grid(fingerprint));

        boolean[] answered = {false};
        MaterialButton primary = sheet.findViewById(R.id.primary);
        MaterialButton secondary = sheet.findViewById(R.id.secondary);
        MaterialButton accept = changed ? secondary : primary;
        MaterialButton refuse = changed ? primary : secondary;
        accept.setText(changed ? R.string.trust_new : R.string.trust);
        if (changed) accept.setTextColor(MaterialColors.getColor(accept, androidx.appcompat.R.attr.colorError));
        accept.setOnClickListener(view -> {
            answered[0] = true;
            sheet.dismiss();
            yes.run();
        });
        refuse.setText(R.string.cancel);
        refuse.setOnClickListener(view -> sheet.cancel());
        sheet.setOnDismissListener(dismissed -> {
            if (trust == sheet) trust = null;
            if (!answered[0]) no.run();
        });
        sheet.setCanceledOnTouchOutside(false);
        sheet.getBehavior().setState(BottomSheetBehavior.STATE_EXPANDED);
        sheet.getBehavior().setSkipCollapsed(true);
        trust = sheet;
        sheet.show();
    }

    /** Broadcasts on every network, including USB tethering, and lists whoever answers. */
    private void discover(TextView state, LinearLayout hosts) {
        hosts.removeAllViews();
        // The shapes that morph say it is searching, in place of the dot.
        View searching = findViewById(R.id.searching);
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
                for (String host : found) {
                    String[] parts = host.split("\n", 2);
                    View row = getLayoutInflater().inflate(R.layout.host_row, hosts, false);
                    ((TextView) row.findViewById(R.id.name)).setText(parts[0]);
                    ((TextView) row.findViewById(R.id.where)).setText(parts[1]);
                    row.findViewById(R.id.card).setOnClickListener(view -> connect(parts[1]));
                    hosts.addView(row);
                }
                for (int i = 0; i < hosts.getChildCount(); i++) {
                    ((ListItemLayout) hosts.getChildAt(i)).updateAppearance(i, hosts.getChildCount());
                }
                if (found.isEmpty()) status(state, getString(R.string.no_host), R.color.muted);
                else status(state, found.size() == 1 ? getString(R.string.one_host)
                        : getString(R.string.hosts, found.size()), R.color.found);
            });
        }).start();
    }

    /** Anything can be in a QR code, so only exactly the host app's kind is followed. */
    private void pair(String scanned) {
        Matcher code = CODE.matcher(scanned);
        if (code.matches()) connect(code.group(1), code.group(2), code.group(3));
        else showAddress(getString(R.string.bad_code));
    }

    private void connect(String address) {
        connect(address, null, null);
    }

    /** The PIN and certificate fingerprint are those of a scanned code, otherwise null. */
    private void connect(String address, String pin, String scanned) {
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
        web.setBackgroundColor(dark ? Color.BLACK : 0xFFFCFCFC);  // no white flash while the page loads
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
                // A scanned code names the certificate to expect, so there is nothing to ask the first time.
                if (scanned != null && !scanned.equals(fingerprint.replace(":", ""))) {
                    // Posted, as this is a callback of the view being destroyed, and posted before
                    // cancelling, or the failed load would report "cannot reach" first.
                    view.post(() -> {
                        if (view == web) showAddress(getString(R.string.code_mismatch));
                    });
                    handler.cancel();
                    return;
                }
                if (known == null && scanned != null) {
                    preferences().edit().putString(target.pin(), fingerprint).apply();
                    handler.proceed();
                    return;
                }
                if (fingerprint.equals(known)) {
                    handler.proceed();
                    return;
                }
                askToTrust(known != null, fingerprint, () -> {
                    preferences().edit().putString(target.pin(), fingerprint).apply();
                    handler.proceed();
                }, () -> {
                    handler.cancel();
                    if (view == web && !isDestroyed()) showAddress(null);
                });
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
            public void onPageFinished(WebView view, String url) {
                View loading = findViewById(R.id.loading);
                if (view == web && loading != null) loading.setVisibility(View.GONE);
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
        FrameLayout screen = new FrameLayout(this);
        screen.addView(web);
        getLayoutInflater().inflate(R.layout.loading, screen);
        setContentView(screen);
        keepClearOfBars(screen, WindowInsetsCompat.Type.ime());  // the picture stays above the keyboard
        back.setEnabled(true);
        if (wifi != null) wifi.acquire();
        stayConnected(host);
        if (Build.VERSION.SDK_INT >= 30) web.requestUnbufferedDispatch(InputDevice.SOURCE_CLASS_POINTER);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        FastScreen.use(this, true);
        WindowInsetsControllerCompat bars = WindowCompat.getInsetsController(getWindow(), getWindow().getDecorView());
        bars.setSystemBarsBehavior(WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
        bars.hide(WindowInsetsCompat.Type.systemBars());
        web.loadUrl((encrypted ? "https://" : "http://") + host + ":" + target.port + "/?app=android&theme=" + (dark ? "dark" : "light")
                + "&lang=" + Prefs.language(this) + "&name=" + Uri.encode(Build.MODEL)
                + (pin == null ? "" : "#pin=" + pin));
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

    private void disconnect() {
        if (web == null) return;
        WebView closing = web;
        closing.loadUrl("about:blank");  // lets the page tell the host it is leaving
        closing.postDelayed(() -> {
            if (closing == web) showAddress(null);
        }, 300);
    }
}
