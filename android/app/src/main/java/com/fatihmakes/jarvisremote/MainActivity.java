package com.fatihmakes.jarvisremote;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.net.Uri;
import android.net.http.SslCertificate;
import android.os.Build;
import android.os.Bundle;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.PermissionRequest;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.URL;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.CertificateFactory;
import java.security.cert.X509Certificate;
import java.util.Arrays;
import java.util.Collections;

import javax.net.ssl.HostnameVerifier;
import javax.net.ssl.HttpsURLConnection;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLSession;
import javax.net.ssl.TrustManager;
import javax.net.ssl.X509TrustManager;

/**
 * JARVIS Mark LVIII Android companion.
 *
 * A WebView client for the desktop dashboard (dashboard/server.py): QR pairing,
 * commands, file upload, chat and activity log. The MIC button streams PCM16
 * audio natively to /ws/phone-audio so voice works even when the dashboard is
 * served over plain HTTP on the LAN (where WebView getUserMedia is blocked).
 *
 * Java 8 syntax is used without lambdas so javac can compile directly against
 * android.jar as the bootclasspath (which omits LambdaMetafactory).
 */
public class MainActivity extends Activity {
    private static final String TAG = "JarvisRemote";
    private static final String PREFS = "jarvis_remote";
    private static final String KEY_URL = "server_url";
    private static final String KEY_TOKEN = "session_token";
    private static final String KEY_KEY = "session_key";
    private static final String KEY_DEVICE = "device_token";
    private static final int REQ_RECORD_AUDIO = 42;
    private static final int REQ_FILE_CHOOSER = 43;
    private static final int REQ_POST_NOTIFICATIONS = 44;

    private WebView web;
    private Button micBtn;
    private PhoneMicClient mic;
    private AudioRecord recorder;
    private Thread micThread;
    private volatile boolean micOn;
    private SharedPreferences prefs;
    private ValueCallback<Uri[]> filePathCallback;

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        Uri data = intent.getData();
        if (data != null && ("http".equalsIgnoreCase(data.getScheme())
                || "https".equalsIgnoreCase(data.getScheme()))) {
            loadDashboardUrl(data.toString());
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#07090F"));

        web = new WebView(this);
        web.setLayoutParams(new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);       // sessionStorage/localStorage hold the auth token
        s.setDatabaseEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        s.setMediaPlaybackRequiresUserGesture(false);
        s.setUserAgentString(s.getUserAgentString() + " JARVIS-Android/58");

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest req) {
                return handleUrl(String.valueOf(req.getUrl()), true);
            }

            @Override
            @SuppressWarnings("deprecation")
            public boolean shouldOverrideUrlLoading(WebView v, String url) {
                return handleUrl(url, true);
            }

