import socket
import threading

from fastapi.testclient import TestClient

from bonnetje.web import create_app


def client(svc):
    return TestClient(create_app(svc))


def test_document_crud(svc):
    c = client(svc)
    doc = c.post("/api/documents", json={"name": "Receipt", "blocks": [{"type": "text", "text": "hi"}]}).json()
    assert doc["id"] and doc["blocks"][0]["bold"] is False
    assert [d["name"] for d in c.get("/api/documents").json()] == ["Receipt"]
    doc["name"] = "Renamed"
    assert c.put(f"/api/documents/{doc['id']}", json=doc).json()["name"] == "Renamed"
    assert c.get(f"/api/documents/{doc['id']}").json()["name"] == "Renamed"
    assert c.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert c.get(f"/api/documents/{doc['id']}").status_code == 404


def test_preview_and_block_errors(svc):
    c = client(svc)
    r = c.post("/api/preview", json={"blocks": [{"type": "qr", "data": "hello"}]})
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"
    r = c.post("/api/preview", json={"blocks": [{"type": "text"}, {"type": "barcode", "data": "", "symbology": "ean8"}]})
    assert r.status_code == 422 and r.json()["block"] == 1


def test_settings_roundtrip_and_validation(svc):
    c = client(svc)
    s = c.get("/api/settings").json()["settings"]
    s["printer"]["host"] = "10.0.0.7"
    assert c.put("/api/settings", json=s).json()["settings"]["printer"]["host"] == "10.0.0.7"
    assert (svc.home / "config.toml").read_text().count("10.0.0.7") == 1
    s["printer"]["encoding"] = "nope"
    assert c.put("/api/settings", json=s).status_code == 422


def test_print_over_tcp(svc):
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    received = bytearray()

    def serve():  # first connection is the reachability check, second the job
        for _ in range(2):
            conn, _ = server.accept()
            with conn:
                while chunk := conn.recv(65536):
                    received.extend(chunk)

    t = threading.Thread(target=serve, daemon=True)
    t.start()
    s = svc.settings
    s.printer.host, s.printer.port = "127.0.0.1", server.getsockname()[1]
    svc.update_settings(s)

    c = client(svc)
    assert c.post("/api/printer/check").status_code == 200
    r = c.post("/api/print", json={"blocks": [{"type": "text", "text": "Ёлка"}]})
    assert r.status_code == 200
    t.join(timeout=5)
    server.close()
    assert received.startswith(b"\x1b\x40\x1c\x2e\x1b\x74\x11") and "Ёлка".encode("cp866") in received


def test_unreachable_printer_is_502(svc):
    s = svc.settings
    s.printer.host, s.printer.port, s.printer.timeout = "127.0.0.1", 1, 1
    svc.update_settings(s)
    r = client(svc).post("/api/print", json={"blocks": []})
    assert r.status_code == 502 and "127.0.0.1:1" in r.json()["detail"]
