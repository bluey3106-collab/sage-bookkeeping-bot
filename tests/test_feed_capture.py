from bot import feed_capture


class FakeFrame:
    url = "https://x/frame"
    def content(self): return "<p>frame</p>"


class FakePage:
    url = "https://app.example/banking/feed"
    main_frame = object()
    frames = [main_frame, FakeFrame()]
    def screenshot(self, path, full_page): open(path, "wb").write(b"png")
    def content(self): return "<html>feed</html>"
    def title(self): return "Bank feed"
    def inner_text(self, sel): return "WORLDPAY 0212 WORLDPAY  482.00"


def test_slug():
    assert feed_capture.slug("9771 feed / to process!") == "9771-feed-to-process"
    assert feed_capture.slug("") == "page"


def test_save_capture(tmp_path):
    saved = feed_capture.save_capture(FakePage(), tmp_path, "9771 feed")
    assert saved["screenshot"].exists() and saved["frames"] == 1
    assert "WORLDPAY 0212" in saved["text"].read_text()
    assert list(tmp_path.glob("*.frame1.html"))
