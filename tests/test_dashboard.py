import os
import pytest
import subprocess
import time
import socket
from playwright.sync_api import sync_playwright

# Path constants
GAS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "../gas"))

def get_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('', 0))
        return s.getsockname()[1]

@pytest.fixture(scope="module")
def local_server():
    port = get_free_port()
    # Start a simple HTTP server in the gas directory
    server = subprocess.Popen(
        ["python3", "-m", "http.server", str(port)],
        cwd=GAS_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )
    time.sleep(1)  # Wait for server to start
    yield f"http://localhost:{port}/dev_test.html"
    server.terminate()

@pytest.fixture(scope="module")
def browser_context():
    with sync_playwright() as p:
        # Use existing chromium from .playwright-browsers if env is set
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        yield context
        browser.close()

def test_dashboard_loads(browser_context, local_server):
    page = browser_context.new_page()
    page.goto(local_server)
    
    # Wait for table to load (from mock data)
    page.wait_for_selector("#expected-body tr", timeout=5000)
    
    # Check title
    assert "J1 xG Dashboard" in page.locator("h1").inner_text()

def test_numeric_sorting(browser_context, local_server):
    page = browser_context.new_page()
    page.goto(local_server)
    page.wait_for_selector("#expected-body tr")
    
    # Champion probability column index 8
    champion_header = page.locator("#expected-head th").nth(8)
    
    # Click to sort Descending
    champion_header.click() # Asc
    champion_header.click() # Desc
    
    # Verify order: 100.0% -> 9.0% -> 0.1%
    vals = page.locator("#expected-body tr td:nth-child(9)").all_inner_texts()
    clean_vals = [float(v.replace("%", "")) for v in vals]
    assert clean_vals == [100.0, 9.0, 0.1]

def test_bilingual_content(browser_context, local_server):
    page = browser_context.new_page()
    page.goto(local_server)
    page.wait_for_selector("#status-bar")
    
    status_bar = page.locator("#status-bar").inner_text()
    assert "Last Updated / 更新日" in status_bar
    
    h2_texts = page.locator("h2").all_inner_texts()
    assert any("Season Summary (Actual & xG) / シーズンサマリー" in t for t in h2_texts)

def test_emoji_removal(browser_context, local_server):
    page = browser_context.new_page()
    page.goto(local_server)
    page.wait_for_selector("#dashboard-content")
    
    content = page.content()
    # Check a few specific ones that were there before
    emojis = ["📅", "🎯", "📊", "📌", "📖", "📋", "🔬", "📈", "📉", "🛡️"]
    for emoji in emojis:
        assert emoji not in content, f"Found emoji: {emoji}"
