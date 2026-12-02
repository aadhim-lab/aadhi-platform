import XCTest

final class BrowserUITests: XCTestCase {
    func testBrowserRendersHTML() {
        let app = XCUIApplication()
        app.launchArguments = ["--smoke-fixture"]
        app.launch()
        XCTAssertTrue(app.textFields["Website address"].exists)
        let title = app.staticTexts["browser-status"]
        expectation(for: NSPredicate(format: "label == %@", "AADHI fixture"), evaluatedWith: title)
        waitForExpectations(timeout: 15)
        XCTAssertTrue(app.buttons["AI workspace"].exists)
    }
}
