
const API_BASE = "https://twiggy-genie-2pcv.onrender.com";

const state = {
    token: "",
    profile: {
        diet: "veg",
        allergens: [],
        city: "Pune",
        budget: 500
    },
    restaurants: [],
    cart: null,
    currentRestaurant: null,
    confirmationId: null,
    searchVersion: 0,
    lastSearchParams: new URLSearchParams()
};

const $ = id => document.getElementById(id);

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[char]);
}

function showToast(message) {
    const toast = $("toast");
    if (!toast) return;

    toast.textContent = message;
    toast.classList.add("show");

    clearTimeout(showToast.timer);
    showToast.timer = setTimeout(() => {
        toast.classList.remove("show");
    }, 3000);
}

function addMessage(message, sender = "assistant") {
    const container = $("chatMessages");
    if (!container) return;

    const element = document.createElement("div");
    element.className = sender === "user"
        ? "message user-message"
        : "message assistant-message";

    const content = document.createElement("div");
    content.className = "message-content";
    content.textContent = message;

    element.appendChild(content);
    container.appendChild(element);
    container.scrollTop = container.scrollHeight;
}

async function apiRequest(path, options = {}) {
    const headers = {
        ...(options.headers || {})
    };

    if (options.body && !headers["Content-Type"]) {
        headers["Content-Type"] = "application/json";
    }

    if (state.token) {
        headers.Authorization = `Bearer ${state.token}`;
    }

    let response;

    try {
        response = await fetch(`${API_BASE}${path}`, {
            ...options,
            headers
        });
    } catch {
        throw new Error(
            "Cannot connect to the backend. Check your internet connection and Render service."
        );
    }

    const text = await response.text();
    let data = {};

    try {
        data = text ? JSON.parse(text) : {};
    } catch {
        data = { detail: text };
    }

    if (!response.ok) {
        const detail = data.detail || data.message;
        throw new Error(
            typeof detail === "string"
                ? detail
                : `Request failed (${response.status})`
        );
    }

    return data;
}

function extractArray(data, keys = []) {
    if (Array.isArray(data)) return data;

    for (const key of keys) {
        if (Array.isArray(data?.[key])) return data[key];
    }

    if (Array.isArray(data?.data)) return data.data;

    return [];
}

function getRestaurantId(restaurant) {
    return restaurant.restaurant_id ??
        restaurant.id ??
        restaurant.restaurantId ??
        "";
}

function getRestaurantName(restaurant) {
    return restaurant.name ??
        restaurant.restaurant_name ??
        restaurant.title ??
        "Restaurant";
}

function getDishId(dish) {
    return dish.dish_id ?? dish.id ?? "";
}

function getDishName(dish) {
    return dish.dish_name ??
        dish.name ??
        dish.title ??
        "Dish";
}

function getDishPrice(dish) {
    return Number(
        dish.price ??
        dish.base_price ??
        dish.unit_price ??
        dish.cost ??
        0
    );
}

function updateConnectionStatus(message, connected = true) {
    const element = $("connectionStatus");
    if (!element) return;

    element.textContent = message;
    element.classList.toggle("connected", connected);
}

async function createProfileToken() {
    try {
        updateConnectionStatus("Connecting...", false);

        const data = await apiRequest("/api/eval/token", {
            method: "POST",
            body: JSON.stringify(state.profile)
        });

        const token =
            data.token ||
            data.access_token ||
            data.eval_token ||
            data.accessToken;

        if (!token) {
            throw new Error("Authentication response did not contain a token.");
        }

        state.token = token;
        state.confirmationId = null;

        updateConnectionStatus("Connected", true);

        if ($("profileCity")) {
            $("profileCity").textContent = state.profile.city;
        }

        await loadCart();
        return true;

    } catch (error) {
        state.token = "";
        updateConnectionStatus("Connection failed", false);
        showToast(error.message);
        return false;
    }
}

