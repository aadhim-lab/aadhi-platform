import XCTest

final class BrowserUITests: XCTestCase {
    /// Taps a text field and waits until it has keyboard focus, so typeText
    /// doesn't race the simulator's keyboard coming up.
    private func focus(_ field: XCUIElement, in app: XCUIApplication, file: StaticString = #filePath, line: UInt = #line) {
        let focused = NSPredicate(format: "hasKeyboardFocus == true")
        for _ in 0..<3 {
            field.tap()
            let wait = XCTNSPredicateExpectation(predicate: focused, object: field)
            if XCTWaiter.wait(for: [wait], timeout: 5) == .completed { return }
        }
        XCTFail("Text field never received keyboard focus", file: file, line: line)
    }

    func testChildModeRejectsExternalAddress() {
        let app = XCUIApplication()
        app.launch()
        let address = app.textFields["Website address"]
        XCTAssertTrue(address.waitForExistence(timeout: 10))
        focus(address, in: app)
        address.typeText("https://example.com/")
        app.buttons["browser-go"].tap()
        let status = app.staticTexts["browser-status"]
        XCTAssertTrue(status.waitForExistence(timeout: 5))
        XCTAssertEqual(status.label, "Child Mode allows aadhi.online only.")
    }

    func testParentPINProtectsAdultMode() {
        let app = XCUIApplication()
        app.launchArguments = ["--smoke-parent-pin"]
        app.launch()
        let setup = app.buttons["Set parent PIN"]
        XCTAssertTrue(setup.waitForExistence(timeout: 10))
        app.buttons["Child Mode"].tap()
        XCTAssertEqual(app.staticTexts["browser-status"].label,
                       "Set a parent PIN before switching to Adult Mode.")
        XCTAssertFalse(app.buttons["Adult Mode"].exists)
        XCTAssertFalse(app.buttons["Switch"].exists)
        setup.tap()
        let setupField = app.secureTextFields["Parent PIN"]
        XCTAssertTrue(setupField.waitForExistence(timeout: 10))
        setupField.tap()
        setupField.typeText("602193")
        app.buttons["submit-parent-pin"].tap()
        let dismissed = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == false"), object: setupField)
        XCTAssertEqual(XCTWaiter.wait(for: [dismissed], timeout: 10), .completed, app.debugDescription)
        let child = app.buttons["Child Mode"]
        XCTAssertTrue(child.waitForExistence(timeout: 5))
        child.tap()
        let field = app.secureTextFields["Parent PIN"]
        XCTAssertTrue(field.waitForExistence(timeout: 5))
        app.buttons["Cancel"].tap()
        XCTAssertTrue(child.exists)
        child.tap()
        field.tap()
        field.typeText("000000")
        app.buttons["submit-parent-pin"].tap()
        XCTAssertTrue(app.staticTexts["Incorrect parent PIN."].waitForExistence(timeout: 10), app.debugDescription)
        app.buttons["Cancel"].tap()
        child.tap()
        XCTAssertTrue(field.waitForExistence(timeout: 10))
        field.tap()
        field.typeText("602193")
        app.buttons["submit-parent-pin"].tap()
        XCTAssertTrue(app.buttons["Adult Mode"].waitForExistence(timeout: 10), app.debugDescription)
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
        app.buttons["AI Assistant"].tap()
        XCTAssertTrue(waitUntilGone(fixture), "Assistant reused the fixture tab")
        app.buttons["Close tab"].tap()
        XCTAssertTrue(fixture.waitForExistence(timeout: 10))
        app.buttons["Bookmarks"].tap()
        app.buttons["Bookmark current page"].tap()
        XCTAssertTrue(app.buttons["https://aadhi.online/"].exists)
        app.buttons["Done"].tap()
        app.buttons["New tab"].tap()
        XCTAssertTrue(waitUntilGone(fixture), "New tab reused the fixture tab")
        app.buttons["Close tab"].tap()
        XCTAssertTrue(fixture.waitForExistence(timeout: 10))
    }

    /// Tab switches are animated, so wait for the old page to leave the hierarchy.
    private func waitUntilGone(_ element: XCUIElement, timeout: TimeInterval = 10) -> Bool {
        let gone = XCTNSPredicateExpectation(predicate: NSPredicate(format: "exists == false"), object: element)
        return XCTWaiter().wait(for: [gone], timeout: timeout) == .completed
    }
}
