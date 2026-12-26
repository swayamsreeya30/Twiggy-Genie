from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)


def create_test_token():
    response = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "Bengaluru",
            "budget": 500
        }
    )
    assert response.status_code == 200
    return response.json()["token"]


def test_create_eval_token():
    response = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "Bengaluru",
            "budget": 500
        }
    )

    assert response.status_code == 200
    assert "token" in response.json()


def test_restaurants_require_authentication():
    response = client.get("/api/restaurants")
    assert response.status_code in (401, 403)


def test_search_restaurants_with_valid_token():
    token = create_test_token()

    response = client.get(
        "/api/restaurants",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    assert isinstance(response.json(), dict)
    assert "count" in response.json()
    assert "restaurants" in response.json()
    assert isinstance(response.json()["restaurants"], list)

def test_get_menu_with_valid_token():
    token = create_test_token()

    response = client.get(
        "/api/restaurants/R001/menu",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    assert "dishes" in response.json()


def test_add_item_to_cart():
    token = create_test_token()

    response = client.post(
        "/api/cart/add",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "dish_id": "D0001",
            "quantity": 1
        }
    )

    assert response.status_code == 200
    assert response.json()["message"] == "Item added successfully"

def test_preview_order():
    token = create_test_token()
    headers = {"Authorization": f"Bearer {token}"}

    add_response = client.post(
        "/api/cart/add",
        headers=headers,
        json={"dish_id": "D0001", "quantity": 1}
    )
    assert add_response.status_code == 200

    preview_response = client.post(
        "/api/orders/preview",
        headers=headers,
        json={}
    )

    assert preview_response.status_code == 200
    assert "confirmation_id" in preview_response.json()
    assert preview_response.json()["requires_user_confirmation"] is True


def test_invalid_token_rejected():
    response = client.get(
        "/api/restaurants",
        headers={"Authorization": "Bearer invalid_token"}
    )

    assert response.status_code == 401

def test_place_track_and_cancel_order():
    token = create_test_token()
    headers = {"Authorization": f"Bearer {token}"}

    # Add item to cart
    add_response = client.post(
        "/api/cart/add",
        headers=headers,
        json={"dish_id": "D0001", "quantity": 1}
    )
    assert add_response.status_code == 200

    # Preview order
    preview_response = client.post(
        "/api/orders/preview",
        headers=headers,
        json={}
    )
    assert preview_response.status_code == 200

    confirmation_id = preview_response.json()["confirmation_id"]

    # Place order
    place_response = client.post(
        "/api/orders/place",
        headers=headers,
        params={"confirmation_id": confirmation_id}
    )
    assert place_response.status_code == 200

    order_id = place_response.json()["order_id"]
    assert place_response.json()["status"] == "PLACED"

    # Track order
    track_response = client.get(
        f"/api/orders/{order_id}/track",
        headers=headers
    )
    assert track_response.status_code == 200
    assert track_response.json()["status"] == "PLACED"

    # Cancel order
    cancel_response = client.post(
        f"/api/orders/{order_id}/cancel",
        headers=headers
    )
    assert cancel_response.status_code == 200
    assert cancel_response.json()["status"] == "CANCELLED"