function readProfileForm() {
    const city = $("cityInput")?.value.trim();
    const diet = $("dietInput")?.value;
    const budget = Number($("budgetInput")?.value || 500);

    const allergens = ($("allergensInput")?.value || "")
        .split(",")
        .map(item => item.trim().toLowerCase())
        .filter(Boolean);

    if (!city) {
        showToast("Please select your city.");
        return false;
    }

    if (!Number.isFinite(budget) || budget <= 0) {
        showToast("Please enter a valid budget.");
        return false;
    }

    state.profile = {
        diet: diet || "veg",
        allergens,
        city,
        budget
    };

    return true;
}

function parseSearchRequest(message) {
    const lower = message.toLowerCase();
    const params = new URLSearchParams();

    const cuisines = [
        "south indian",
        "north indian",
        "indian",
        "chinese",
        "italian",
        "mexican",
        "thai",
        "continental",
        "mughlai",
        "punjabi",
        "bengali",
        "japanese",
        "korean",
        "mediterranean"
    ];

    const cuisine = cuisines.find(item => lower.includes(item));

    if (cuisine) {
        params.set("cuisine", cuisine);
    }

    // Explicit Jain request takes priority over ordinary vegetarian filtering.
    const wantsJain = /\bjain\b/.test(lower);

    if (wantsJain) {
        params.set("jain", "true");
        params.set("veg", "true");
    } else if (
        /\b(non[- ]?veg|nonvegetarian|non vegetarian)\b/.test(lower)
    ) {
        params.set("veg", "false");
    } else if (
        /\b(vegetarian|veg)\b/.test(lower)
    ) {
        params.set("veg", "true");
    } else if (
        ["veg", "jain"].includes(
            String(state.profile.diet).toLowerCase()
        )
    ) {
        params.set("veg", "true");
    } else if (
        String(state.profile.diet).toLowerCase() === "nonveg"
    ) {
        params.set("veg", "false");
    }

    // Detect spicy or mild food requests.
    if (
        /\b(spicy|very spicy|extra spicy|hot and spicy)\b/.test(lower)
    ) {
        params.set("spicy", "true");
    } else if (
        /\b(mild|less spicy|not spicy|non spicy)\b/.test(lower)
    ) {
        params.set("spicy", "false");
    }

    // Detect an explicitly requested budget.
    const budgetMatch = lower.match(
        /\b(?:under|below|less than|within|max(?:imum)?(?: budget)?(?: of)?)\s*(?:₹|rs\.?|rupees)?\s*(\d+(?:\.\d+)?)/i
    );

    const maxPrice = budgetMatch
        ? Number(budgetMatch[1])
        : Number(state.profile.budget);

    if (Number.isFinite(maxPrice) && maxPrice > 0) {
        params.set("max_price", String(maxPrice));
    }

    return params;
}

async function searchRestaurants(query = "", announce = true) {
    const version = ++state.searchVersion;

    try {
        if (!state.token) {
            const connected = await createProfileToken();
            if (!connected) return;
        }

        const params = parseSearchRequest(query);
        state.lastSearchParams = new URLSearchParams(params);

        const suffix = params.toString()
            ? `?${params.toString()}`
            : "";

        if ($("resultsSubtitle")) {
            $("resultsSubtitle").textContent = "Searching restaurants...";
        }

        const data = await apiRequest(
            `/api/restaurants${suffix}`
        );

        if (version !== state.searchVersion) return;

        const receivedRestaurants = extractArray(data, [
            "restaurants",
            "results",
            "items"
        ]);

        // Remove duplicate records by ID without merging different branches.
        const seenIds = new Set();

        state.restaurants = receivedRestaurants.filter(restaurant => {
            const id = getRestaurantId(restaurant);

            if (!id || seenIds.has(id)) return false;

            seenIds.add(id);
            return true;
        });

        state.currentRestaurant = null;

        renderRestaurants(state.restaurants);

        if ($("resultsSubtitle")) {
            $("resultsSubtitle").textContent =
                `${state.restaurants.length} restaurants found`;
        }

        if (announce) {
            if (state.restaurants.length) {
                addMessage(
                    `I found ${state.restaurants.length} restaurants matching your preferences.`
                );
            } else {
                addMessage(
                    "No matching restaurants were found. Try changing your food preferences or budget."
                );
            }
        }

    } catch (error) {
        if (version !== state.searchVersion) return;

        if ($("resultsSubtitle")) {
            $("resultsSubtitle").textContent = "Unable to load restaurants.";
        }

        showToast(error.message);

        if (announce) {
            addMessage(`Restaurant search failed: ${error.message}`);
        }
    }
}