            @Override
            public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest req) {
                Uri uri = req.getUrl();
                if ("http".equalsIgnoreCase(uri.getScheme())
                        && !isPrivateHttpHost(uri.getHost())) {
                    return new WebResourceResponse("text/plain", "utf-8", 403,
                            "Blocked non-LAN HTTP request", Collections.<String, String>emptyMap(),
                            new ByteArrayInputStream(new byte[0]));
                }
                return null;
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                restoreSession(v, url);
            }

            @Override
            @SuppressWarnings("deprecation")
            public void onReceivedSslError(WebView v, final SslErrorHandler handler,
                                           android.net.http.SslError error) {
                // The dashboard generates its own self-signed LAN certificate.
                // Ask before trusting it, then pin the exact certificate for
                // the native microphone WebSocket as well as this WebView.
                final String url = error.getUrl();
                final String pinKey = certificatePinKey(url);
                final String pin;
                try {
                    pin = certificateFingerprint(error.getCertificate());
                } catch (Exception e) {
                    handler.cancel();
                    toast("Could not read the dashboard certificate");
                    return;
                }
                final String host = Uri.parse(url).getHost();
                new AlertDialog.Builder(MainActivity.this)
                        .setTitle("JARVIS certificate")
                        .setMessage("The dashboard certificate is not trusted by Android. "
                                + "Only approve it if this is the certificate shown by your "
                                + "JARVIS computer.\n\nHost: " + host
                                + "\nSHA-256: " + pin
                                + "\n\n" + error.getPrimaryError())
                        .setPositiveButton("Trust", new DialogInterface.OnClickListener() {
                            public void onClick(DialogInterface d, int w) {
                                prefs.edit().putString(pinKey, pin).apply();
                                handler.proceed();
                            }
                        })
                        .setNegativeButton("Cancel", new DialogInterface.OnClickListener() {
                            public void onClick(DialogInterface d, int w) { handler.cancel(); }
                        })
                        .show();
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(final PermissionRequest request) {
                runOnUiThread(new Runnable() {
                    public void run() {
                        String dashboard = prefs.getString(KEY_URL, "");
                        if (!sameOrigin(request.getOrigin().toString(), dashboard)) {
                            request.deny();
                            return;
                        }
                        String[] resources = request.getResources();
                        if (resources.length != 1
                                || !PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(resources[0])) {
                            request.deny();
                            return;
                        }
                        for (String res : request.getResources()) {
                            if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(res)
                                    && checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                                    != PackageManager.PERMISSION_GRANTED) {
                                request.deny();
                                return;
                            }
                        }
                        request.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
                    }
                });
            }

            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> callback,
                                             FileChooserParams params) {
                if (filePathCallback != null) filePathCallback.onReceiveValue(null);
                filePathCallback = callback;
                Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                picker.addCategory(Intent.CATEGORY_OPENABLE);
                picker.setType("*/*");
                try {
                    startActivityForResult(Intent.createChooser(picker, "Send file to JARVIS"),
                            REQ_FILE_CHOOSER);
                    return true;
                } catch (Exception e) {
                    filePathCallback = null;
                    return false;
                }
            }
        });
        root.addView(web);

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setBackgroundColor(Color.parseColor("#0B1018"));
        bar.setGravity(Gravity.CENTER);
        micBtn = barButton("🎤 MIC", Color.parseColor("#6366F1"));
        micBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { toggleMic(); }
        });
        bar.addView(micBtn, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        Button serverBtn = barButton("🌐 SERVER", Color.parseColor("#1F2937"));
        serverBtn.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { chooseServer(); }
        });
        bar.addView(serverBtn, new LinearLayout.LayoutParams(0,
                ViewGroup.LayoutParams.WRAP_CONTENT, 1f));
        root.addView(bar, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        setContentView(root);

        Intent intent = getIntent();
        Uri data = intent.getData();
        if (data != null && ("http".equalsIgnoreCase(data.getScheme())
                || "https".equalsIgnoreCase(data.getScheme()))) {
            // QR code opened directly in this app (VIEW intent on /auto-login).
            loadDashboardUrl(data.toString());
        } else {
            String saved = prefs.getString(KEY_URL, "");
            if (!saved.isEmpty()) {
                loadDashboardUrl(saved);
            } else {
                web.loadData("<html><body style='background:#07090F;color:#DDE3ED;"
                                + "font-family:sans-serif;padding:32px;text-align:center'>"
                                + "<h2 style='color:#6366F1'>JARVIS</h2>"
                                + "<p>Scan the QR code shown by <b>REMOTE CONTROL</b> in the "
                                + "JARVIS desktop app, or tap <b>SERVER</b> below and enter "
                                + "the address (e.g. http://192.168.1.108:8000).</p>"
                                + "</body></html>",
                        "text/html", "UTF-8");
            }
        }
    }

    private Button barButton(String label, int bg) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextColor(Color.WHITE);
        b.setAllCaps(false);
        b.setBackgroundColor(bg);
        b.setPadding(8, 20, 8, 20);
        return b;
    }

    /**
     * Decide whether a page-initiated navigation should be handled by this app.
     * Same-origin navigation MUST stay in the WebView: intercepting it with
     * loadUrl() would reload the page and wipe sessionStorage (the auth token),
     * and storing a relative URL would corrupt server_url with "null://null".
     * Only cross-origin/QR deep links are loaded explicitly here.
     */
    private boolean handleUrl(String url, boolean fromPage) {
        if (url == null) return false;
        if (!url.startsWith("http://") && !url.startsWith("https://")) return false;
        String saved = prefs.getString(KEY_URL, "");
        if (fromPage && !saved.isEmpty() && sameOrigin(url, saved)) return false;
        loadDashboardUrl(url);
        return true;
    }

    private static boolean sameOrigin(String url, String origin) {
        Uri a = Uri.parse(url);
        Uri b = Uri.parse(origin);
        if (a.getScheme() == null || b.getScheme() == null
                || a.getHost() == null || b.getHost() == null) return false;
        if (!a.getScheme().equalsIgnoreCase(b.getScheme())) return false;
        if (!a.getHost().equalsIgnoreCase(b.getHost())) return false;
        int pa = a.getPort() > 0 ? a.getPort()
                : ("https".equalsIgnoreCase(a.getScheme()) ? 443 : 80);
        int pb = b.getPort() > 0 ? b.getPort()
                : ("https".equalsIgnoreCase(b.getScheme()) ? 443 : 80);
        return pa == pb;
    }

    private void loadDashboardUrl(String url) {
        Uri u = Uri.parse(url);
        String scheme = u.getScheme();
        String host = u.getHost();
        if (!("http".equalsIgnoreCase(scheme) || "https".equalsIgnoreCase(scheme))
                || host == null || host.isEmpty()) {
            toast("Enter a valid HTTP or HTTPS dashboard address");
            return;
        }
        if ("http".equalsIgnoreCase(scheme) && !isPrivateHttpHost(host)) {
            toast("Unencrypted dashboard connections are limited to private LAN addresses");
            return;
        }
        String origin = scheme.toLowerCase(java.util.Locale.ROOT) + "://" + host
                + (u.getPort() > 0 ? ":" + u.getPort() : "");
        prefs.edit().putString(KEY_URL, origin).apply();
        web.loadUrl(url);
    }

    private static boolean isPrivateHttpHost(String host) {
        if (host == null) return false;
        if ("localhost".equalsIgnoreCase(host)) return true;
        if (host.indexOf(':') >= 0) {
            try {
                byte[] address = InetAddress.getByName(host).getAddress();
                if (address.length == 4) return isPrivateIpv4(address);
                if (address.length == 16) {
                    boolean uniqueLocal = (address[0] & 0xfe) == 0xfc;
                    InetAddress parsed = InetAddress.getByAddress(address);
                    return uniqueLocal || parsed.isLoopbackAddress()
                            || parsed.isLinkLocalAddress() || parsed.isSiteLocalAddress();
                }
            } catch (Exception ignored) {
            }
            return false;
        }
        String[] parts = host.split("\\.", -1);
        if (parts.length != 4) return false;
        byte[] address = new byte[4];
        try {
            for (int i = 0; i < parts.length; i++) {
                int value = Integer.parseInt(parts[i]);
                if (value < 0 || value > 255) return false;
                address[i] = (byte) value;
            }
        } catch (NumberFormatException e) {
            return false;
        }
        return isPrivateIpv4(address);
    }

    private static boolean isPrivateIpv4(byte[] address) {
        int first = address[0] & 0xff;
        int second = address[1] & 0xff;
        return first == 10 || first == 127
                || (first == 172 && second >= 16 && second <= 31)
                || (first == 192 && second == 168);
    }

    private static String certificatePinKey(String url) {
        Uri u = Uri.parse(url);
        String host = u.getHost();
        if (host == null) return "certificate_pin_invalid";
        int port = u.getPort() > 0 ? u.getPort()
                : ("https".equalsIgnoreCase(u.getScheme()) ? 443 : 80);
        return "certificate_pin_" + host.toLowerCase(java.util.Locale.ROOT) + "_" + port;
    }

    private static String certificateFingerprint(SslCertificate certificate) throws Exception {
        Bundle state = SslCertificate.saveState(certificate);
        byte[] der = state == null ? null : state.getByteArray("x509-certificate");
        if (der == null || der.length == 0) throw new IOException("Certificate data unavailable");
        X509Certificate x509 = (X509Certificate) CertificateFactory.getInstance("X.509")
                .generateCertificate(new ByteArrayInputStream(der));
        byte[] digest = MessageDigest.getInstance("SHA-256").digest(x509.getEncoded());
        char[] hex = "0123456789abcdef".toCharArray();
        StringBuilder out = new StringBuilder(digest.length * 2);
        for (byte value : digest) {
            out.append(hex[(value >>> 4) & 0x0f]).append(hex[value & 0x0f]);
        }
        return out.toString();
    }

    /**
     * Persist the dashboard session token/key written by /auto-login or /login
     * so the native MIC button can use it after a WebView restart.
     *
     * We intentionally do NOT force-redirect from /login: login.html already
     * recovers sessions via localStorage device_token to /api/device-login,
     * which remains valid after a desktop restart (session tokens do not).
     */
    private void restoreSession(final WebView v, String url) {
        v.evaluateJavascript(
                "JSON.stringify([sessionStorage.getItem('jarvis_token'),"
                        + "sessionStorage.getItem('jarvis_key'),"
                        + "localStorage.getItem('jarvis_device_token')])",
                new ValueCallback<String>() {
                    public void onReceiveValue(String value) {
                        try {
                            JSONArray arr = new JSONArray(unquote(value));
                            String t = arr.isNull(0) ? "" : arr.getString(0);
                            String k = arr.isNull(1) ? "" : arr.getString(1);
                            String d = arr.length() > 2 && !arr.isNull(2) ? arr.getString(2) : "";
                            SharedPreferences.Editor ed = prefs.edit();
                            if (!t.isEmpty()) ed.putString(KEY_TOKEN, t).putString(KEY_KEY, k);
                            if (!d.isEmpty()) ed.putString(KEY_DEVICE, d);
                            ed.apply();
                        } catch (Exception ignored) {
                        }
                    }
                });
    }

    private static String jsQuote(String s) {
        return "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
    }

    private void chooseServer() {
        final EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setHint("http://192.168.1.108:8000");
        input.setText(prefs.getString(KEY_URL, ""));
        new AlertDialog.Builder(this)
                .setTitle("JARVIS dashboard URL")
                .setMessage("Enter the address shown in REMOTE CONTROL on the desktop app.")
                .setView(input)
                .setPositiveButton("Connect", new DialogInterface.OnClickListener() {
                    public void onClick(DialogInterface d, int w) {
                        String url = input.getText().toString().trim();
                        if (!url.startsWith("http://") && !url.startsWith("https://")) {
                            url = "http://" + url;
                        }
                        loadDashboardUrl(url);
                    }
                })
                .setNegativeButton("Cancel", null)
                .show();
    }

    private void toggleMic() {
        if (micOn) {
            stopMic();
            return;
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M
                && checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, REQ_RECORD_AUDIO);
            return;
        }
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, REQ_POST_NOTIFICATIONS);
            return;
        }
        // Read token + device token from WebView storage, then refresh session
        // via /api/device-login when possible (survives desktop restarts).
        web.evaluateJavascript(
                "JSON.stringify([sessionStorage.getItem('jarvis_token'),"
                        + "localStorage.getItem('jarvis_device_token')])",
                new ValueCallback<String>() {
                    public void onReceiveValue(String value) {
                        String token = "";
                        String device = prefs.getString(KEY_DEVICE, "");
                        try {
                            JSONArray arr = new JSONArray(unquote(value));
                            if (!arr.isNull(0)) token = arr.getString(0);
                            if (arr.length() > 1 && !arr.isNull(1) && !arr.getString(1).isEmpty()) {
                                device = arr.getString(1);
                            }
                        } catch (Exception ignored) {
                        }
                        if (token.isEmpty()) token = prefs.getString(KEY_TOKEN, "");
                        final String fallback = token;
                        final String dev = device;
                        if (dev.isEmpty()) {
                            if (fallback.isEmpty()) {
                                toast("Pair with JARVIS first (QR code or 8-character key)");
                            } else {
                                startMic(fallback);
                            }
                            return;
                        }
                        new Thread(new Runnable() {
                            public void run() {
                                String fresh = refreshSessionToken(dev);
                                final String use = !fresh.isEmpty() ? fresh : fallback;
                                if (use.isEmpty()) {
                                    runOnUiThread(new Runnable() {
                                        public void run() {
                                            toast("Pair with JARVIS first (QR code or 8-character key)");
                                        }
                                    });
                                    return;
                                }
                                startMic(use);
                            }
                        }, "jarvis-device-login").start();
                    }
                });
    }

    /**
     * Exchange a remembered device token for a fresh dashboard session token.
     * Uses the same /api/device-login endpoint as login.html. Returns "" on failure.
     */
    private String refreshSessionToken(String deviceToken) {
        String base = prefs.getString(KEY_URL, "");
        if (base.isEmpty() || deviceToken == null || deviceToken.isEmpty()) return "";
        HttpURLConnection conn = null;
        try {
            URL url = new URL(base.replaceAll("/+$", "") + "/api/device-login");
            conn = (HttpURLConnection) url.openConnection();
            trustDashboardHttps(conn);
            conn.setRequestMethod("POST");
            conn.setConnectTimeout(4000);
            conn.setReadTimeout(4000);
            conn.setDoOutput(true);
            conn.setRequestProperty("Content-Type", "application/json");
            byte[] body = ("{\"device_token\":" + JSONObject.quote(deviceToken) + "}")
                    .getBytes("UTF-8");
            OutputStream os = conn.getOutputStream();
            os.write(body);
            os.close();
            int code = conn.getResponseCode();
            InputStream is = code >= 200 && code < 300 ? conn.getInputStream() : conn.getErrorStream();
            String resp = readAll(is);
            if (code < 200 || code >= 300) return "";
            JSONObject json = new JSONObject(resp);
            if (!json.optBoolean("ok", false)) return "";
            final String tok = json.optString("token", "");
            final String key = json.optString("key", prefs.getString(KEY_KEY, ""));
            if (tok.isEmpty()) return "";
            prefs.edit().putString(KEY_TOKEN, tok).putString(KEY_KEY, key).apply();
            runOnUiThread(new Runnable() {
                public void run() {
                    if (web != null) {
                        web.evaluateJavascript(
                                "sessionStorage.setItem('jarvis_token'," + jsQuote(tok) + ");"
                                        + "sessionStorage.setItem('jarvis_key'," + jsQuote(key) + ");",
                                null);
                    }
                }
            });
            return tok;
        } catch (Exception e) {
            Log.w(TAG, "Device token refresh failed: " + e.getMessage());
            return "";
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static void trustDashboardHttps(HttpURLConnection conn) {
        if (!(conn instanceof HttpsURLConnection)) return;
        try {
            TrustManager[] tm = new TrustManager[]{new X509TrustManager() {
                public void checkClientTrusted(X509Certificate[] chain, String authType) {}
                public void checkServerTrusted(X509Certificate[] chain, String authType) {}
                public X509Certificate[] getAcceptedIssuers() { return new X509Certificate[0]; }
            }};
            SSLContext ctx = SSLContext.getInstance("TLS");
            ctx.init(null, tm, new SecureRandom());
            HttpsURLConnection https = (HttpsURLConnection) conn;
            https.setSSLSocketFactory(ctx.getSocketFactory());
            https.setHostnameVerifier(new HostnameVerifier() {
                public boolean verify(String hostname, SSLSession session) { return true; }
            });
        } catch (Exception ignored) {
        }
    }

    private static String readAll(InputStream is) throws IOException {
        if (is == null) return "";
        BufferedReader br = new BufferedReader(new InputStreamReader(is, "UTF-8"));
        StringBuilder sb = new StringBuilder();
        String line;
        while ((line = br.readLine()) != null) sb.append(line);
        br.close();
        return sb.toString();
    }

    private static String unquote(String json) {
        if (json == null || json.equals("null")) return "";
        String s = json.trim();
        if (s.startsWith("\"") && s.endsWith("\"")) s = s.substring(1, s.length() - 1);
        return s.replace("\\\"", "\"").replace("\\\\", "\\");
    }

    private synchronized void startMic(final String token) {
        if (micOn) return;
        final String base = prefs.getString(KEY_URL, "");
        final String expectedFingerprint = prefs.getString(certificatePinKey(base), "");
        if (base.isEmpty()) {
            toast("Enter the JARVIS server address first");
            return;
        }
        mic = new PhoneMicClient();
        micOn = true;
        startMicService();
        runOnUiThread(new Runnable() {
            public void run() { micBtn.setText("⏹ STOP MIC"); }
        });
        micThread = new Thread(new Runnable() {
            public void run() {
                boolean retried = false;
                String activeToken = token;
                try {
                    while (micOn && !Thread.currentThread().isInterrupted()) {
                        String wsUrl = base.replaceFirst("^http://", "ws://")
                                .replaceFirst("^https://", "wss://")
                                .replaceAll("/+$", "")
                                + "/ws/phone-audio?token=" + Uri.encode(activeToken);
                        try {
                            mic.connect(wsUrl, expectedFingerprint);
                            int min = AudioRecord.getMinBufferSize(16000,
                                    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
                            if (min <= 0) throw new IOException("Microphone unavailable");
                            int chunk = Math.max(min, 3200); // ~100 ms of 16 kHz mono PCM16
                            recorder = new AudioRecord(MediaRecorder.AudioSource.MIC, 16000,
                                    AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, chunk);
                            recorder.startRecording();
                            byte[] buf = new byte[3200];
                            while (micOn && !Thread.currentThread().isInterrupted()) {
                                int n = recorder.read(buf, 0, buf.length);
                                if (n > 0) mic.send(Arrays.copyOf(buf, n));
                            }
                            return;
                        } catch (IOException e) {
                            // Stale session token after desktop restart: refresh once.
                            if (!retried) {
                                retried = true;
                                String dev = prefs.getString(KEY_DEVICE, "");
                                String fresh = refreshSessionToken(dev);
                                if (!fresh.isEmpty() && !fresh.equals(activeToken)) {
                                    activeToken = fresh;
                                    if (mic != null) mic.close();
                                    mic = new PhoneMicClient();
                                    continue;
                                }
                            }
                            throw e;
                        }
                    }
                } catch (final Exception e) {
                    Log.w(TAG, "Phone mic stopped: " + e.getMessage());
                    runOnUiThread(new Runnable() {
                        public void run() { toast("Microphone: " + e.getMessage()); }
                    });
                } finally {
                    stopMic();
                }
            }
        }, "jarvis-phone-mic");
        micThread.start();
    }

    private synchronized void stopMic() {
        micOn = false;
        stopMicService();
        if (recorder != null) {
            try { recorder.stop(); } catch (Exception ignored) {}
            try { recorder.release(); } catch (Exception ignored) {}
            recorder = null;
        }
        if (mic != null) {
            mic.close();
            mic = null;
        }
        runOnUiThread(new Runnable() {
            public void run() {
                if (micBtn != null) micBtn.setText("🎤 MIC");
            }
        });
    }

    private void startMicService() {
        try {
            Intent i = new Intent(this, MicService.class);
            i.setAction(MicService.ACTION_START);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                startForegroundService(i);
            } else {
                startService(i);
            }
        } catch (Exception e) {
            Log.w(TAG, "Foreground mic service unavailable: " + e.getMessage());
        }
    }

    private void stopMicService() {
        try {
            Intent i = new Intent(this, MicService.class);
            i.setAction(MicService.ACTION_STOP);
            startService(i);
        } catch (Exception ignored) {
        }
    }

    private void toast(String msg) {
        Toast.makeText(this, msg, Toast.LENGTH_LONG).show();
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != REQ_FILE_CHOOSER || filePathCallback == null) return;
        Uri[] results = null;
        if (resultCode == RESULT_OK && data != null && data.getData() != null) {
            results = new Uri[]{data.getData()};
        }
        filePathCallback.onReceiveValue(results);
        filePathCallback = null;
    }

    @Override
    public void onRequestPermissionsResult(int code, String[] perms, int[] results) {
        if (code == REQ_RECORD_AUDIO && results.length > 0
                && results[0] == PackageManager.PERMISSION_GRANTED) {
            toggleMic();
        } else if (code == REQ_RECORD_AUDIO) {
            toast("Microphone permission is needed for voice commands");
        } else if (code == REQ_POST_NOTIFICATIONS) {
            // Notification is optional; mic can still run.
            toggleMic();
        }
    }

    @Override
    @SuppressWarnings("deprecation")
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        stopMic();
        if (filePathCallback != null) {
            filePathCallback.onReceiveValue(null);
            filePathCallback = null;
        }
        if (web != null) web.destroy();
        super.onDestroy();
    }
}
