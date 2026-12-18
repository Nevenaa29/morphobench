# Test za proveru da li server radi.

from fastapi.testclient import TestClient

from main import app

client = TestClient(app)


# proverava da server odgovara na proveru zdravlja
def test_health_check():
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