function renderRestaurants(restaurants) {
    const container = $("restaurantGrid");
    if (!container) return;

    if (!restaurants || !restaurants.length) {
        container.innerHTML = `
            <div class="empty-state">
                <h3>No restaurants found</h3>
                <p>Try another cuisine or increase your budget.</p>
            </div>
        `;
        return;
    }

    container.innerHTML = restaurants.map(restaurant => {
        const id = getRestaurantId(restaurant);
        const name = getRestaurantName(restaurant);

        const cuisineValue =
            restaurant.cuisine ||
            restaurant.cuisines ||
            "Various cuisines";

        const cuisine = Array.isArray(cuisineValue)
            ? cuisineValue.join(", ")
            : cuisineValue;

        const rating =
            restaurant.rating ??
            restaurant.avg_rating ??
            "N/A";

        const eta =
            restaurant.delivery_travel_minutes ??
            restaurant.eta ??
            restaurant.eta_minutes ??
            restaurant.delivery_time ??
            "N/A";

        const matchingCount = restaurant.eligible_dishes_count;

        return `
            <article class="restaurant-card">
                <h3>${escapeHTML(name)}</h3>
                <p>${escapeHTML(cuisine)}</p>
                <p>⭐ Rating: ${escapeHTML(rating)}</p>
                <p>🕒 Delivery travel: ${escapeHTML(eta)} minutes</p>
                ${
                    matchingCount !== undefined
                        ? `<p>🍽️ Matching dishes: ${escapeHTML(matchingCount)}</p>`
                        : ""
                }

                <button
                    class="view-menu-btn"
                    data-restaurant-id="${escapeHTML(id)}"
                    ${id ? "" : "disabled"}>
                    View Menu
                </button>
            </article>
        `;
    }).join("");
}

async function loadMenu(restaurantId) {
    if (!restaurantId) {
        showToast("Restaurant ID is missing.");
        return;
    }

    try {
        const params = new URLSearchParams(state.lastSearchParams);
        params.delete("cuisine");
        params.delete("min_rating");
        params.delete("max_eta");

        const suffix = params.toString()
            ? `?${params.toString()}`
            : "";

        const data = await apiRequest(
            `/api/restaurants/${encodeURIComponent(restaurantId)}/menu${suffix}`
        );

        state.currentRestaurant = restaurantId;

        const dishes = extractArray(data, [
            "dishes",
            "menu",
            "items",
            "results"
        ]);

        if (!dishes.length) {
            showToast("No dishes match your current filters in this restaurant.");
            return;
        }

        const container = $("restaurantGrid");
        if (!container) return;

        container.innerHTML = `
            <div class="menu-heading">
                <h3>Restaurant Menu</h3>
                <button id="backToRestaurantsBtn" class="outline-btn">
                    ← Back to restaurants
                </button>
            </div>

            <div class="menu-grid">
                ${dishes.map(dish => {
                    const id = getDishId(dish);
                    const name = getDishName(dish);
                    const price = getDishPrice(dish);

                    const foodType = dish.veg_type || "Not specified";
                    const spice = dish.spice_level ?? "N/A";

                    return `
                        <article class="dish-card">
                            <h3>${escapeHTML(name)}</h3>
                            <p>₹${price.toFixed(2)}</p>
                            <p>${escapeHTML(dish.description || "")}</p>
                            <p>Food type: ${escapeHTML(foodType)}</p>
                            <p>Spice level: ${escapeHTML(spice)}/5</p>
                            ${
                                dish.jain_friendly
                                    ? "<p>Jain-friendly</p>"
                                    : ""
                            }

                            <button
                                class="add-dish-btn"
                                data-dish-id="${escapeHTML(id)}"
                                ${id ? "" : "disabled"}>
                                Add to Cart
                            </button>
                        </article>
                    `;
                }).join("")}
            </div>
        `;

        $("backToRestaurantsBtn")?.addEventListener("click", () => {
            state.currentRestaurant = null;
            renderRestaurants(state.restaurants);
        });

        addMessage(
            "Here are the dishes matching your search. Choose a dish to add it to your cart."
        );

    } catch (error) {
        showToast(error.message);
        addMessage(`I couldn't load the menu: ${error.message}`);
    }
}

