package dev.commander.guest;

import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;

import java.util.Locale;

/** What both apps keep, and the language and theme that follow from it. */
final class Prefs {
    /** The file MainActivity.getPreferences() always used, so that updates keep what was saved. */
    static SharedPreferences of(Context context) {
        String name = "dev.commander.guest.MainActivity";
        String prefix = context.getPackageName() + ".";
        return context.getSharedPreferences(name.startsWith(prefix) ? name.substring(prefix.length()) : name,
                Context.MODE_PRIVATE);
    }

    /** For attachBaseContext: the chosen language, or the system's if none is. */
    static Context localized(Context base) {
        String language = of(base).getString("lang", "");
        if (language.isEmpty()) return base;
        Configuration change = new Configuration();
        change.fontScale = 0;  // 0 means "keep the system's"
        change.setLocale(new Locale(language));
        return base.createConfigurationContext(change);
    }

    static boolean dark(Context context) {
        String theme = of(context).getString("theme", "");
        if (!theme.isEmpty()) return theme.equals("dark");
        int night = context.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK;
        return night == Configuration.UI_MODE_NIGHT_YES;
    }

    static String language(Context context) {
        return context.getResources().getConfiguration().getLocales().get(0).getLanguage();
    }

    /** "AA:BB:…" as rows of eight pairs, in two groups of four, which can be compared by eye. */
    static String grid(String fingerprint) {
        String[] pairs = fingerprint.split(":");
        StringBuilder text = new StringBuilder();
        for (int i = 0; i < pairs.length; i++) {
            if (i > 0) text.append(i % 8 == 0 ? "\n" : i % 4 == 0 ? "   " : " ");
            text.append(pairs[i]);
        }
        return text.toString();
    }
}
