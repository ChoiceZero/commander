package dev.commander.guest;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class FingerprintGridTest {
    @Test
    public void onlyHostAppCodesPair() {
        String fingerprint = new String(new char[32]).replace("\0", "AB");
        assertTrue(MainActivity.CODE.matcher("http://192.168.1.5:8080/#pin=012345").matches());
        assertTrue(MainActivity.CODE.matcher("https://192.168.1.5:8080/#pin=012345&fp=" + fingerprint).matches());
        assertFalse(MainActivity.CODE.matcher("https://example.com/").matches());
        assertFalse(MainActivity.CODE.matcher("http://192.168.1.5:8080/#pin=012345&x=1").matches());
        assertFalse(MainActivity.CODE.matcher("http://me@evil:80/#pin=012345").matches());
    }

    @Test
    public void eightPairsPerRowInTwoGroups() {
        assertEquals("00 01 02 03   04 05 06 07\n08 09",
                MainActivity.grid("00:01:02:03:04:05:06:07:08:09"));
    }
}
