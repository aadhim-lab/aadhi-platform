import XCTest

final class BrowserUITests: XCTestCase {
    func testChildModeRejectsExternalAddress() {
        let app = XCUIApplication()
        app.launch()
        let address = app.textFields["Website address"]
        XCTAssertTrue(address.waitForExistence(timeout: 10))
        address.tap()
        address.typeText("https://example.com/")
        app.buttons["browser-go"].tap()
        let status = app.staticTexts["browser-status"]
        XCTAssertTrue(status.waitForExistence(timeout: 5))
        XCTAssertEqual(status.label, "Child Mode allows aadhi.online only.")
    }

    func testBrowserRendersHTML() {
        let app = XCUIApplication()
        app.launchArguments = ["--smoke-fixture"]
        app.launch()
        XCTAssertTrue(app.textFields["Website address"].exists)
        XCTAssertTrue(app.buttons["Child Mode"].exists)
        let fixture = app.webViews.staticTexts["Native browser fixture"].firstMatch
        XCTAssertTrue(fixture.waitForExistence(timeout: 20), app.debugDescription)
        XCTAssertTrue(app.buttons["AI workspace"].exists)
        app.buttons["Bookmarks"].tap()
        app.buttons["Bookmark current page"].tap()
        XCTAssertTrue(app.buttons["https://aadhi.online/"].exists)
        app.buttons["Done"].tap()
        app.buttons["New tab"].tap()
        XCTAssertFalse(fixture.exists)
        app.buttons["Close tab"].tap()
        XCTAssertTrue(fixture.waitForExistence(timeout: 10))
    }
}
