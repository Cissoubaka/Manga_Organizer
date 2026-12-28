"""About tab: project link and credits"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_every_dependency_is_credited(app):
    import credits
    with open(os.path.join(ROOT, 'requirements.txt'), encoding='utf-8') as f:
        required = {re.split(r'[=<>~!\[; ]', line.strip())[0].lower()
                    for line in f if line.strip() and not line.startswith('#')}
    with app.test_request_context():
        libraries = credits.libraries()
    assert {item['package'].lower() for item in libraries if item['package']} == required
    assert all(item['version'] for item in libraries if item['package'])
    with open(os.path.join(ROOT, 'static', 'vendor', 'chart.min.js'), encoding='utf-8') as f:
        assert f"Chart.js v{credits.BUNDLED_VERSIONS['Chart.js']}" in f.read(200)
    assert all(item['license'] and item['role'] and item['url'].startswith('https://') for item in libraries)


def test_about_tab(admin):
    page = admin.get('/settings').get_data(as_text=True)
    assert 'id="tab-about"' in page
    assert 'href="https://github.com/Cissoubaka/Manga_Organizer"' in page
    assert 'Flask-Limiter' in page and 'mangabaka.org/about/data-license' in page
