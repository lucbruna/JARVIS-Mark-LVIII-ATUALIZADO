package com.fatihmakes.jarvisremote;

import android.util.Log;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.Socket;
import java.net.URI;
import java.security.SecureRandom;
import java.security.cert.X509Certificate;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocketFactory;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/**
 * Minimal RFC 6455 WebSocket binary client for JARVIS /ws/phone-audio.
 *
 * No external libraries: only Android framework APIs available since API 24
 * (java.net.Socket, javax.net.ssl, android.util.Base64).
 * The phone talks only to the JARVIS dashboard on the local network, whose
 * HTTPS certificate is self-signed and explicitly accepted by the user in
 * MainActivity before any microphone audio is sent.
 */
final class PhoneMicClient {
    private static final String TAG = "JarvisPhoneMic";
    private static final SecureRandom RNG = new SecureRandom();

    private Socket socket;
    private OutputStream out;
    private volatile boolean open;

    /** Connect to ws(s)://host:port/ws/phone-audio?token=... */
    synchronized void connect(String wsUrl) throws IOException {
        close();
        URI uri = URI.create(wsUrl);
        String scheme = uri.getScheme() == null ? "ws" : uri.getScheme().toLowerCase();
        boolean tls = "wss".equals(scheme);
        String host = uri.getHost();
        int port = uri.getPort() > 0 ? uri.getPort() : (tls ? 443 : 80);
        if (host == null) throw new IOException("Invalid dashboard URL");

        socket = tls ? trustAllSocketFactory().createSocket(host, port) : new Socket(host, port);
        socket.setSoTimeout(8000);
        socket.setTcpNoDelay(true);
        out = socket.getOutputStream();

        byte[] nonceBytes = new byte[16];
        RNG.nextBytes(nonceBytes);
        String key = b64(nonceBytes);
        String path = uri.getRawPath() == null || uri.getRawPath().isEmpty() ? "/" : uri.getRawPath();
        if (uri.getRawQuery() != null) path += "?" + uri.getRawQuery();

        String req = "GET " + path + " HTTP/1.1\r\n"
                + "Host: " + host + ":" + port + "\r\n"
                + "Upgrade: websocket\r\n"
                + "Connection: Upgrade\r\n"
                + "Sec-WebSocket-Key: " + key + "\r\n"
                + "Sec-WebSocket-Version: 13\r\n"
                + "Origin: " + (tls ? "https" : "http") + "://" + host + ":" + port + "\r\n\r\n";
        out.write(req.getBytes("UTF-8"));
        out.flush();

        // Read the handshake response headers (server responds 101 before any audio).
        InputStream in = socket.getInputStream();
        StringBuilder headers = new StringBuilder();
        int cur;
        while ((cur = in.read()) != -1) {
            headers.append((char) cur);
            if (headers.length() >= 4 && headers.substring(headers.length() - 4).equals("\r\n\r\n")) {
                break;
            }
        }
        String head = headers.toString();
        if (!head.startsWith("HTTP/1.1 101")) {
            throw new IOException("WebSocket upgrade failed: " + head.split("\r\n", 2)[0]);
        }
        open = true;
        Log.i(TAG, "Phone microphone connected to " + host + ":" + port);
    }

    /** Send one PCM16 chunk as a masked binary WebSocket frame. */
    synchronized void send(byte[] pcm) throws IOException {
        if (!open || out == null) throw new IOException("WebSocket not open");
        int len = pcm.length;
        int headerLen = len < 126 ? 2 : (len < 65536 ? 4 : 10);
        byte[] frame = new byte[headerLen + 4 + len];
        frame[0] = (byte) 0x82; // FIN + binary opcode
        if (len < 126) {
            frame[1] = (byte) (0x80 | len);
        } else if (len < 65536) {
            frame[1] = (byte) (0x80 | 126);
            frame[2] = (byte) (len >>> 8);
            frame[3] = (byte) len;
        } else {
            frame[1] = (byte) (0x80 | 127);
            for (int i = 0; i < 8; i++) frame[2 + i] = (byte) (len >>> (56 - 8 * i));
        }
        byte[] mask = new byte[4];
        RNG.nextBytes(mask);
        System.arraycopy(mask, 0, frame, headerLen, 4);
        for (int i = 0; i < len; i++) frame[headerLen + 4 + i] = (byte) (pcm[i] ^ mask[i & 3]);
        out.write(frame);
        out.flush();
    }

    synchronized void close() {
        open = false;
        try {
            if (out != null) out.write(new byte[]{(byte) 0x88, (byte) 0x80, 0, 0, 0, 0});
        } catch (IOException ignored) {
        }
        try {
            if (socket != null) socket.close();
        } catch (IOException ignored) {
        }
        socket = null;
        out = null;
    }

    boolean isOpen() {
        return open;
    }

    private static SSLSocketFactory trustAllSocketFactory() throws IOException {
        try {
            // The dashboard uses a per-install self-signed certificate on the LAN.
            // MainActivity asks the user to accept it before connecting.
            TrustManager[] tm = {new X509TrustManager() {
                public void checkClientTrusted(X509Certificate[] chain, String authType) {}
                public void checkServerTrusted(X509Certificate[] chain, String authType) {}
                public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            }};
            SSLContext ctx = SSLContext.getInstance("TLS");
            ctx.init(null, tm, RNG);
            return ctx.getSocketFactory();
        } catch (Exception e) {
            throw new IOException("TLS init failed", e);
        }
    }

    private static String b64(byte[] data) {
        return android.util.Base64.encodeToString(data, android.util.Base64.NO_WRAP);
    }
}
