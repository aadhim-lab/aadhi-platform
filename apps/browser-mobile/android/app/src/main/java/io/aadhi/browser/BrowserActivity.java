package io.aadhi.browser;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.SharedPreferences;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.Set;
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
    private boolean childMode = true;
    private TextView status;
    private LinearLayout pages;
    private final ArrayList<WebView> tabs = new ArrayList<>();
    private static final int TAB_LIMIT = 12;

    static boolean isWebsite(Uri uri) {
        return "https".equalsIgnoreCase(uri.getScheme()) &&
            uri.getHost() != null && !uri.getHost().isEmpty() && uri.getUserInfo() == null;
    }

    private static boolean allowedInChildMode(Uri uri) {
        return isWebsite(uri) && "aadhi.online".equalsIgnoreCase(uri.getHost()) &&
            (uri.getPort() == -1 || uri.getPort() == 443);
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackground(new android.graphics.drawable.GradientDrawable(
                android.graphics.drawable.GradientDrawable.Orientation.TL_BR,
                new int[]{Color.rgb(20, 27, 67), Color.rgb(56, 36, 95)}));
        LinearLayout urlBar = new LinearLayout(this);
        address = new EditText(this);
        address.setSingleLine(true);
        address.setHint("Search or enter an address");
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
        addButton(tabTools, "Bookmarks", this::showBookmarks);
        root.addView(tabTools);
        Button mode = new Button(this);
        mode.setText("Child Mode");
        mode.setOnClickListener(view -> new AlertDialog.Builder(this)
            .setTitle(childMode ? "Switch to Adult Mode?" : "Switch to Child Mode?")
            .setMessage("Switching modes closes all tabs.")
            .setNegativeButton("Cancel", null)
            .setPositiveButton("Switch", (dialog, choice) -> {
                pages.removeAllViews();
                for (WebView tab : tabs) tab.destroy();
                tabs.clear();
                childMode = !childMode;
                mode.setText(childMode ? "Child Mode" : "Adult Mode");
                newTab();
            }).show());
        root.addView(mode);
        status = new TextView(this);
        status.setText("Search or enter an HTTPS address");
        root.addView(status);

        pages = new LinearLayout(this);
        root.addView(pages, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
        if (state != null && state.getBoolean("childMode")) {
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
        final boolean restricted = childMode;
        WebView page = new WebView(this);
        page.getSettings().setJavaScriptEnabled(true);
        page.getSettings().setDomStorageEnabled(true);
        page.getSettings().setAllowFileAccess(false);
        page.getSettings().setAllowContentAccess(false);
        page.getSettings().setMixedContentMode(android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        page.setWebChromeClient(new WebChromeClient());
        page.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (restricted) return !allowedInChildMode(request.getUrl());
                return request.isForMainFrame() && !isWebsite(request.getUrl());
            }
            @Override public android.webkit.WebResourceResponse shouldInterceptRequest(
                    WebView view, WebResourceRequest request) {
                if (!restricted || allowedInChildMode(request.getUrl())) return null;
                return new android.webkit.WebResourceResponse("text/plain", "UTF-8",
                    new java.io.ByteArrayInputStream(new byte[0]));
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

    private void showBookmarks() {
        SharedPreferences settings = getSharedPreferences("browser", MODE_PRIVATE);
        Set<String> saved = new HashSet<>(settings.getStringSet("bookmarks", Collections.emptySet()));
        String[] urls = saved.stream().filter(url -> isWebsite(Uri.parse(url))).sorted().toArray(String[]::new);
        String current = page.getUrl();
        boolean canSave = current != null && isWebsite(Uri.parse(current)) && !saved.contains(current);
        AlertDialog.Builder dialog = new AlertDialog.Builder(this).setTitle("Bookmarks")
            .setNegativeButton("Done", null);
        if (urls.length == 0) dialog.setMessage("No saved pages.");
        else dialog.setItems(urls, (list, index) -> new AlertDialog.Builder(this)
            .setTitle(urls[index])
            .setPositiveButton("Open", (actions, button) -> navigate(urls[index]))
            .setNeutralButton("Remove", (actions, button) -> {
                saved.remove(urls[index]);
                settings.edit().putStringSet("bookmarks", saved).apply();
                status.setText("Bookmark removed.");
            }).setNegativeButton("Cancel", null).show());
        if (canSave) dialog.setPositiveButton("Bookmark current page", (list, button) -> {
            saved.add(current);
            settings.edit().putStringSet("bookmarks", saved).apply();
            status.setText("Bookmark saved.");
        });
        dialog.show();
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

    void navigate(String input) {
        String value = input.trim();
        if (value.isEmpty()) {
            status.setText("Enter an address or search terms.");
            return;
        }
        boolean explicitAddress = value.contains("://");
        boolean looksLikeAddress = explicitAddress || value.matches("^[^\\s]+[:./].*") ||
            value.equalsIgnoreCase("localhost");
        Uri uri = looksLikeAddress
            ? Uri.parse(explicitAddress ? value : "https://" + value)
            : Uri.parse("https://duckduckgo.com/").buildUpon().appendQueryParameter("q", value).build();
        if (!isWebsite(uri) || (looksLikeAddress && value.matches(".*\\s.*"))) {
            status.setText("Enter a valid HTTPS address.");
            return;
        }
        if (childMode && !allowedInChildMode(uri)) {
            status.setText("Child Mode allows aadhi.online only.");
            return;
        }
        status.setText("");
        page.loadUrl(uri.toString());
        ((android.view.inputmethod.InputMethodManager) getSystemService(INPUT_METHOD_SERVICE))
            .hideSoftInputFromWindow(address.getWindowToken(), 0);
        address.clearFocus();
    }

    @Override protected void onSaveInstanceState(Bundle state) {
        state.putBoolean("childMode", childMode);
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
