import XCTest

final class BrowserUITests: XCTestCase {
    func testBrowserRendersHTML() {
        let app = XCUIApplication()
        app.launchArguments = ["--smoke-fixture"]
        app.launch()
        XCTAssertTrue(app.textFields["Website address"].exists)
        let fixture = app.webViews.staticTexts["Native browser fixture"].firstMatch
        XCTAssertTrue(fixture.waitForExistence(timeout: 20), app.debugDescription)
        XCTAssertTrue(app.buttons["AI workspace"].exists)
        app.buttons["Bookmarks"].tap()
        app.buttons["Bookmark current page"].tap()
        XCTAssertTrue(app.buttons["https://fixture.invalid/"].exists)
        app.buttons["Done"].tap()
        app.buttons["New tab"].tap()
        XCTAssertFalse(fixture.exists)
        app.buttons["Close tab"].tap()
        XCTAssertTrue(fixture.waitForExistence(timeout: 10))
    }
}
