package io.aadhi.browser;

import android.app.Activity;
import android.app.AlertDialog;
import java.util.ArrayList;
import android.graphics.Color;
import android.os.Bundle;
import android.net.Uri;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

public class BrowserActivity extends Activity {
    private static final String WORKSPACE = "https://aadhi.online/";
    WebView page;
    private EditText address;
    private TextView status;
    private LinearLayout pages;
    private final ArrayList<WebView> tabs = new ArrayList<>();
    private static final int TAB_LIMIT = 12;

    static boolean isWebsite(Uri uri) {
        return "https".equalsIgnoreCase(uri.getScheme()) &&
            uri.getHost() != null && !uri.getHost().isEmpty() && uri.getUserInfo() == null;
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(16, 26, 51));
        LinearLayout urlBar = new LinearLayout(this);
        address = new EditText(this);
        address.setSingleLine(true);
        address.setHint("Website address");
        address.setContentDescription("Website address");
        address.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        address.setImeOptions(EditorInfo.IME_ACTION_GO);
        address.setOnEditorActionListener((view, action, event) -> {
            if (action != EditorInfo.IME_ACTION_GO) return false;
            navigate(address.getText().toString());
            return true;
        });
        urlBar.addView(address, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        addButton(urlBar, "Go", () -> navigate(address.getText().toString()));
        root.addView(urlBar);
        LinearLayout tools = new LinearLayout(this);
        addButton(tools, "Back", () -> { if (page.canGoBack()) page.goBack(); });
        addButton(tools, "Forward", () -> { if (page.canGoForward()) page.goForward(); });
        addButton(tools, "Reload", () -> page.reload());
        addButton(tools, "AI workspace", () -> navigate(WORKSPACE));
        root.addView(tools);
        LinearLayout tabTools = new LinearLayout(this);
        addButton(tabTools, "Tabs", this::showTabs);
        addButton(tabTools, "New tab", this::newTab);
        addButton(tabTools, "Close tab", this::closeTab);
        root.addView(tabTools);
        status = new TextView(this);
        status.setText("Enter an HTTPS address");
        root.addView(status);

        pages = new LinearLayout(this);
        root.addView(pages, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
        if (state != null) {
            int count = Math.min(TAB_LIMIT, state.getInt("tabCount"));
            for (int index = 0; index < count; index++) {
                WebView restored = createTab();
                Bundle tabState = state.getBundle("tab" + index);
                if (tabState != null) restored.restoreState(tabState);
                tabs.add(restored);
            }
        }
        if (tabs.isEmpty()) newTab();
        else selectTab(tabs.get(Math.max(0, Math.min(state.getInt("selectedTab"), tabs.size() - 1))));
    }

    void newTab() {
        if (tabs.size() >= TAB_LIMIT) {
            status.setText("Close a tab before opening another.");
            return;
        }
        WebView tab = createTab();
        tabs.add(tab);
        selectTab(tab);
    }

    private WebView createTab() {
        WebView page = new WebView(this);
        page.getSettings().setJavaScriptEnabled(true);
        page.getSettings().setDomStorageEnabled(true);
        page.getSettings().setAllowFileAccess(false);
        page.getSettings().setAllowContentAccess(false);
        page.getSettings().setMixedContentMode(android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        page.setWebChromeClient(new WebChromeClient());
        page.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return request.isForMainFrame() && !isWebsite(request.getUrl());
            }
            @Override public void onPageFinished(WebView view, String url) {
                if (view == BrowserActivity.this.page && isWebsite(Uri.parse(url))) address.setText(url);
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (view == BrowserActivity.this.page && request.isForMainFrame()) status.setText("Could not load the page.");
            }
        });
        return page;
    }

    private void selectTab(WebView tab) {
        pages.removeAllViews();
        page = tab;
        pages.addView(tab, new LinearLayout.LayoutParams(-1, -1));
        String url = tab.getUrl();
        address.setText(url != null && isWebsite(Uri.parse(url)) ? url : "");
        status.setText("Tab " + (tabs.indexOf(tab) + 1) + " of " + tabs.size());
    }

    private void showTabs() {
        String[] labels = new String[tabs.size()];
        for (int index = 0; index < labels.length; index++) {
            String title = tabs.get(index).getTitle();
            labels[index] = (index + 1) + " · " + (title == null || title.isEmpty() ? "New tab" : title);
        }
        new AlertDialog.Builder(this).setTitle("Open tabs")
            .setSingleChoiceItems(labels, tabs.indexOf(page), (dialog, index) -> {
                selectTab(tabs.get(index));
                dialog.dismiss();
            }).setNegativeButton("Done", null).show();
    }

    void closeTab() {
        WebView closed = page;
        int index = tabs.indexOf(closed);
        tabs.remove(index);
        pages.removeView(closed);
        closed.destroy();
        if (tabs.isEmpty()) newTab();
        else selectTab(tabs.get(Math.min(index, tabs.size() - 1)));
    }

    private void addButton(LinearLayout row, String label, Runnable action) {
        Button button = new Button(this);
        button.setText(label);
        button.setOnClickListener(view -> action.run());
        row.addView(button);
    }

    private void navigate(String input) {
        String value = input.trim();
        Uri uri = Uri.parse(value.contains("://") ? value : "https://" + value);
        if (!isWebsite(uri)) {
            status.setText("Enter a valid HTTPS address.");
            return;
        }
        status.setText("");
        page.loadUrl(uri.toString());
        ((android.view.inputmethod.InputMethodManager) getSystemService(INPUT_METHOD_SERVICE))
            .hideSoftInputFromWindow(address.getWindowToken(), 0);
        address.clearFocus();
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        state.putInt("tabCount", tabs.size());
        state.putInt("selectedTab", tabs.indexOf(page));
        for (int index = 0; index < tabs.size(); index++) {
            Bundle tabState = new Bundle();
            tabs.get(index).saveState(tabState);
            state.putBundle("tab" + index, tabState);
        }
        super.onSaveInstanceState(state);
    }

    @Override protected void onDestroy() {
        pages.removeAllViews();
        for (WebView tab : tabs) tab.destroy();
        tabs.clear();
        super.onDestroy();
    }
}
