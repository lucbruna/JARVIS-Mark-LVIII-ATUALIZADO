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
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.Toast;

import org.json.JSONArray;

import java.io.IOException;
import java.util.Arrays;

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
    private static final int REQ_RECORD_AUDIO = 42;
    private static final int REQ_FILE_CHOOSER = 43;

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
            public void onPageFinished(WebView v, String url) {
                restoreSession(v, url);
            }

            @Override
            @SuppressWarnings("deprecation")
            public void onReceivedSslError(WebView v, final SslErrorHandler handler,
                                           android.net.http.SslError error) {
                // The dashboard generates its own self-signed LAN certificate.
                // Ask once instead of silently trusting or blocking all TLS.
                new AlertDialog.Builder(MainActivity.this)
                        .setTitle("JARVIS certificate")
                        .setMessage("The dashboard uses a self-signed certificate on your "
                                + "local network. Trust it for this connection?\n\n"
                                + error.getPrimaryError())
                        .setPositiveButton("Trust", new DialogInterface.OnClickListener() {
                            public void onClick(DialogInterface d, int w) { handler.proceed(); }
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
                        for (String res : request.getResources()) {
                            if (PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(res)
                                    && checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                                    != PackageManager.PERMISSION_GRANTED) {
                                request.deny();
                                return;
                            }
                        }
                        request.grant(request.getResources());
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
        if (("http".equalsIgnoreCase(u.getScheme()) || "https".equalsIgnoreCase(u.getScheme()))
                && u.getHost() != null && !u.getHost().isEmpty()) {
            String origin = u.getScheme().toLowerCase() + "://" + u.getHost()
                    + (u.getPort() > 0 ? ":" + u.getPort() : "");
            prefs.edit().putString(KEY_URL, origin).apply();
        }
        web.loadUrl(url);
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
                        + "sessionStorage.getItem('jarvis_key')])",
                new ValueCallback<String>() {
                    public void onReceiveValue(String value) {
                        try {
                            JSONArray arr = new JSONArray(unquote(value));
                            String t = arr.isNull(0) ? "" : arr.getString(0);
                            String k = arr.isNull(1) ? "" : arr.getString(1);
                            if (!t.isEmpty()) {
                                prefs.edit().putString(KEY_TOKEN, t)
                                        .putString(KEY_KEY, k).apply();
                            }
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
        // Read the bearer token the dashboard stored in sessionStorage on login;
        // fall back to the remembered session if WebView was recreated.
        web.evaluateJavascript("sessionStorage.getItem('jarvis_token')",
                new ValueCallback<String>() {
                    public void onReceiveValue(String value) {
                        String token = unquote(value);
                        if (token.isEmpty()) {
                            token = prefs.getString(KEY_TOKEN, "");
                        }
                        if (token.isEmpty()) {
                            toast("Pair with JARVIS first (QR code or 8-character key)");
                            return;
                        }
                        startMic(token);
                    }
                });
    }

    private static String unquote(String json) {
        if (json == null || json.equals("null")) return "";
        String s = json.trim();
        if (s.startsWith("\"") && s.endsWith("\"")) s = s.substring(1, s.length() - 1);
        return s.replace("\\\"", "\"").replace("\\\\", "\\");
    }

    private synchronized void startMic(final String token) {
        if (micOn) return;
        String base = prefs.getString(KEY_URL, "");
        if (base.isEmpty()) {
            toast("Enter the JARVIS server address first");
            return;
        }
        String wsUrl = base.replaceFirst("^http://", "ws://")
                .replaceFirst("^https://", "wss://")
                .replaceAll("/+$", "")
                + "/ws/phone-audio?token=" + Uri.encode(token);
        mic = new PhoneMicClient();
        micOn = true;
        runOnUiThread(new Runnable() {
            public void run() { micBtn.setText("⏹ STOP MIC"); }
        });
        micThread = new Thread(new Runnable() {
            public void run() {
                try {
                    mic.connect(wsUrl);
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
