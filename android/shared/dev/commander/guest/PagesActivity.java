package dev.commander.guest;

import android.app.Activity;
import android.app.NotificationManager;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.webkit.JavascriptInterface;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.io.Reader;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/**
 * The about, help, setup, settings and other pages, which ship inside the app and work offline.
 * Only these local pages get the bridge to the app's settings: links elsewhere open in the browser.
 */
public class PagesActivity extends Activity {
    private static final String PAGES = "file:///android_asset/pages.html";
    private static final int EXPORT = 1, IMPORT = 2;
    private WebView web;
    private String exporting;

    @Override
    protected void attachBaseContext(Context base) {
        super.attachBaseContext(Prefs.localized(base));
    }

    @Override
    protected void onCreate(Bundle state) {
        boolean dark = Prefs.dark(this);
        setTheme(dark ? android.R.style.Theme_DeviceDefault_NoActionBar
                : android.R.style.Theme_DeviceDefault_Light_NoActionBar);
        super.onCreate(state);
        web = new WebView(this);
        web.setBackgroundColor(dark ? 0xFF000000 : 0xFFFCFCFC);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.setWebChromeClient(new WebChromeClient());  // without one, confirm() does nothing
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                if (url.toString().startsWith(PAGES)) return false;
                if ("https".equals(url.getScheme())) open(new Intent(Intent.ACTION_VIEW, url));
                return true;
            }
        });
        web.addJavascriptInterface(new Bridge(), "Native");
        FrameLayout screen = new FrameLayout(this);
        screen.setBackgroundColor(dark ? 0xFF000000 : 0xFFFCFCFC);
        screen.setFitsSystemWindows(true);  // Android 15 draws apps under the system bars
        screen.addView(web);
        setContentView(screen);
        getWindow().setStatusBarColor(dark ? 0xFF000000 : 0xFFFCFCFC);  // Android 15 ignores these two
        getWindow().setNavigationBarColor(dark ? 0xFF000000 : 0xFFFCFCFC);
        if (!dark) {
            getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR
                    | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        }
        if (state != null) exporting = state.getString("exporting");  // the file picker may still be open
        String section = state != null ? state.getString("section") : getIntent().getStringExtra("section");
        web.loadUrl(PAGES + "?theme=" + (dark ? "dark" : "light") + "&lang=" + Prefs.language(this)
                + "#" + (section == null ? "about" : section));
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putString("exporting", exporting);
        String url = web.getUrl();
        if (url != null) state.putString("section", Uri.parse(url).getFragment());
    }

    @Override
    protected void onDestroy() {
        web.destroy();
        super.onDestroy();
    }

    private void open(Intent intent) {
        try {
            startActivity(intent);
        } catch (ActivityNotFoundException none) {
            // no app for it, such as a device without a browser
        }
    }

    /** "granted", "denied", or "" for a permission this app never asks for. */
    private String permission(String name) {
        try {
            PackageInfo info = getPackageManager().getPackageInfo(getPackageName(), PackageManager.GET_PERMISSIONS);
            if (info.requestedPermissions == null || !Arrays.asList(info.requestedPermissions).contains(name)) return "";
        } catch (PackageManager.NameNotFoundException impossible) {
            return "";
        }
        return checkSelfPermission(name) == PackageManager.PERMISSION_GRANTED ? "granted" : "denied";
    }

    private class Bridge {
        @JavascriptInterface
        public String state() throws JSONException {
            return new JSONObject()
                    .put("theme", Prefs.of(PagesActivity.this).getString("theme", ""))
                    .put("lang", Prefs.of(PagesActivity.this).getString("lang", ""))
                    .put("auto", Prefs.of(PagesActivity.this).getBoolean("auto", false))
                    .put("background", Prefs.of(PagesActivity.this).getBoolean("background", true))
                    .put("address", Prefs.of(PagesActivity.this).getString("address", ""))
                    .put("camera", permission("android.permission.CAMERA"))
                    .put("notifications",
                            getSystemService(NotificationManager.class).areNotificationsEnabled() ? "granted" : "denied")
                    .toString();
        }

        /** Saves these settings together. With `replace`, the ones not named go back to what they were at first. */
        @JavascriptInterface
        public void apply(String settings, boolean replace) throws JSONException {
            JSONObject values = new JSONObject(settings);
            SharedPreferences.Editor edit = Prefs.of(PagesActivity.this).edit();
            for (String name : new String[] {"auto", "background", "address", "theme", "lang"}) {
                if (!values.has(name)) {
                    if (replace) edit.remove(name);
                } else if (name.equals("auto") || name.equals("background")) {
                    edit.putBoolean(name, values.getBoolean(name));
                } else {
                    edit.putString(name, values.getString(name));
                }
            }
            String before = look();
            edit.apply();
            if (!look().equals(before)) runOnUiThread(PagesActivity.this::recreate);
        }

        private String look() {
            SharedPreferences saved = Prefs.of(PagesActivity.this);
            return saved.getString("theme", "") + " " + saved.getString("lang", "");
        }

        @JavascriptInterface
        public void export(String text) {
            runOnUiThread(() -> {
                exporting = text;
                pick(new Intent(Intent.ACTION_CREATE_DOCUMENT).setType("application/json")
                        .putExtra(Intent.EXTRA_TITLE, "commander-settings.json"), EXPORT);
            });
        }

        /** Asks for a file; its text goes back to the page's imported(). */
        @JavascriptInterface
        public void load() {
            runOnUiThread(() -> pick(new Intent(Intent.ACTION_OPEN_DOCUMENT).setType("*/*"), IMPORT));
        }

        /** Everything the app keeps: settings, trusted certificates and the pairing in the WebView. */
        @JavascriptInterface
        public void clear() {
            Prefs.of(PagesActivity.this).edit().clear().apply();
            runOnUiThread(() -> {
                WebStorage.getInstance().deleteAllData();
                web.clearSslPreferences();
            });
        }

        @JavascriptInterface
        public void settings() {
            open(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                    Uri.fromParts("package", getPackageName(), null)));
        }

        @JavascriptInterface
        public void close() {
            runOnUiThread(PagesActivity.this::finish);
        }
    }

    private void pick(Intent intent, int request) {
        try {
            startActivityForResult(intent.addCategory(Intent.CATEGORY_OPENABLE), request);
        } catch (ActivityNotFoundException none) {
            // a device without a file picker
        }
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        if (result != RESULT_OK || data == null || data.getData() == null) return;
        try {
            if (request == EXPORT && exporting != null) {
                try (OutputStream out = getContentResolver().openOutputStream(data.getData(), "wt")) {
                    out.write(exporting.getBytes(StandardCharsets.UTF_8));
                }
                exporting = null;
            } else if (request == IMPORT) {
                char[] text = new char[100001];  // one more than the page accepts
                int length = 0;
                try (Reader in = new InputStreamReader(getContentResolver().openInputStream(data.getData()),
                        StandardCharsets.UTF_8)) {
                    for (int read; length < text.length && (read = in.read(text, length, text.length - length)) > 0; ) {
                        length += read;
                    }
                }
                web.evaluateJavascript("imported(" + JSONObject.quote(new String(text, 0, length)) + ")", null);
            }
        } catch (IOException | SecurityException failed) {
            web.evaluateJavascript("imported('')", null);  // says that nothing changed
        }
    }
}
