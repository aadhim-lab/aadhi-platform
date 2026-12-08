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

    func testParentPINProtectsAdultMode() {
        let app = XCUIApplication()
        app.launch()
        let setup = app.buttons["Set parent PIN"]
        if setup.exists {
            setup.tap()
            let field = app.secureTextFields["Parent PIN"]
            XCTAssertTrue(field.waitForExistence(timeout: 5))
            field.tap()
            field.typeText("602193")
            app.buttons["Save PIN"].tap()
        }
        let child = app.buttons["Child Mode"]
        XCTAssertTrue(child.waitForExistence(timeout: 5))
        child.tap()
        let field = app.secureTextFields["Parent PIN"]
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        app.buttons["Cancel"].tap()
        XCTAssertTrue(child.exists)
        child.tap()
        field.tap()
        field.typeText("602193")
        app.buttons["Unlock"].tap()
        XCTAssertTrue(app.buttons["Adult Mode"].waitForExistence(timeout: 5))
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
