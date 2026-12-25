package com.fatihmakes.jarvisremote;

import android.util.Log;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.Socket;
import java.net.URI;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSocket;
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
 *
 * Server frames (status broadcasts, ping, close) are drained on a
 * daemon thread so they never fill the socket buffer and stall audio uploads.
 */
final class PhoneMicClient {
    private static final String TAG = "JarvisPhoneMic";
    private static final SecureRandom RNG = new SecureRandom();

    private Socket socket;
    private OutputStream out;
    private Thread reader;
    private volatile boolean open;

    /** Connect to ws(s)://host:port/ws/phone-audio?token=... */
    synchronized void connect(String wsUrl, String expectedFingerprint) throws IOException {
        close();
        URI uri = URI.create(wsUrl);
        String scheme = uri.getScheme() == null ? "ws" : uri.getScheme().toLowerCase();
        boolean tls = "wss".equals(scheme);
        String host = uri.getHost();
        int port = uri.getPort() > 0 ? uri.getPort() : (tls ? 443 : 80);
        if (host == null) throw new IOException("Invalid dashboard URL");

        socket = tls ? tlsSocket(host, port, expectedFingerprint) : new Socket(host, port);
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

        // Read handshake response headers (server responds 101 before any audio).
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
        socket.setSoTimeout(0);
        open = true;
        reader = new Thread(new Runnable() {
            public void run() { drain(); }
        }, "jarvis-ws-reader");
        reader.setDaemon(true);
        reader.start();
        Log.i(TAG, "Phone microphone connected to " + host + ":" + port);
    }

    /** Send one PCM16 chunk as a masked binary WebSocket frame. */
    synchronized void send(byte[] pcm) throws IOException {
        if (!open || out == null) throw new IOException("WebSocket not open");
        int len = pcm.length;
        int headerLen = len < 126 ? 2 : (len < 65536 ? 4 : 10);
        byte[] frame = new byte[headerLen + 4 + len];
        frame[0] = (byte) 0x82; // FIN + binary opcode
        writeLength(frame, len);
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
        reader = null;
    }

    boolean isOpen() {
        return open;
    }

    private static void writeLength(byte[] frame, int len) {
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
    }

    /** Consume server broadcasts, pings and close frames until the socket ends. */
    private void drain() {
        Socket s = socket;
        if (s == null) return;
        try {
            InputStream in = s.getInputStream();
            byte[] hdr = new byte[2];
            while (open) {
                if (!readFully(in, hdr, 2)) break;
                int opcode = hdr[0] & 0x0F;
                long len = hdr[1] & 0x7F;
                if (len == 126) {
                    byte[] b = new byte[2];
                    if (!readFully(in, b, 2)) break;
                    len = ((b[0] & 0xFFL) << 8) | (b[1] & 0xFFL);
                } else if (len == 127) {
                    byte[] b = new byte[8];
                    if (!readFully(in, b, 8)) break;
                    len = 0;
                    for (int i = 0; i < 8; i++) len = (len << 8) | (b[i] & 0xFFL);
                }
                if ((hdr[1] & 0x80) != 0) skipFully(in, 4);
                skipFully(in, len);
                if (opcode == 0x8) break;            // server close frame
                if (opcode == 0x9) sendPong();       // ping: reply masked pong
            }
        } catch (Exception ignored) {
        } finally {
            close();
        }
    }

    private synchronized void sendPong() throws IOException {
        if (open && out != null) {
            out.write(new byte[]{(byte) 0x8A, (byte) 0x80, 0, 0, 0, 0});
            out.flush();
        }
    }

    private static boolean readFully(InputStream in, byte[] buf, int n) throws IOException {
        int got = 0;
        while (got < n) {
            int r = in.read(buf, got, n - got);
            if (r == -1) return false;
            got += r;
        }
        return true;
    }

    private static void skipFully(InputStream in, long n) throws IOException {
        byte[] scratch = new byte[4096];
        while (n > 0) {
            int r = in.read(scratch, 0, (int) Math.min(scratch.length, n));
            if (r == -1) throw new IOException("Unexpected end of WebSocket frame");
            n -= r;
        }
    }

    private static Socket tlsSocket(String host, int port, String expectedFingerprint) throws IOException {
        try {
            SSLSocket ssl;
            if (expectedFingerprint == null || expectedFingerprint.isEmpty()) {
                // Publicly trusted certificates use Android's normal trust store.
                ssl = (SSLSocket) SSLSocketFactory.getDefault().createSocket(host, port);
            } else {
                final String expected = expectedFingerprint.toLowerCase(java.util.Locale.ROOT);
                TrustManager[] tm = {new X509TrustManager() {
                public void checkClientTrusted(X509Certificate[] chain, String authType) {}
                public void checkServerTrusted(X509Certificate[] chain, String authType)
                        throws CertificateException {
                    if (chain == null || chain.length == 0
                            || !fingerprint(chain[0]).equals(expected)) {
                        throw new CertificateException("Dashboard certificate pin mismatch");
                    }
                }
                public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
                }};
                SSLContext ctx = SSLContext.getInstance("TLS");
                ctx.init(null, tm, RNG);
                ssl = (SSLSocket) ctx.getSocketFactory().createSocket(host, port);
            }
            ssl.startHandshake();
            HostnameVerifier verifier = HttpsURLConnection.getDefaultHostnameVerifier();
            if (!verifier.verify(host, ssl.getSession())) {
                ssl.close();
                throw new IOException("Dashboard certificate does not match " + host);
            }
            return ssl;
        } catch (Exception e) {
            if (e instanceof IOException) throw (IOException) e;
            throw new IOException("TLS init failed", e);
        }
    }

    private static String fingerprint(X509Certificate certificate) throws CertificateException {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(certificate.getEncoded());
            char[] hex = "0123456789abcdef".toCharArray();
            StringBuilder out = new StringBuilder(digest.length * 2);
            for (byte value : digest) {
                out.append(hex[(value >>> 4) & 0x0f]).append(hex[value & 0x0f]);
            }
            return out.toString();
        } catch (java.security.GeneralSecurityException e) {
            throw new CertificateException("Could not fingerprint dashboard certificate", e);
        }
    }

    private static String b64(byte[] data) {
        return android.util.Base64.encodeToString(data, android.util.Base64.NO_WRAP);
    }
}
