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
        browserChrome = new LinearLayout(this);
        browserChrome.setOrientation(LinearLayout.VERTICAL);

        // Toolbar: home, omnibox (site icon, address, AI), tab switcher, menu.
        LinearLayout urlBar = new LinearLayout(this);
        urlBar.setGravity(android.view.Gravity.CENTER_VERTICAL);
        urlBar.setBackgroundColor(TOOLBAR);
        urlBar.setPadding(dp(4), dp(6), dp(4), dp(6));
        urlBar.addView(toolButton("\u2302", "Home", this::goHome), new LinearLayout.LayoutParams(dp(44), dp(44)));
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
        browserChrome.addView(urlBar);

        progress = new android.widget.ProgressBar(this, null, 0, android.R.style.Widget_Material_ProgressBar_Horizontal);
        progress.setMax(100);
        progress.setProgressTintList(android.content.res.ColorStateList.valueOf(BRAND));
        progress.setProgressBackgroundTintList(android.content.res.ColorStateList.valueOf(TOOLBAR));
        progress.setVisibility(android.view.View.INVISIBLE);
        browserChrome.addView(progress, new LinearLayout.LayoutParams(-1, dp(3)));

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
        browserChrome.addView(chipScroll);
        root.addView(browserChrome);
        status = new TextView(this);
        status.setTextColor(TEXT);
        status.setTextSize(13);
        status.setBackgroundColor(Color.rgb(45, 33, 80));
        status.setPadding(dp(14), dp(8), dp(14), dp(8));
        say("");
        root.addView(status);

        content = new android.widget.FrameLayout(this);
        pages = new LinearLayout(this);
        content.addView(pages, new android.widget.FrameLayout.LayoutParams(-1, -1));
        newTabPage = buildNewTabPage();
        content.addView(newTabPage, new android.widget.FrameLayout.LayoutParams(-1, -1));
        root.addView(content, new LinearLayout.LayoutParams(-1, 0, 1));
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

    // ---------- Chrome-style New Tab page with the Aadhi workspace shortcuts ----------
    private static final String[][] SHORTCUTS = {
        {"\u2726", "Chat", WORKSPACE + "app?open-assistant=1"},
        {"\u25C7", "Agents", WORKSPACE + "actions"},
        {"\u2611", "Tasks", WORKSPACE + "tasks"},
        {"\u2713", "Approvals", WORKSPACE + "control-tower"},
        {"\u2302", "Dashboard", WORKSPACE + "app"},
        {"\u25CE", "Aadhi.io", "https://aadhi.io/"},
        {"\u2605", "Bookmarks", null},
        {"\u25F7", "Activity", WORKSPACE + "runs"},
    };
    private LinearLayout browserChrome;
    private android.widget.FrameLayout content;
    private android.view.View newTabPage;
    private android.webkit.ValueCallback<Uri[]> pendingUpload;
    private static final int UPLOAD_REQUEST = 41;

    private android.view.View buildNewTabPage() {
        android.widget.ScrollView scroll = new android.widget.ScrollView(this);
        scroll.setBackgroundColor(FRAME);
        scroll.setFillViewport(true);
        LinearLayout column = new LinearLayout(this);
        column.setOrientation(LinearLayout.VERTICAL);
        column.setGravity(android.view.Gravity.CENTER_HORIZONTAL);
        column.setPadding(dp(20), dp(48), dp(20), dp(24));
        android.widget.ImageView mark = new android.widget.ImageView(this);
        mark.setImageResource(R.drawable.aadhi_mark);
        mark.setContentDescription("Aadhi");
        column.addView(mark, new LinearLayout.LayoutParams(dp(88), dp(88)));
        TextView name = new TextView(this);
        name.setText("Aadhi");
        name.setTextColor(TEXT);
        name.setTextSize(26);
        name.setTypeface(android.graphics.Typeface.create("sans-serif-medium", android.graphics.Typeface.NORMAL));
        name.setGravity(android.view.Gravity.CENTER);
        name.setPadding(0, dp(6), 0, dp(22));
        column.addView(name);
        TextView search = new TextView(this);
        search.setText("\u2315   Search or type web address");
        search.setTextColor(MUTED);
        search.setTextSize(15);
        search.setGravity(android.view.Gravity.CENTER_VERTICAL);
        search.setPadding(dp(18), 0, dp(18), 0);
        search.setBackground(ripple(rounded(TOOLBAR, 26, 0)));
        search.setClickable(true);
        search.setOnClickListener(view -> {
            address.requestFocus();
            ((android.view.inputmethod.InputMethodManager) getSystemService(INPUT_METHOD_SERVICE))
                .showSoftInput(address, android.view.inputmethod.InputMethodManager.SHOW_IMPLICIT);
        });
        column.addView(search, new LinearLayout.LayoutParams(-1, dp(52)));
        android.widget.GridLayout grid = new android.widget.GridLayout(this);
        grid.setColumnCount(4);
        grid.setPadding(0, dp(28), 0, 0);
        for (String[] shortcut : SHORTCUTS) {
            LinearLayout tile = new LinearLayout(this);
            tile.setOrientation(LinearLayout.VERTICAL);
            tile.setGravity(android.view.Gravity.CENTER_HORIZONTAL);
            tile.setPadding(0, dp(8), 0, dp(8));
            tile.setClickable(true);
            tile.setBackground(ripple(null));
            tile.setContentDescription(shortcut[1]);
            TextView icon = new TextView(this);
            icon.setText(shortcut[0]);
            icon.setTextSize(20);
            icon.setTextColor(Color.rgb(196, 181, 253));
            icon.setGravity(android.view.Gravity.CENTER);
            icon.setBackground(rounded(TOOLBAR, 26, 0));
            tile.addView(icon, new LinearLayout.LayoutParams(dp(52), dp(52)));
            TextView label = new TextView(this);
            label.setText(shortcut[1]);
            label.setTextColor(TEXT);
            label.setTextSize(12);
            label.setGravity(android.view.Gravity.CENTER);
            label.setPadding(0, dp(6), 0, 0);
            tile.addView(label);
            tile.setOnClickListener(view -> {
                if (shortcut[2] == null) showBookmarks();
                else navigate(shortcut[2]);
            });
            android.widget.GridLayout.LayoutParams cell = new android.widget.GridLayout.LayoutParams(
                android.widget.GridLayout.spec(android.widget.GridLayout.UNDEFINED, 1f),
                android.widget.GridLayout.spec(android.widget.GridLayout.UNDEFINED, 1f));
            cell.width = 0;
            grid.addView(tile, cell);
        }
        column.addView(grid, new LinearLayout.LayoutParams(-1, -2));
        scroll.addView(column);
        return scroll;
    }

    /** Home opens the New Tab page, like Chrome. */
    private void goHome() {
        page.loadUrl("about:blank");
        address.setText("");
        say("");
        if (newTabPage != null) newTabPage.setVisibility(android.view.View.VISIBLE);
    }

    /** Shows the New Tab page while the current tab has not loaded anything. */
    private void updateNewTabPage() {
        if (newTabPage == null || page == null) return;
        String url = page.getUrl();
        boolean blank = (url == null || url.isEmpty() || url.equals("about:blank"))
            && !"Blocked by Safe Browsing".equals(page.getTitle());
        newTabPage.setVisibility(blank ? android.view.View.VISIBLE : android.view.View.GONE);
    }

    private boolean chooseFiles(android.webkit.ValueCallback<Uri[]> callback, WebChromeClient.FileChooserParams params) {
        if (pendingUpload != null) pendingUpload.onReceiveValue(null);
        pendingUpload = callback;
        try {
            android.content.Intent intent = params.createIntent();
            intent.putExtra(android.content.Intent.EXTRA_ALLOW_MULTIPLE, params.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE);
            startActivityForResult(intent, UPLOAD_REQUEST);
            return true;
        } catch (RuntimeException error) {
            pendingUpload = null;
            say("No app is available to pick files.");
            return false;
        }
    }

    @Override protected void onActivityResult(int request, int result, android.content.Intent data) {
        if (request == UPLOAD_REQUEST && pendingUpload != null) {
            pendingUpload.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(result, data));
            pendingUpload = null;
            return;
        }
        super.onActivityResult(request, result, data);
    }

    // ---------- Safe Browsing for the open web (Adult Mode) ----------
    private static final java.util.regex.Pattern ADULT_WORDS = java.util.regex.Pattern.compile("(porn|porno|xxx|sex|nsfw|hentai|camgirl|nudes|fetish)");
    private static final String[] ADULT_HOSTS = {"pornhub.com", "xvideos.com", "xnxx.com", "xhamster.com", "redtube.com", "youporn.com", "onlyfans.com", "chaturbate.com", "stripchat.com", "spankbang.com", "brazzers.com", "livejasmin.com", "rule34.xxx", "e-hentai.org", "nhentai.net"};

    static boolean isAdult(Uri uri) {
        String host = uri.getHost() == null ? "" : uri.getHost().toLowerCase(java.util.Locale.ROOT);
        for (String blocked : ADULT_HOSTS) if (host.equals(blocked) || host.endsWith("." + blocked)) return true;
        if (host.endsWith(".xxx") || host.endsWith(".porn") || host.endsWith(".sex") || host.endsWith(".adult")) return true;
        return ADULT_WORDS.matcher(host).find();
    }

    /** Forces strict safe search on the common search engines. */
    static Uri safeSearch(Uri uri) {
        String host = uri.getHost() == null ? "" : uri.getHost().toLowerCase(java.util.Locale.ROOT);
        String key = null, value = null;
        if (host.endsWith("duckduckgo.com")) { key = "kp"; value = "1"; }
        else if (host.matches("(www\\.)?google\\.[a-z.]+") && uri.getPath() != null && uri.getPath().startsWith("/search")) { key = "safe"; value = "active"; }
        else if (host.endsWith("bing.com") && uri.getPath() != null && uri.getPath().startsWith("/search")) { key = "adlt"; value = "strict"; }
        if (key == null || value.equals(uri.getQueryParameter(key))) return null;
        Uri.Builder builder = uri.buildUpon().clearQuery();
        for (String name : uri.getQueryParameterNames()) if (!name.equals(key)) for (String v : uri.getQueryParameters(name)) builder.appendQueryParameter(name, v);
        return builder.appendQueryParameter(key, value).build();
    }

    private boolean explicitAllowed() {
        return getSharedPreferences("browser", MODE_PRIVATE).getBoolean("explicit", false);
    }

    private void blockedPage(WebView view, Uri uri) {
        String host = android.text.TextUtils.htmlEncode(uri.getHost() == null ? "" : uri.getHost());
        view.loadDataWithBaseURL(null, "<html><head><title>Blocked by Safe Browsing</title></head><body style='background:#0b0f1f;color:#e8ebff;font-family:sans-serif;padding:48px 24px;text-align:center'>" +
            "<div style='font-size:46px'>\uD83D\uDEE1\uFE0F</div><h2>Blocked by Safe Browsing</h2><p style='color:#9aa3cf'>" + host +
            " is blocked because it may contain adult content.</p><p style='color:#6b739e;font-size:13px'>Adults can change this in the menu: Safe Browsing.</p></body></html>",
            "text/html", "UTF-8", null);
        if (newTabPage != null && view == page) newTabPage.setVisibility(android.view.View.GONE);
        say("Blocked by Safe Browsing.");
    }

    private void toggleSafeBrowsing() {
        SharedPreferences prefs = getSharedPreferences("browser", MODE_PRIVATE);
        if (explicitAllowed()) {
            prefs.edit().putBoolean("explicit", false).apply();
            say("Safe Browsing is on. Adult content is blocked.");
            return;
        }
        if (childMode) { say("Switch to Adult Mode with the parent PIN first."); return; }
        java.util.Calendar today = java.util.Calendar.getInstance();
        new android.app.DatePickerDialog(this, (picker, year, month, day) -> {
            java.util.Calendar adult = java.util.Calendar.getInstance();
            adult.set(year + 18, month, day, 0, 0, 0);
            if (adult.after(today)) { say("Explicit mode is only for people aged 18 or over."); return; }
            new AlertDialog.Builder(this).setTitle("Turn off Safe Browsing?")
                .setMessage("Adult websites will no longer be blocked in Adult Mode. Confirm that you are 18 or over and want to see explicit content.")
                .setNegativeButton("Keep it on", null)
                .setPositiveButton("I am 18+, turn off", (dialog, choice) -> {
                    prefs.edit().putBoolean("explicit", true).apply();
                    say("Explicit mode is on for Adult Mode. Turn Safe Browsing back on from the menu.");
                }).show();
        }, today.get(java.util.Calendar.YEAR) - 25, 0, 1).show();
        say("Enter your date of birth to turn off Safe Browsing.");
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
            @Override public boolean onShowFileChooser(WebView view, android.webkit.ValueCallback<Uri[]> callback, FileChooserParams params) {
                return chooseFiles(callback, params);
            }
        });
        page.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (restricted) return !allowedInChildMode(request.getUrl());
                if (!request.isForMainFrame()) return false;
                Uri uri = request.getUrl();
                if (!isWebsite(uri)) return true;
                if (!explicitAllowed()) {
                    if (isAdult(uri)) { blockedPage(view, uri); return true; }
                    Uri safe = safeSearch(uri);
                    if (safe != null) { view.loadUrl(safe.toString()); return true; }
                }
                return false;
            }
            @Override public android.webkit.WebResourceResponse shouldInterceptRequest(
                    WebView view, WebResourceRequest request) {
                boolean blocked = restricted ? !allowedInChildMode(request.getUrl())
                    : !explicitAllowed() && isAdult(request.getUrl());
                if (!blocked) return null;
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
        updateNewTabPage();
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
        items.add(0, 9, 8, explicitAllowed() ? "Safe Browsing: off (turn on)" : "Safe Browsing: on");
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
                case 9: toggleSafeBrowsing(); break;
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

    /** Chrome-style tab switcher: a grid of tab cards with close buttons. */
    private void showTabs() {
        android.app.Dialog dialog = new android.app.Dialog(this, android.R.style.Theme_Material_NoActionBar);
        LinearLayout sheet = new LinearLayout(this);
        sheet.setOrientation(LinearLayout.VERTICAL);
        sheet.setBackgroundColor(FRAME);
        LinearLayout header = new LinearLayout(this);
        header.setGravity(android.view.Gravity.CENTER_VERTICAL);
        header.setBackgroundColor(TOOLBAR);
        header.setPadding(dp(8), 0, dp(8), 0);
        header.addView(toolButton("+", "New tab", () -> { dialog.dismiss(); newTab(); }), new LinearLayout.LayoutParams(dp(48), dp(52)));
        TextView count = new TextView(this);
        count.setText(tabs.size() == 1 ? "1 tab" : tabs.size() + " tabs");
        count.setTextColor(TEXT);
        count.setTextSize(16);
        count.setGravity(android.view.Gravity.CENTER);
        header.addView(count, new LinearLayout.LayoutParams(0, dp(52), 1));
        TextView done = toolButton("Done", "Done", dialog::dismiss);
        done.setTextSize(15);
        done.setTextColor(Color.rgb(196, 181, 253));
        header.addView(done, new LinearLayout.LayoutParams(dp(72), dp(52)));
        sheet.addView(header);
        android.widget.ScrollView scroll = new android.widget.ScrollView(this);
        android.widget.GridLayout grid = new android.widget.GridLayout(this);
        grid.setColumnCount(2);
        grid.setPadding(dp(8), dp(8), dp(8), dp(8));
        for (WebView tab : new ArrayList<>(tabs)) {
            LinearLayout card = new LinearLayout(this);
            card.setOrientation(LinearLayout.VERTICAL);
            card.setPadding(dp(12), dp(10), dp(6), dp(12));
            card.setBackground(ripple(rounded(TOOLBAR, 16, tab == page ? BRAND : 0)));
            card.setClickable(true);
            LinearLayout top = new LinearLayout(this);
            top.setGravity(android.view.Gravity.CENTER_VERTICAL);
            String title = tab.getTitle();
            String url = tab.getUrl();
            boolean blank = url == null || url.equals("about:blank");
            TextView label = new TextView(this);
            label.setText(blank || title == null || title.isEmpty() ? "New tab" : title);
            label.setTextColor(TEXT);
            label.setTextSize(14);
            label.setSingleLine(true);
            label.setEllipsize(android.text.TextUtils.TruncateAt.END);
            top.addView(label, new LinearLayout.LayoutParams(0, -2, 1));
            TextView close = toolButton("\u2715", "Close " + label.getText(), () -> {
                selectTab(tab);
                closeTab();
                dialog.dismiss();
                if (tabs.size() > 1) showTabs();
            });
            close.setTextSize(14);
            top.addView(close, new LinearLayout.LayoutParams(dp(32), dp(32)));
            card.addView(top);
            TextView host = new TextView(this);
            Uri parsed = blank ? null : Uri.parse(url);
            host.setText(parsed == null ? "Aadhi" : parsed.getHost() == null ? "" : parsed.getHost());
            host.setTextColor(MUTED);
            host.setTextSize(12);
            host.setSingleLine(true);
            host.setPadding(0, dp(2), 0, dp(10));
            card.addView(host);
            android.view.View preview = new android.view.View(this);
            preview.setBackground(rounded(blank ? FRAME : OMNIBOX, 10, 0));
            card.addView(preview, new LinearLayout.LayoutParams(-1, dp(120)));
            card.setOnClickListener(view -> { selectTab(tab); dialog.dismiss(); });
            android.widget.GridLayout.LayoutParams cell = new android.widget.GridLayout.LayoutParams(
                android.widget.GridLayout.spec(android.widget.GridLayout.UNDEFINED),
                android.widget.GridLayout.spec(android.widget.GridLayout.UNDEFINED, 1f));
            cell.width = 0;
            cell.setMargins(dp(6), dp(6), dp(6), dp(6));
            grid.addView(card, cell);
        }
        scroll.addView(grid);
        sheet.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));
        dialog.setContentView(sheet);
        dialog.getWindow().setStatusBarColor(TOOLBAR);
        dialog.show();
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
            : Uri.parse("https://duckduckgo.com/").buildUpon().appendQueryParameter("q", value)
                .appendQueryParameter("kp", explicitAllowed() ? "-2" : "1").build();
        if (!isWebsite(uri) || (looksLikeAddress && value.matches(".*\\s.*"))) {
            say("Enter a valid HTTPS address.");
            return;
        }
        if (childMode && !allowedInChildMode(uri)) {
            say("Child Mode allows aadhi.online only.");
            return;
        }
        if (!childMode && !explicitAllowed()) {
            if (isAdult(uri)) { blockedPage(page, uri); return; }
            Uri safe = safeSearch(uri);
            if (safe != null) uri = safe;
        }
        say("");
        if (newTabPage != null) newTabPage.setVisibility(android.view.View.GONE);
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
