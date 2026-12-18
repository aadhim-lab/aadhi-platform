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
    private static final String ASSISTANT = WORKSPACE + "app?open-assistant=1";
    WebView page;
    private EditText address;
    private boolean childMode = true;
    private TextView status;
    private LinearLayout pages;
    private final ArrayList<WebView> tabs = new ArrayList<>();
    private static final int TAB_LIMIT = 12;
    private AiAssistant ai;

    static boolean isWebsite(Uri uri) {
        return "https".equalsIgnoreCase(uri.getScheme()) &&
            uri.getHost() != null && !uri.getHost().isEmpty() && uri.getUserInfo() == null;
    }

    private static boolean allowedInChildMode(Uri uri) {
        return isWebsite(uri) && "aadhi.online".equalsIgnoreCase(uri.getHost()) &&
            (uri.getPort() == -1 || uri.getPort() == 443);
    }

    // Chrome-style colours (Aadhi dark).
    private static final int FRAME = Color.rgb(11, 15, 31);
    private static final int TOOLBAR = Color.rgb(27, 33, 64);
    private static final int OMNIBOX = Color.rgb(15, 20, 40);
    private static final int TEXT = Color.rgb(232, 235, 255);
    private static final int MUTED = Color.rgb(154, 163, 207);
    private static final int BRAND = Color.rgb(124, 108, 255);
    private TextView tabCount;
    private TextView siteIcon;
    private android.widget.ProgressBar progress;

    private int dp(float value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private android.graphics.drawable.GradientDrawable rounded(int fill, float radius, int stroke) {
        android.graphics.drawable.GradientDrawable shape = new android.graphics.drawable.GradientDrawable();
        shape.setColor(fill);
        shape.setCornerRadius(dp(radius));
        if (stroke != 0) shape.setStroke(dp(1.5f), stroke);
        return shape;
    }

    private android.graphics.drawable.Drawable ripple(android.graphics.drawable.Drawable content) {
        android.graphics.drawable.GradientDrawable mask = rounded(Color.WHITE, 24, 0);
        return new android.graphics.drawable.RippleDrawable(
            android.content.res.ColorStateList.valueOf(Color.argb(50, 255, 255, 255)), content, mask);
    }

    /** A round, borderless toolbar button like Chrome's. */
    private TextView toolButton(String glyph, String description, Runnable action) {
        TextView button = new TextView(this);
        button.setText(glyph);
        button.setTextColor(MUTED);
        button.setTextSize(20);
        button.setGravity(android.view.Gravity.CENTER);
        button.setContentDescription(description);
        button.setBackground(ripple(null));
        button.setClickable(true);
        button.setOnClickListener(view -> action.run());
        return button;
    }

    /** A pill-shaped chip used for modes and AI shortcuts. */
    private Button chip(String label, int fill, int stroke) {
        Button button = new Button(this, null, 0, android.R.style.Widget_Material_Button_Borderless);
        button.setText(label);
        button.setAllCaps(false);
        button.setTextColor(TEXT);
        button.setTextSize(13);
        button.setMinHeight(0);
        button.setMinimumHeight(0);
        button.setMinWidth(0);
        button.setMinimumWidth(0);
        button.setPadding(dp(14), dp(6), dp(14), dp(6));
        button.setBackground(ripple(rounded(fill, 18, stroke)));
        return button;
    }

    private void say(String message) {
        status.setText(message);
        status.setVisibility(message == null || message.isEmpty() ? android.view.View.GONE : android.view.View.VISIBLE);
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ai = new AiAssistant(this);
        getWindow().setStatusBarColor(TOOLBAR);
        getWindow().setNavigationBarColor(FRAME);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(FRAME);

        // Toolbar: home, omnibox (site icon, address, AI), tab switcher, menu.
        LinearLayout urlBar = new LinearLayout(this);
        urlBar.setGravity(android.view.Gravity.CENTER_VERTICAL);
        urlBar.setBackgroundColor(TOOLBAR);
        urlBar.setPadding(dp(4), dp(6), dp(4), dp(6));
        urlBar.addView(toolButton("\u2302", "Home", () -> navigate(WORKSPACE)), new LinearLayout.LayoutParams(dp(44), dp(44)));
        LinearLayout omnibox = new LinearLayout(this);
        omnibox.setGravity(android.view.Gravity.CENTER_VERTICAL);
        omnibox.setBackground(rounded(OMNIBOX, 22, 0));
        omnibox.setPadding(dp(12), 0, dp(4), 0);
        siteIcon = new TextView(this);
        siteIcon.setText("\u2315");
        siteIcon.setTextColor(MUTED);
        siteIcon.setTextSize(15);
        omnibox.addView(siteIcon);
        address = new EditText(this);
        address.setSingleLine(true);
        address.setHint("Search or enter an address");
        address.setHintTextColor(MUTED);
        address.setTextColor(TEXT);
        address.setTextSize(15);
        address.setBackground(null);
        address.setPadding(dp(8), 0, dp(4), 0);
        address.setSelectAllOnFocus(true);
        address.setContentDescription("Website address");
        address.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        address.setImeOptions(EditorInfo.IME_ACTION_GO);
        address.setOnEditorActionListener((view, action, event) -> {
            if (action != EditorInfo.IME_ACTION_GO) return false;
            navigate(address.getText().toString());
            return true;
        });
        omnibox.addView(address, new LinearLayout.LayoutParams(0, dp(44), 1));
        TextView askAi = toolButton("\u2726", "Ask AI about this page", () -> ai.open(page));
        askAi.setTextColor(Color.rgb(167, 139, 250));
        askAi.setTextSize(18);
        omnibox.addView(askAi, new LinearLayout.LayoutParams(dp(38), dp(38)));
        LinearLayout.LayoutParams omniParams = new LinearLayout.LayoutParams(0, dp(44), 1);
        omniParams.setMargins(dp(2), 0, dp(6), 0);
        urlBar.addView(omnibox, omniParams);
        tabCount = toolButton("1", "Tabs", this::showTabs);
        tabCount.setTextSize(12);
        tabCount.setTypeface(android.graphics.Typeface.DEFAULT_BOLD);
        tabCount.setTextColor(TEXT);
        tabCount.setBackground(ripple(rounded(Color.TRANSPARENT, 5, TEXT)));
        LinearLayout.LayoutParams countParams = new LinearLayout.LayoutParams(dp(24), dp(24));
        countParams.setMargins(dp(8), 0, dp(8), 0);
        urlBar.addView(tabCount, countParams);
        TextView menuButton = toolButton("\u22EE", "More options", null);
        menuButton.setOnClickListener(this::showMenu);
        urlBar.addView(menuButton, new LinearLayout.LayoutParams(dp(40), dp(44)));
        root.addView(urlBar);

        progress = new android.widget.ProgressBar(this, null, 0, android.R.style.Widget_Material_ProgressBar_Horizontal);
        progress.setMax(100);
        progress.setProgressTintList(android.content.res.ColorStateList.valueOf(BRAND));
        progress.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(TOOLBAR));
        progress.setVisibility(android.view.View.INVISIBLE);
        root.addView(progress, new LinearLayout.LayoutParams(-1, dp(3)));

        // Chips: browsing mode, parent PIN and the Aadhi assistant.
        android.widget.HorizontalScrollView chipScroll = new android.widget.HorizontalScrollView(this);
        chipScroll.setHorizontalScrollBarEnabled(false);
        chipScroll.setBackgroundColor(TOOLBAR);
        LinearLayout modeTools = new LinearLayout(this);
        modeTools.setPadding(dp(8), 0, dp(8), dp(8));
        Button mode = chip("Child Mode", Color.argb(40, 34, 197, 94), Color.rgb(34, 197, 94));
        Button setupPin = chip("Set parent PIN", Color.TRANSPARENT, Color.rgb(45, 56, 100));
        setupPin.setVisibility(pinRecord() == null ? android.view.View.VISIBLE : android.view.View.GONE);
        setupPin.setOnClickListener(view -> promptPin(true, () -> setupPin.setVisibility(android.view.View.GONE)));
        mode.setOnClickListener(view -> {
            if (childMode) {
                if (pinRecord() == null) {
                    say("Set a parent PIN before switching to Adult Mode.");
                } else {
                    promptPin(false, () -> switchMode(mode));
                }
                return;
            }
            new AlertDialog.Builder(this)
                .setTitle("Switch to Child Mode?")
                .setMessage("Switching modes closes all tabs.")
                .setNegativeButton("Cancel", null)
                .setPositiveButton("Switch", (dialog, choice) -> switchMode(mode)).show();
        });
        Button assistant = chip("\u2726 Assistant", Color.argb(56, 124, 108, 255), BRAND);
        assistant.setContentDescription("AI Assistant");
        assistant.setOnClickListener(view -> openAssistant());
        Button workspace = chip("AI workspace", Color.TRANSPARENT, Color.rgb(45, 56, 100));
        workspace.setOnClickListener(view -> navigate(WORKSPACE));
        LinearLayout.LayoutParams chipParams = new LinearLayout.LayoutParams(-2, dp(34));
        chipParams.setMargins(0, 0, dp(8), 0);
        modeTools.addView(mode, chipParams);
        modeTools.addView(setupPin, chipParams);
        modeTools.addView(assistant, chipParams);
        modeTools.addView(workspace, chipParams);
        chipScroll.addView(modeTools);
        root.addView(chipScroll);
        status = new TextView(this);
        status.setTextColor(TEXT);
        status.setTextSize(13);
        status.setBackgroundColor(Color.rgb(45, 33, 80));
        status.setPadding(dp(14), dp(8), dp(14), dp(8));
        say("");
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

    private long pinRetryAfter;

    private String pinRecord() {
        return getSharedPreferences("parent-controls", MODE_PRIVATE).getString("pin", null);
    }

    private byte[] derivePin(String pin, byte[] salt) throws java.security.GeneralSecurityException {
        javax.crypto.spec.PBEKeySpec spec = new javax.crypto.spec.PBEKeySpec(pin.toCharArray(), salt, 120_000, 256);
        try {
            return javax.crypto.SecretKeyFactory.getInstance("PBKDF2WithHmacSHA256").generateSecret(spec).getEncoded();
        } finally {
            spec.clearPassword();
        }
    }

    private void promptPin(boolean setup, Runnable success) {
        EditText pin = new EditText(this);
        pin.setHint("6 to 12 digits");
        pin.setInputType(android.text.InputType.TYPE_CLASS_NUMBER | android.text.InputType.TYPE_NUMBER_VARIATION_PASSWORD);
        pin.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(12)});
        AlertDialog dialog = new AlertDialog.Builder(this)
            .setTitle(setup ? "Set parent PIN" : "Unlock Adult Mode")
            .setView(pin).setNegativeButton("Cancel", null)
            .setPositiveButton(setup ? "Save PIN" : "Unlock", null).create();
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
            String value = pin.getText().toString();
            if (!value.matches("[0-9]{6,12}")) { pin.setError("Use 6 to 12 digits."); return; }
            if (android.os.SystemClock.elapsedRealtime() < pinRetryAfter) {
                pin.setError("Wait briefly before trying again.");
                return;
            }
            try {
                String record = pinRecord();
                if (setup) {
                    if (record != null) { pin.setError("A PIN is already set."); return; }
                    byte[] salt = new byte[16];
                    new java.security.SecureRandom().nextBytes(salt);
                    String saved = android.util.Base64.encodeToString(salt, android.util.Base64.NO_WRAP) + ":" +
                        android.util.Base64.encodeToString(derivePin(value, salt), android.util.Base64.NO_WRAP);
                    if (!getSharedPreferences("parent-controls", MODE_PRIVATE).edit().putString("pin", saved).commit())
                        throw new IllegalStateException("PIN could not be saved");
                } else {
                    String[] parts = record.split(":", -1);
                    if (parts.length != 2) throw new IllegalStateException("Invalid PIN record");
                    byte[] salt = android.util.Base64.decode(parts[0], android.util.Base64.NO_WRAP);
                    byte[] expected = android.util.Base64.decode(parts[1], android.util.Base64.NO_WRAP);
                    if (!java.security.MessageDigest.isEqual(derivePin(value, salt), expected)) {
                        pinRetryAfter = android.os.SystemClock.elapsedRealtime() + 2000;
                        pin.setError("Incorrect parent PIN.");
                        return;
                    }
                }
                dialog.dismiss();
                success.run();
            } catch (java.security.GeneralSecurityException | RuntimeException error) {
                pin.setError("Parent PIN is unavailable.");
            }
        });
    }

    private void switchMode(Button mode) {
        pages.removeAllViews();
        for (WebView tab : tabs) tab.destroy();
        tabs.clear();
        childMode = !childMode;
        mode.setText(childMode ? "Child Mode" : "Adult Mode");
        mode.setBackground(ripple(childMode ? rounded(Color.argb(40, 34, 197, 94), 18, Color.rgb(34, 197, 94))
            : rounded(Color.argb(40, 245, 158, 11), 18, Color.rgb(245, 158, 11))));
        newTab();
    }

    private void openAssistant() {
        WebView previous = page;
        newTab();
        if (page == previous) return;
        address.setText(ASSISTANT);
        navigate(ASSISTANT);
    }

    void newTab() {
        if (tabs.size() >= TAB_LIMIT) {
            say("Close a tab before opening another.");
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
        page.setWebChromeClient(new WebChromeClient() {
            @Override public void onProgressChanged(WebView view, int value) {
                if (view != BrowserActivity.this.page) return;
                progress.setProgress(value);
                progress.setVisibility(value < 100 ? android.view.View.VISIBLE : android.view.View.INVISIBLE);
            }
        });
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
                if (view == BrowserActivity.this.page) updateChrome();
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (view == BrowserActivity.this.page && request.isForMainFrame()) say("Could not load the page.");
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
        say("");
        updateChrome();
    }

    private void updateChrome() {
        if (tabCount != null) tabCount.setText(String.valueOf(Math.max(1, tabs.size())));
        String url = page == null ? null : page.getUrl();
        boolean site = url != null && isWebsite(Uri.parse(url));
        if (siteIcon != null) siteIcon.setText(site ? "\uD83D\uDD12" : "\u2315");
    }

    private void showMenu(android.view.View anchor) {
        android.widget.PopupMenu menu = new android.widget.PopupMenu(this, anchor);
        android.view.Menu items = menu.getMenu();
        items.add(0, 1, 0, "New tab");
        items.add(0, 2, 1, "Back").setEnabled(page.canGoBack());
        items.add(0, 3, 2, "Forward").setEnabled(page.canGoForward());
        items.add(0, 4, 3, "Reload");
        items.add(0, 5, 4, "Tabs (" + tabs.size() + ")");
        items.add(0, 6, 5, "Bookmarks");
        items.add(0, 7, 6, "Ask Aadhi AI about this page");
        items.add(0, 8, 7, "Close tab");
        menu.setOnMenuItemClickListener(item -> {
            switch (item.getItemId()) {
                case 1: newTab(); break;
                case 2: if (page.canGoBack()) page.goBack(); break;
                case 3: if (page.canGoForward()) page.goForward(); break;
                case 4: page.reload(); break;
                case 5: showTabs(); break;
                case 6: showBookmarks(); break;
                case 7: ai.open(page); break;
                case 8: closeTab(); break;
                default: return false;
            }
            return true;
        });
        menu.show();
    }

    @Override public void onBackPressed() {
        if (page != null && page.canGoBack()) page.goBack();
        else super.onBackPressed();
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
                say("Bookmark removed.");
            }).setNegativeButton("Cancel", null).show());
        if (canSave) dialog.setPositiveButton("Bookmark current page", (list, button) -> {
            saved.add(current);
            settings.edit().putStringSet("bookmarks", saved).apply();
            say("Bookmark saved.");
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

    void navigate(String input) {
        String value = input.trim();
        if (value.isEmpty()) {
            say("Enter an address or search terms.");
            return;
        }
        boolean explicitAddress = value.contains("://");
        boolean looksLikeAddress = explicitAddress || value.matches("^[^\\s]+[:./].*") ||
            value.equalsIgnoreCase("localhost");
        Uri uri = looksLikeAddress
            ? Uri.parse(explicitAddress ? value : "https://" + value)
            : Uri.parse("https://duckduckgo.com/").buildUpon().appendQueryParameter("q", value).build();
        if (!isWebsite(uri) || (looksLikeAddress && value.matches(".*\\s.*"))) {
            say("Enter a valid HTTPS address.");
            return;
        }
        if (childMode && !allowedInChildMode(uri)) {
            say("Child Mode allows aadhi.online only.");
            return;
        }
        say("");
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
