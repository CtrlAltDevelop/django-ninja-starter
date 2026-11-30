from django.test import Client


def test_landing_page_renders_three_scene(settings) -> None:
    settings.ALLOWED_HOSTS = ["testserver"]
    response = Client().get("/")
    assert response.status_code == 200
    body = response.content.decode()
    assert "<h1" in body
    assert 'id="faq"' in body
    assert "vendor/three/three.module.min.js" in body
    assert "cdn.jsdelivr.net" not in body
