
import json
import secrets

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import (
    User, Restaurant, Dish, Cart, CartItem,
    FoodOrder, OrderItem, OrderConfirmation
)
from backend.dependencies import get_current_user
from backend.services.food_filters import is_dish_safe

router = APIRouter(prefix="/api", tags=["Cart and Orders"])


class AddCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class PreviewRequest(BaseModel):
    confirm_over_2000: bool = False


def get_active_cart(db, user):
    cart = db.query(Cart).filter(
        Cart.user_id == user.id,
        Cart.status == "active"
    ).first()

    if not cart:
        cart = Cart(user_id=user.id, status="active")
        db.add(cart)
        db.commit()
        db.refresh(cart)

    return cart


def get_cart_details(db, cart):
    items = db.query(CartItem).filter(
        CartItem.cart_id == cart.id
    ).all()

    result = []
    total = 0

    for item in items:
        dish = db.query(Dish).filter(
            Dish.id == item.dish_id
        ).first()

        if not dish:
            continue

        subtotal = dish.price * item.quantity
        total += subtotal

        result.append({
            "dish_id": dish.id,
            "name": dish.name,
            "quantity": item.quantity,
            "price": dish.price,
            "subtotal": subtotal
        })

    return result, total


def cart_snapshot(items, total):
    return json.dumps({
        "items": sorted(
            [
                {
                    "dish_id": item["dish_id"],
                    "quantity": item["quantity"],
                    "price": item["price"]
                }
                for item in items
            ],
            key=lambda x: x["dish_id"]
        ),
        "total": total
    }, sort_keys=True)


