package dev.commander.guest;

import org.json.JSONObject;

import java.io.IOException;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.Set;

/** Finds the computers that run Commander. */
final class Discovery {
    private static final int PORT = 47811;

    /** Broadcasts on every network, including USB tethering. "name\naddress:port" of whoever answers. Takes 1.5 s. */
    static Set<String> search() {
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
                    socket.send(new DatagramPacket(question, question.length, target, PORT));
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
        return found;
    }
}
