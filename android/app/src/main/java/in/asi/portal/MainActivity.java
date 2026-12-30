package in.asi.portal;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.Menu;
import android.view.MenuItem;
import android.webkit.*;
import android.widget.EditText;
import android.widget.LinearLayout;

/** Opens the portal running on your PC or server and lets it pick files. */
public class MainActivity extends Activity {
    private WebView web;
    private ValueCallback<Uri[]> picking;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        setContentView(web);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.setWebViewClient(new WebViewClient() {
            @Override public void onReceivedHttpAuthRequest(WebView v, HttpAuthHandler h, String host, String realm) {
                EditText pass = new EditText(MainActivity.this);
                pass.setInputType(0x81);
                new AlertDialog.Builder(MainActivity.this).setTitle("Password").setView(pass)
                    .setPositiveButton("OK", (d, w) -> h.proceed("asi", pass.getText().toString()))
                    .setNegativeButton("Cancel", (d, w) -> h.cancel()).setCancelable(false).show();
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> result, FileChooserParams p) {
                if (picking != null) picking.onReceiveValue(null);
                picking = result;
                startActivityForResult(new Intent(Intent.ACTION_GET_CONTENT).setType("*/*")
                        .addCategory(Intent.CATEGORY_OPENABLE), 1);
                return true;
            }
        });
        String url = getPreferences(MODE_PRIVATE).getString("url", "");
        if (url.isEmpty()) ask(); else web.loadUrl(url);
    }

    private void ask() {
        EditText box = new EditText(this);
        box.setHint("http://192.168.1.5:8766");
        box.setText(getPreferences(MODE_PRIVATE).getString("url", ""));
        new AlertDialog.Builder(this).setTitle("Portal address").setView(box).setPositiveButton("Open", (d, w) -> {
            String url = box.getText().toString().trim();
            if (!url.startsWith("http")) url = "http://" + url;
            getPreferences(MODE_PRIVATE).edit().putString("url", url).apply();
            web.loadUrl(url);
        }).show();
    }

    @Override public boolean onCreateOptionsMenu(Menu m) { m.add("Change address"); return true; }
    @Override public boolean onOptionsItemSelected(MenuItem i) { ask(); return true; }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        if (code != 1 || picking == null) return;
        picking.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
        picking = null;
    }

    @Override public void onBackPressed() { if (web.canGoBack()) web.goBack(); else super.onBackPressed(); }
}