@router.post("/cart/add")
def add_to_cart(
    request: AddCartRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    dish = db.query(Dish).filter(
        Dish.id == request.dish_id
    ).first()

    if not dish:
        raise HTTPException(404, "Dish not found")

    restaurant = db.query(Restaurant).filter(
        Restaurant.id == dish.restaurant_id
    ).first()

    if not restaurant or not restaurant.is_open:
        raise HTTPException(400, "Restaurant is closed")

    if restaurant.city != user.city:
        raise HTTPException(400, "Restaurant is outside your city")

    if not is_dish_safe(dish, user):
        raise HTTPException(
            400,
            "Dish violates your dietary or allergen restrictions"
        )

    if dish.price * request.quantity > user.budget:
        raise HTTPException(
            400,
            "Dish quantity exceeds your budget"
        )

    cart = get_active_cart(db, user)

    existing_items = db.query(CartItem).filter(
        CartItem.cart_id == cart.id
    ).all()

    # A cart can contain dishes from one restaurant only.
    for existing in existing_items:
        old_dish = db.query(Dish).filter(
            Dish.id == existing.dish_id
        ).first()

        if old_dish and old_dish.restaurant_id != dish.restaurant_id:
            raise HTTPException(
                400,
                "Please order from one restaurant per cart"
            )

    item = db.query(CartItem).filter(
        CartItem.cart_id == cart.id,
        CartItem.dish_id == dish.id
    ).first()

    if item:
        item.quantity += request.quantity
    else:
        db.add(CartItem(
            cart_id=cart.id,
            dish_id=dish.id,
            quantity=request.quantity
        ))

    db.commit()

    items, total = get_cart_details(db, cart)

    if total > user.budget:
        db.rollback()
        raise HTTPException(
            400,
            "Cart total exceeds your default budget"
        )

    return {
        "message": "Item added successfully",
        "cart_id": cart.id,
        "items": items,
        "total": total
    }


@router.get("/cart")
def view_cart(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    cart = get_active_cart(db, user)
    items, total = get_cart_details(db, cart)

    return {
        "cart_id": cart.id,
        "items": items,
        "total": total,
        "currency": "INR"
    }


@router.post("/orders/preview")
def preview_order(
    request: PreviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    cart = get_active_cart(db, user)
    items, total = get_cart_details(db, cart)

    if not items:
        raise HTTPException(400, "Your cart is empty")

    if total > user.budget:
        raise HTTPException(400, "Cart exceeds your budget")

    if total > 2000:
        raise HTTPException(
            status_code=400,
            detail="Order total exceeds the maximum allowed limit of Rs. 2000."
        )

    # Revalidate every dish before preview.
    for item in items:
        dish = db.query(Dish).filter(
            Dish.id == item["dish_id"]
        ).first()

        restaurant = db.query(Restaurant).filter(
            Restaurant.id == dish.restaurant_id
        ).first()

        if not is_dish_safe(dish, user):
            raise HTTPException(400, "Cart contains an unsafe dish")

        if not restaurant or not restaurant.is_open:
            raise HTTPException(400, "A restaurant is closed")

    confirmation_id = secrets.token_urlsafe(32)

    confirmation = OrderConfirmation(
        confirmation_id=confirmation_id,
        user_id=user.id,
        cart_id=cart.id,
        cart_snapshot=cart_snapshot(items, total),
        expires_at=datetime.utcnow() + timedelta(minutes=5),
        used=False
    )

    db.add(confirmation)
    db.commit()

    return {
        "message": "Order preview created. Awaiting user confirmation.",
        "confirmation_id": confirmation_id,
        "items": items,
        "total": total,
        "currency": "INR",
        "expires_in_seconds": 300,
        "requires_user_confirmation": True
    }


@router.post("/orders/place")
def place_order(
    confirmation_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    confirmation = db.query(OrderConfirmation).filter(
        OrderConfirmation.confirmation_id == confirmation_id,
        OrderConfirmation.user_id == user.id
    ).first()

    if not confirmation:
        raise HTTPException(400, "Invalid confirmation ID")

    if confirmation.used:
        raise HTTPException(400, "Confirmation already used")

    if datetime.utcnow() > confirmation.expires_at:
        raise HTTPException(400, "Confirmation has expired")

    cart = db.query(Cart).filter(
        Cart.id == confirmation.cart_id,
        Cart.user_id == user.id,
        Cart.status == "active"
    ).first()

    if not cart:
        raise HTTPException(400, "Active cart not found")

    items, total = get_cart_details(db, cart)

    if not items:
        raise HTTPException(400, "Cart is empty")

    if total > user.budget:
        raise HTTPException(400, "Cart exceeds budget")

    if total > 2000:
        raise HTTPException(400, "Additional high-value confirmation required")

    if cart_snapshot(items, total) != confirmation.cart_snapshot:
        raise HTTPException(
            400,
            "Cart changed after preview. Please preview again."
        )

    # Revalidate menu and restaurant state.
    for item in items:
        dish = db.query(Dish).filter(
            Dish.id == item["dish_id"]
        ).first()

        restaurant = db.query(Restaurant).filter(
            Restaurant.id == dish.restaurant_id
        ).first()

        if not is_dish_safe(dish, user):
            raise HTTPException(400, "Dietary restriction violation")

        if not restaurant or not restaurant.is_open:
            raise HTTPException(400, "Restaurant is closed")

    order = FoodOrder(
        user_id=user.id,
        cart_id=cart.id,
        status="PLACED",
        total_amount=total
    )

    db.add(order)
    db.flush()

    for item in items:
        db.add(OrderItem(
            order_id=order.id,
            dish_id=item["dish_id"],
            dish_name=item["name"],
            quantity=item["quantity"],
            price=item["price"]
        ))

    confirmation.used = True
    cart.status = "checked_out"

    db.commit()
    db.refresh(order)

    return {
        "message": "Order placed successfully",
        "order_id": order.id,
        "status": order.status,
        "total": order.total_amount
    }


@router.get("/orders/{order_id}/track")
def track_order(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    order = db.query(FoodOrder).filter(
        FoodOrder.id == order_id,
        FoodOrder.user_id == user.id
    ).first()

    if not order:
        raise HTTPException(404, "Order not found")

    return {
        "order_id": order.id,
        "status": order.status,
        "total": order.total_amount
    }

@router.post("/orders/{order_id}/cancel")
def cancel_order(
    order_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user)
):
    order = db.query(FoodOrder).filter(
        FoodOrder.id == order_id,
        FoodOrder.user_id == user.id
    ).first()

    if not order:
        raise HTTPException(404, "Order not found")

    if order.status in ("OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"):
        raise HTTPException(
            400,
            "This order can no longer be cancelled"
        )

    order.status = "CANCELLED"
    db.commit()

    return {
        "message": "Order cancelled successfully",
        "order_id": order.id,
        "status": order.status
    }
