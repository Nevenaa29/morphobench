# Testovi za dodavanje modela kroz dashboard.
# Upload i uklanjanje modela.

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config import settings
from main import app
from services import registry
from tests.helpers import wait_until_finished

HEADERS = {"X-Morphobench-Upload": "1"}

GOOD = '''
from services.base import StemmerPlugin

class Uploaded(StemmerPlugin):
    name = "uploaded_stemmer"
    label = "Otpremljeni stemer"
    version = "1.0"
    def stem_word(self, word):
        return word.lower()[:4]
'''

BAD_CONTRACT = GOOD.replace("uploaded_stemmer", "empty_stems").replace("return word.lower()[:4]", 'return ""')


# pravi klijenta koji izgleda kao da je sa zadatog računara
def local_client(client_host="127.0.0.1", base="http://127.0.0.1"):
    return TestClient(app, base_url=base, client=(client_host, 50000))


# uključuje upload za test
@pytest.fixture(autouse=True)
def upload_on(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "ALLOW_UPLOAD", True)
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploaded")
    yield
    for name in list(registry.available_models()):
        if registry.is_uploaded(name):
            registry.remove_uploaded(name)


# šalje fajl sa modelom na server
def send(client, source=GOOD, filename="uploaded_stemmer.py", headers=HEADERS):
    return client.post("/api/models/upload", json={"filename": filename, "source": source}, headers=headers)


# proverava da se dodat model odmah koristi i može da se ukloni
def test_an_uploaded_model_is_usable_at_once_and_can_be_removed():
    client = local_client()
    response = send(client)
    assert response.status_code == 201, response.text
    assert response.json() == {"models": ["uploaded_stemmer"]}

    row = next(m for m in client.get("/api/models/admin").json()["models"] if m["name"] == "uploaded_stemmer")
    assert row["origin"] == "uploaded" and row["label"] == "Otpremljeni stemer"
    body = client.post("/api/process", json={"text": "Kuća je velika", "model": "uploaded_stemmer", "task": "stem"}).json()
    assert [t["stem"] for t in body["tokens"]] == ["kuća", "je", "veli"]

    experiment = client.post("/api/experiments", json={"name": "upload", "model_name": "uploaded_stemmer", "dataset_name": "sample_sr"}).json()
    assert client.post(f"/api/experiments/{experiment['id']}/run").status_code == 200
    assert wait_until_finished(client, experiment["id"])["status"] == "completed"
    assert client.get(f"/api/experiments/{experiment['id']}/metrics").json()["accuracy"]["overall"] is not None

    path = Path(settings.UPLOAD_DIR) / "uploaded_stemmer.py"
    assert path.exists()
    assert client.delete("/api/models/uploaded_stemmer", headers=HEADERS).status_code == 204
    assert not path.exists()
    assert "uploaded_stemmer" not in client.get("/api/models").json()["models"]
    assert client.get(f"/api/experiments/{experiment['id']}").status_code == 200


# proverava da je upload isključen dok se ne uključi
def test_upload_is_off_unless_switched_on(monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_UPLOAD", False)
    client = local_client()
    assert send(client).status_code == 403
    assert client.get("/api/models/admin").json()["upload_enabled"] is False


# proverava da upload radi samo sa ovog računara
@pytest.mark.parametrize("client_host,base,headers", [
    ("192.168.1.20", "http://127.0.0.1", HEADERS),
    ("127.0.0.1", "http://evil.example", HEADERS),
    ("127.0.0.1", "http://127.0.0.1", {}),
])
def test_only_this_machine_may_upload(client_host, base, headers):
    assert send(local_client(client_host, base), headers=headers).status_code == 403
    assert not (Path(settings.UPLOAD_DIR) / "uploaded_stemmer.py").exists()


# proverava da se loše ime fajla odbija
@pytest.mark.parametrize("filename", ["../evil.py", "Veliko.py", "x.txt", "_hidden.py", "a/b.py"])
def test_a_bad_file_name_is_refused(filename):
    assert send(local_client(), filename=filename).status_code == 422


# proverava da se model koji ne ispunjava ugovor odbija i briše
def test_a_model_that_breaks_the_contract_is_refused_and_its_file_removed():
    response = send(local_client(), BAD_CONTRACT, "empty_stems.py")
    assert response.status_code == 400 and "contract" in response.json()["detail"]
    assert not (Path(settings.UPLOAD_DIR) / "empty_stems.py").exists()


# proverava da se fajl koji se ne učitava odbija
def test_a_file_that_does_not_import_is_refused():
    response = send(local_client(), "def broken(:", "broken.py")
    assert response.status_code == 400 and "SyntaxError" in response.json()["detail"]


# proverava da se imena i fajlovi nikad ne prepisuju
def test_names_and_files_are_never_overwritten():
    client = local_client()
    taken = send(client, GOOD.replace("uploaded_stemmer", "pystemmer"), "clash.py")
    assert taken.status_code == 400 and "already taken" in taken.json()["detail"]
    assert send(client).status_code == 201
    assert send(client).status_code == 409


# proverava da se ugrađeni modeli ne mogu ukloniti
def test_built_in_models_cannot_be_removed():
    client = local_client()
    assert client.delete("/api/models/pystemmer", headers=HEADERS).status_code == 404
    assert "pystemmer" in client.get("/api/models").json()["models"]


# proverava da se šabloni mogu preuzeti
def test_the_templates_can_be_downloaded():
    client = local_client()
    for kind in ("stemmer", "lemmatizer"):
        response = client.get(f"/api/models/templates/{kind}")
        assert response.status_code == 200 and "Plugin" in response.text
    assert client.get("/api/models/templates/nothing").status_code == 404
