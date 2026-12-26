
from fastapi import HTTPException
from mcp.server.mcpserver import MCPServer, Context

from backend.database import SessionLocal
from backend.models import User
from backend import commerce, orders


server = MCPServer(
    name="Twiggy Genie",
    title="Twiggy Genie Food Ordering",
    description="MCP server for restaurant discovery and food ordering."
)


def get_authenticated_user(ctx: Context, db):
    """Validate the bearer token and identify the current user."""

    headers = ctx.headers or {}
    authorization = (
        headers.get("authorization")
        or headers.get("Authorization")
    )

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail="Bearer token is required."
        )

    token = authorization.split(" ", 1)[1].strip()

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Invalid bearer token."
        )

    user = db.query(User).filter(User.token == token).first()

    if not user:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired bearer token."
        )

    return user


def execute_for_user(ctx: Context, operation):
    """Open a database session, authenticate the user, and execute an operation."""

    db = SessionLocal()

    try:
        user = get_authenticated_user(ctx, db)
        return operation(db, user)

    except HTTPException as exc:
        db.rollback()
        return {
            "error": exc.detail,
            "status_code": exc.status_code
        }

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()


@server.tool()
def search_restaurants(
    ctx: Context,
    cuisine: str | None = None,
    veg: bool | None = None,
    max_price: float | None = None,
    min_rating: float | None = None,
    max_eta: int | None = None
) -> dict:
    """Search open restaurants in the authenticated user's city.

    Filters results using dietary restrictions, allergens, budget,
    cuisine, rating, vegetarian preference, and delivery ETA.
    """

    return execute_for_user(
        ctx,
        lambda db, user: commerce.search_restaurants(
            cuisine=cuisine,
            veg=veg,
            max_price=max_price,
            min_rating=min_rating,
            max_eta=max_eta,
            db=db,
            user=user
        )
    )


@server.tool()
def get_menu(
    ctx: Context,
    restaurant_id: str
) -> dict:
    """Get a restaurant menu with dietary and budget eligibility."""

    def operation(db, user):
        result = commerce.get_menu(
            restaurant_id=restaurant_id,
            db=db,
            user=user
        )

        restaurant = (
            db.query(commerce.Restaurant)
            .filter(commerce.Restaurant.id == restaurant_id)
            .first()
        )

        if (
            not restaurant
            or not restaurant.is_open
            or restaurant.city != user.city
        ):
            for dish in result["dishes"]:
                dish["eligible"] = False

        return result

    return execute_for_user(ctx, operation)


@server.tool()
def add_to_cart(
    ctx: Context,
    dish_id: str,
    quantity: int = 1
) -> dict:
    """Add an eligible dish to the authenticated user's cart."""

    def operation(db, user):
        request = orders.AddCartRequest(
            dish_id=dish_id,
            quantity=quantity
        )

        return orders.add_to_cart(
            request=request,
            db=db,
            user=user
        )

    return execute_for_user(ctx, operation)


@server.tool()
def view_cart(ctx: Context) -> dict:
    """View the authenticated user's active shopping cart."""

    return execute_for_user(
        ctx,
        lambda db, user: orders.view_cart(
            db=db,
            user=user
        )
    )


@server.tool()
def preview_order(
    ctx: Context,
    confirm_over_2000: bool = False
) -> dict:
    """Preview the cart and generate a confirmation ID.

    This does not place the order. The user must explicitly approve
    the preview before place_order can be called.
    """

    def operation(db, user):
        request = orders.PreviewRequest(
            confirm_over_2000=confirm_over_2000
        )

        return orders.preview_order(
            request=request,
            db=db,
            user=user
        )

    return execute_for_user(ctx, operation)


@server.tool()
def place_order(
    ctx: Context,
    confirmation_id: str
) -> dict:
    """Place an order using a valid, unused confirmation ID.

    Only place an order after receiving explicit user approval.
    """

    return execute_for_user(
        ctx,
        lambda db, user: orders.place_order(
            confirmation_id=confirmation_id,
            db=db,
            user=user
        )
    )


@server.tool()
def track_order(
    ctx: Context,
    order_id: int
) -> dict:
    """Retrieve the authenticated user's order status."""

    return execute_for_user(
        ctx,
        lambda db, user: orders.track_order(
            order_id=order_id,
            db=db,
            user=user
        )
    )


@server.tool()
def cancel_order(
    ctx: Context,
    order_id: int
) -> dict:
    """Cancel an order if its current status allows cancellation."""

    return execute_for_user(
        ctx,
        lambda db, user: orders.cancel_order(
            order_id=order_id,
            db=db,
            user=user
        )
    )


if __name__ == "__main__":
    server.run(
        transport="streamable-http",
        host="127.0.0.1",
        port=8001
    )
