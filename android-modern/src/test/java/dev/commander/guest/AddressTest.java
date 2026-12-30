package dev.commander.guest;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import org.junit.Test;

public class AddressTest {
    @Test
    public void everySpellingFindsTheSameCertificate() {
        for (String typed : new String[] {"pc.local", "PC.Local:8080", "pc.local:08080", "https://PC.LOCAL/"}) {
            assertEquals("pin:pc.local:8080", Address.parse(typed).pin());
        }
        assertTrue(Address.parse("https://pc.local").https);
        assertFalse(Address.parse("http://pc.local").https);
    }

    @Test
    public void refusesWhatIsNotAnAddress() {
        for (String typed : new String[] {"", "a b", "--flag", "pc:0", "pc:70000", "https://me@evil"}) {
            assertNull(typed, Address.parse(typed));
        }
    }
}
