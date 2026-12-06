package io.aadhi.browser;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.os.Bundle;
import android.os.SystemClock;

public class BrowserSmokeTest extends Instrumentation {
    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        start();
    }

    @Override public void onStart() {
        Bundle result = new Bundle();
        try {
            Intent intent = new Intent(getTargetContext(), BrowserActivity.class);
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            BrowserActivity browser = (BrowserActivity) startActivitySync(intent);
            runOnMainSync(() -> {
                browser.navigate("https://example.com/");
                if (browser.page.getUrl() != null) throw new AssertionError("Child Mode allowed an external address");
            });
            runOnMainSync(() -> browser.page.loadDataWithBaseURL(
                "https://aadhi.online/", "<title>AADHI fixture</title><h1>Native browser fixture</h1>",
                "text/html", "UTF-8", null));
            String[] title = new String[1];
            for (int attempt = 0; attempt < 100; attempt++) {
                runOnMainSync(() -> title[0] = browser.page.getTitle());
                if ("AADHI fixture".equals(title[0])) break;
                SystemClock.sleep(100);
            }
            if (!"AADHI fixture".equals(title[0])) throw new AssertionError("WebView did not render fixture");
            runOnMainSync(() -> {
                android.webkit.WebView first = browser.page;
                browser.newTab();
                if (browser.page == first) throw new AssertionError("New tab reused the first WebView");
                browser.closeTab();
                if (browser.page != first || !"AADHI fixture".equals(first.getTitle()))
                    throw new AssertionError("Closing second tab did not restore first page");
            });
            result.putString("stream", "\nAADHI Android smoke passed\n");
            finish(Activity.RESULT_OK, result);
        } catch (Throwable failure) {
            result.putString("stream", "\n" + failure + "\n");
            finish(Activity.RESULT_CANCELED, result);
        }
    }
}