async function addToCart(dishId, button = null) {
    if (!dishId) {
        showToast("Dish ID is missing.");
        return;
    }

    if (button) button.disabled = true;

    try {
        await apiRequest("/api/cart/add", {
            method: "POST",
            body: JSON.stringify({
                dish_id: dishId,
                quantity: 1
            })
        });

        await loadCart();

        state.confirmationId = null;

        showToast("Dish added to cart!");
        addMessage("Dish added to your cart successfully.");

    } catch (error) {
        showToast(error.message);
    } finally {
        if (button) button.disabled = false;
    }
}

function getCartItems(cart) {
    return extractArray(cart, [
        "items",
        "cart_items",
        "dishes",
        "results"
    ]);
}

async function loadCart() {
    if (!state.token) return;

    try {
        state.cart = await apiRequest("/api/cart");
        renderCart(state.cart);
    } catch (error) {
        console.error("Cart loading error:", error);
    }
}

function renderCart(cart) {
    const container = $("cartItems");
    if (!container) return;

    const items = getCartItems(cart);

    const count = items.reduce(
        (sum, item) => sum + Number(item.quantity || 1),
        0
    );

    if ($("cartCount")) {
        $("cartCount").textContent = count;
    }

    if (!items.length) {
        container.innerHTML = `
            <div class="empty-cart">
                <h3>Your cart is empty</h3>
                <p>Explore dishes and add your favourites.</p>
            </div>
        `;
    } else {
        container.innerHTML = items.map(item => {
            const name =
                item.dish_name ??
                item.name ??
                item.title ??
                "Dish";

            const quantity = Number(item.quantity || 1);

            const price = Number(
                item.price ??
                item.unit_price ??
                item.base_price ??
                0
            );

            return `
                <div class="cart-item">
                    <span>${escapeHTML(name)} × ${quantity}</span>
                    <strong>₹${(price * quantity).toFixed(2)}</strong>
                </div>
            `;
        }).join("");
    }

    const calculatedTotal = items.reduce((sum, item) => {
        const price = Number(
            item.price ??
            item.unit_price ??
            item.base_price ??
            0
        );

        return sum + price * Number(item.quantity || 1);
    }, 0);

    const total = Number(
        cart?.total ??
        cart?.total_amount ??
        cart?.subtotal ??
        calculatedTotal
    );

    if ($("cartTotal")) {
        $("cartTotal").textContent = `₹${total.toFixed(2)}`;
    }

    if ($("previewOrderBtn")) {
        $("previewOrderBtn").disabled = items.length === 0;
    }
}

async function previewOrder() {
    try {
        if (!state.token) {
            showToast("Please save your preferences first.");
            return;
        }

        const data = await apiRequest("/api/orders/preview", {
            method: "POST",
            body: JSON.stringify({
                confirm_over_2000: false
            })
        });

        state.confirmationId =
            data.confirmation_id ||
            data.confirmationId ||
            data.confirmation?.confirmation_id;

        if (!state.confirmationId) {
            throw new Error(
                data.detail || "Order preview did not return a confirmation ID."
            );
        }

        const summary = JSON.stringify(data, null, 2);

        const confirmed = window.confirm(
            `Review your order:\n\n${summary}\n\nDo you want to place this order?`
        );

        if (confirmed) {
            await placeOrder();
        }

    } catch (error) {
        showToast(error.message);
    }
}

