from app import create_app


def test_homepage_returns_success():
    app = create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "ጥበበኛው" in response.get_data(as_text=True)
    assert b"Start research" in response.data
    assert b'id="research-form"' not in response.data


def test_workspace_returns_research_form():
    app = create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        response = client.get("/workspace")

    assert response.status_code == 200
    assert b'id="research-form"' in response.data
    assert b"Supporting evidence" in response.data


def test_investigate_rejects_non_medical_questions():
    app = create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        response = client.post(
            "/api/investigate",
            json={"research_idea": "How do transformer attention mechanisms improve code generation?"},
        )

    assert response.status_code == 422
    assert response.get_json()["code"] == "NON_MEDICAL_HYPOTHESIS"


def test_investigate_accepts_medical_hypotheses(monkeypatch):
    import app.routes as routes

    monkeypatch.setattr(
        routes,
        "investigate",
        lambda idea, config: {"verdict": "Insufficient evidence", "research_idea": idea},
    )
    app = create_app()
    app.config.update(TESTING=True)

    with app.test_client() as client:
        response = client.post(
            "/api/investigate",
            json={"research_idea": "Among adults with type 2 diabetes, does regular physical activity improve glycemic control?"},
        )

    assert response.status_code == 200
    assert response.get_json()["research_idea"].startswith("Among adults")
