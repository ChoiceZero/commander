package dev.commander.guest;

import android.content.SharedPreferences;
import android.net.http.SslCertificate;

import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** A typed host address. Its certificate is kept under one spelling, however the address was typed. */
final class Address {
    private static final Pattern TYPED =
            Pattern.compile("(?:http(s)?://)?([A-Za-z0-9][A-Za-z0-9.-]{0,252})(?::(\\d{1,5}))?/?");
    final String host;
    final int port;
    final boolean https;

    private Address(String host, int port, boolean https) {
        this.host = host;
        this.port = port;
        this.https = https;
    }

    /** Null if it is not an address. */
    static Address parse(String typed) {
        Matcher match = TYPED.matcher(typed);
        if (!match.matches()) return null;
        int port = match.group(3) == null ? 8080 : Integer.parseInt(match.group(3));
        if (port < 1 || port > 65535) return null;
        return new Address(match.group(2).toLowerCase(Locale.ROOT), port, match.group(1) != null);
    }

    /** Of a host's certificate, as the host shows it. Null if there is none. */
    static String fingerprint(SslCertificate certificate) {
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

    /** The preference that holds the fingerprint of the certificate trusted for this host. */
    String pin() {
        return "pin:" + host + ":" + port;
    }

    /** That fingerprint, or null. Older versions saved it under the address as it was typed. */
    String trusted(SharedPreferences preferences) {
        String fingerprint = preferences.getString(pin(), null);
        if (fingerprint != null) return fingerprint;
        for (String name : preferences.getAll().keySet()) {
            Address old = name.startsWith("pin:") ? parse(name.substring(4)) : null;
            if (old != null && old.pin().equals(pin())) return preferences.getString(name, null);
        }
        return null;
    }
}