async function placeOrder() {
    try {
        if (!state.confirmationId) {
            showToast("Please preview your order first.");
            return;
        }

        const params = new URLSearchParams({
            confirmation_id: state.confirmationId
        });

        const data = await apiRequest(
            `/api/orders/place?${params.toString()}`,
            {
                method: "POST"
            }
        );

        state.confirmationId = null;

        showToast("Order placed successfully!");

        addMessage(
            "Your order has been placed successfully!"
        );

        await loadCart();

        window.alert(
            `Order placed successfully!\n\n${JSON.stringify(data, null, 2)}`
        );

    } catch (error) {
        showToast(error.message);
    }
}

function handleUserMessage() {
    const input = $("messageInput");
    if (!input) return;

    const message = input.value.trim();
    if (!message) return;

    addMessage(message, "user");
    input.value = "";

    const lower = message.toLowerCase();

    if (/\bcart\b/.test(lower)) {
        $("cartPanel")?.classList.add("open");
        loadCart();
        addMessage("I've opened your cart.");
        return;
    }

    if (
        lower.includes("menu") &&
        state.currentRestaurant
    ) {
        loadMenu(state.currentRestaurant);
        return;
    }

    searchRestaurants(message);
}

function bindEvents() {
    $("sendBtn")?.addEventListener("click", handleUserMessage);

    $("messageInput")?.addEventListener("keydown", event => {
        if (event.key === "Enter") {
            event.preventDefault();
            handleUserMessage();
        }
    });

    document.querySelectorAll(".suggestion").forEach(button => {
        button.addEventListener("click", () => {
            const message =
                button.dataset.message ||
                button.textContent.trim();

            if ($("messageInput")) {
                $("messageInput").value = message;
                handleUserMessage();
            }
        });
    });

    $("restaurantGrid")?.addEventListener("click", event => {
        const menuButton = event.target.closest(".view-menu-btn");
        const addButton = event.target.closest(".add-dish-btn");

        if (menuButton) {
            loadMenu(menuButton.dataset.restaurantId);
        }

        if (addButton) {
            addToCart(
                addButton.dataset.dishId,
                addButton
            );
        }
    });

    $("profileBtn")?.addEventListener("click", () => {
        $("profileModal")?.classList.add("open");
    });

    $("closeProfileBtn")?.addEventListener("click", () => {
        $("profileModal")?.classList.remove("open");
    });

    $("profileForm")?.addEventListener("submit", async event => {
        event.preventDefault();

        if (!readProfileForm()) return;

        const connected = await createProfileToken();

        if (connected) {
            $("profileModal")?.classList.remove("open");

            showToast("Preferences saved successfully!");

            await searchRestaurants("", false);

            addMessage(
                "Your preferences have been updated. Here are your matching restaurants."
            );
        }
    });

    $("cartToggleBtn")?.addEventListener("click", () => {
        $("cartPanel")?.classList.add("open");
        loadCart();
    });

    $("closeCartBtn")?.addEventListener("click", () => {
        $("cartPanel")?.classList.remove("open");
    });

    $("previewOrderBtn")?.addEventListener(
        "click",
        previewOrder
    );

    $("refreshBtn")?.addEventListener("click", () => {
        searchRestaurants("", true);
    });

    $("newChatBtn")?.addEventListener("click", () => {
        if ($("chatMessages")) {
            $("chatMessages").innerHTML = "";
        }

        state.currentRestaurant = null;
        state.lastSearchParams = new URLSearchParams();

        addMessage(
            "Hello! Welcome back. What would you like to eat today?"
        );

        searchRestaurants("", false);
    });
}

async function initializeApp() {
    bindEvents();

    if ($("cityInput")) {
        $("cityInput").value = state.profile.city;
    }

    if ($("budgetInput")) {
        $("budgetInput").value = state.profile.budget;
    }

    if ($("dietInput")) {
        $("dietInput").value = state.profile.diet;
    }

    if ($("profileCity")) {
        $("profileCity").textContent = state.profile.city;
    }

    addMessage(
        "Hello! Welcome to Twiggy Genie. What would you like to eat today?"
    );

    const connected = await createProfileToken();

    if (connected) {
        await searchRestaurants("", false);
    }
}

document.addEventListener(
    "DOMContentLoaded",
    initializeApp
);
