"""The tools the model can call, each a thin layer over a phase 1 service.

Tools act as the user who sent the message (`ToolContext.actor`), so
"me" and "partner" mean the same thing here as in the REST API. Deletes
never delete: they store a PendingConfirmation, and the bot shows buttons.
"""
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError
from sqlmodel import Session

from app.actions.repository import ActionRepository
from app.actions.schemas import ActionCreateRequest, ActionUpdateRequest
from app.actions.service import Service as ActionsService
from app.agent.constants import ConfirmAction
from app.agent.models import PendingConfirmation
from app.agent.repository import PendingConfirmationRepository
from app.common.exceptions import Forbidden, NotFound
from app.common.utils import get_now_utc
from app.config.agent_config import config
from app.movies.repository import MovieRepository
from app.movies.schemas import (
    MovieCreateRequest,
    MovieRatingRequest,
    MovieUpdateRequest,
)
from app.movies.service import Service as MoviesService
from app.places.repository import PlaceRepository
from app.places.schemas import (
    PlaceCreateRequest,
    PlaceReviewRequest,
    PlaceUpdateRequest,
)
from app.places.service import Service as PlacesService
from app.users.constants import Person
from app.users.models import User
from app.wishlists.constants import WishlistErrorMessage
from app.wishlists.repository import WishlistItemRepository
from app.wishlists.schemas import (
    WishlistItemCreateRequest,
    WishlistItemUpdateRequest,
)
from app.wishlists.service import Service as WishlistsService

_logger = logging.getLogger(__name__)


@dataclass
class ToolContext:
    session: Session
    actor: User
    proposed: list[PendingConfirmation] = field(default_factory=list)
    """Deletes proposed during this turn; the bot shows a button for each"""


# Schema building blocks --------------------------------------------------


def _object(properties: dict, required: tuple[str, ...] = ()) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def _id(what: str) -> dict:
    return {
        "type": "integer",
        "description": f"The {what}'s id, from the matching list tool",
    }


def _text(description: str, *, clearable: bool = False) -> dict:
    """A string; on update tools `clearable` lets null erase the value"""
    kind: str | list[str] = ["string", "null"] if clearable else "string"
    return {"type": kind, "description": description}


def _enum(
    values: list[str], description: str, *, clearable: bool = False
) -> dict:
    schema: dict[str, Any] = {"enum": values, "description": description}
    if clearable:
        schema["enum"] = [*values, None]
    return schema


SCORE = {"type": "integer", "minimum": 1, "maximum": 10}
LIST_STATUS_HINT = "Leave out or use 'all' for every status."
UPDATE_HINT = (
    "Send only the fields to change; null clears an optional field."
)
DELETE_HINT = (
    "Doesn't delete yet: the user gets Delete/Cancel buttons and the "
    "delete happens only if they press Delete. Tell them to confirm."
)
ADD_HINT = (
    "Add right away with what the user gave: optional fields are left "
    "out, never asked for."
)
SETTINGS = ["indoor", "outdoor"]
PRICES = ["cheap", "medium", "expensive"]

_SPECS: list[dict[str, Any]] = [
    # Wishlist
    {
        "name": "get_wishlist",
        "description": (
            "Get the wishlist of the user (`me`) or their partner "
            "(`partner`). Each person keeps their own wishlist."
        ),
        "parameters": _object(
            {"person": _enum(["me", "partner"], "Whose wishlist")},
            ("person",),
        ),
    },
    {
        "name": "add_wishlist_item",
        "description": (
            "Add an item to the user's own wishlist. Nobody can add to "
            "the partner's list. " + ADD_HINT
        ),
        "parameters": _object(
            {
                "title": _text("What they want"),
                "link": _text("http(s) URL; leave out if none"),
                "price": {"type": "number", "minimum": 0},
                "note": _text("Size, colour or any other detail"),
            },
            ("title",),
        ),
    },
    {
        "name": "update_wishlist_item",
        "description": (
            "Edit an item on the user's own wishlist. " + UPDATE_HINT
        ),
        "parameters": _object(
            {
                "item_id": _id("wishlist item"),
                "title": _text("New title"),
                "link": _text("http(s) URL", clearable=True),
                "price": {"type": ["number", "null"], "minimum": 0},
                "note": _text("Detail", clearable=True),
            },
            ("item_id",),
        ),
    },
    {
        "name": "delete_wishlist_item",
        "description": (
            "Ask to delete an item from the user's own wishlist. "
            + DELETE_HINT
        ),
        "parameters": _object(
            {"item_id": _id("wishlist item")}, ("item_id",)
        ),
    },
    # Movies
    {
        "name": "list_movies",
        "description": (
            "List the shared movie list with both people's ratings. Use it "
            "first to find a movie_id when the user names a movie. "
            + LIST_STATUS_HINT
        ),
        "parameters": _object(
            {"status": _enum(["to_watch", "watched", "all"], "Filter")}
        ),
    },
    {
        "name": "add_movie",
        "description": (
            "Add a movie to the shared list, as not watched yet. " + ADD_HINT
        ),
        "parameters": _object(
            {
                "title": _text("Movie title"),
                "year": {"type": "integer", "minimum": 1888},
                "note": _text("Why or who recommended it"),
            },
            ("title",),
        ),
    },
    {
        "name": "update_movie",
        "description": (
            "Edit a movie or mark it watched / to_watch. " + UPDATE_HINT
        ),
        "parameters": _object(
            {
                "movie_id": _id("movie"),
                "title": _text("New title"),
                "year": {"type": ["integer", "null"], "minimum": 1888},
                "note": _text("Note", clearable=True),
                "status": _enum(["to_watch", "watched"], "New status"),
            },
            ("movie_id",),
        ),
    },
    {
        "name": "delete_movie",
        "description": "Ask to delete a movie and its ratings. " + DELETE_HINT,
        "parameters": _object({"movie_id": _id("movie")}, ("movie_id",)),
    },
    {
        "name": "rate_movie",
        "description": (
            "Set the user's own score for a movie (1-10), replacing any "
            "earlier one. Marks the movie watched."
        ),
        "parameters": _object(
            {
                "movie_id": _id("movie"),
                "score": SCORE,
                "comment": _text("Short opinion"),
            },
            ("movie_id", "score"),
        ),
    },
    # Places
    {
        "name": "list_places",
        "description": (
            "List the shared places to visit with both people's reviews. "
            "Use it first to find a place_id. " + LIST_STATUS_HINT
        ),
        "parameters": _object(
            {
                "status": _enum(
                    ["want_to_visit", "visited", "all"], "Filter"
                )
            }
        ),
    },
    {
        "name": "add_place",
        "description": "Add a place to visit to the shared list. " + ADD_HINT,
        "parameters": _object(
            {
                "title": _text("Name of the place"),
                "location": _text("City or address"),
                "link": _text("http(s) maps URL; leave out if none"),
                "note": _text("Any detail"),
            },
            ("title",),
        ),
    },
    {
        "name": "update_place",
        "description": (
            "Edit a place or mark it visited / want_to_visit. " + UPDATE_HINT
        ),
        "parameters": _object(
            {
                "place_id": _id("place"),
                "title": _text("New name"),
                "location": _text("City or address", clearable=True),
                "link": _text("http(s) maps URL", clearable=True),
                "note": _text("Note", clearable=True),
                "status": _enum(["want_to_visit", "visited"], "New status"),
            },
            ("place_id",),
        ),
    },
    {
        "name": "delete_place",
        "description": "Ask to delete a place and its reviews. " + DELETE_HINT,
        "parameters": _object({"place_id": _id("place")}, ("place_id",)),
    },
    {
        "name": "review_place",
        "description": (
            "Set the user's own score (1-10) and optional feedback for a "
            "place, replacing any earlier one. Marks the place visited."
        ),
        "parameters": _object(
            {
                "place_id": _id("place"),
                "score": SCORE,
                "feedback": _text("Short feedback"),
            },
            ("place_id", "score"),
        ),
    },
    # Actions (date ideas)
    {
        "name": "list_actions",
        "description": (
            "List date ideas. Filters combine; one left out matches "
            "everything, and an idea without a setting or price only shows "
            "up when that filter is left out. To suggest an idea, list "
            "with the filters that fit and pick from the result. "
            + LIST_STATUS_HINT
        ),
        "parameters": _object(
            {
                "status": _enum(["todo", "done", "all"], "Filter"),
                "setting": _enum(SETTINGS, "Filter"),
                "price": _enum(PRICES, "Filter"),
            }
        ),
    },
    {
        "name": "add_action",
        "description": "Add a date idea to the shared list. " + ADD_HINT,
        "parameters": _object(
            {
                "title": _text("The idea"),
                "note": _text("Any detail"),
                "setting": _enum(SETTINGS, "Where it happens"),
                "price": _enum(PRICES, "Rough cost"),
            },
            ("title",),
        ),
    },
    {
        "name": "update_action",
        "description": (
            "Edit a date idea or mark it done / todo. " + UPDATE_HINT
        ),
        "parameters": _object(
            {
                "action_id": _id("date idea"),
                "title": _text("New title"),
                "note": _text("Note", clearable=True),
                "setting": _enum(SETTINGS, "Setting", clearable=True),
                "price": _enum(PRICES, "Rough cost", clearable=True),
                "status": _enum(["todo", "done"], "New status"),
            },
            ("action_id",),
        ),
    },
    {
        "name": "delete_action",
        "description": "Ask to delete a date idea. " + DELETE_HINT,
        "parameters": _object(
            {"action_id": _id("date idea")}, ("action_id",)
        ),
    },
]


TOOLS: list[dict[str, Any]] = [{"type": "function", **spec} for spec in _SPECS]
"""In the Responses API's format. Not `strict`: strict mode needs every
field required, and update tools must tell a missing field from null"""


# Handlers ----------------------------------------------------------------

Handler = Callable[[ToolContext, dict[str, Any]], Any]


def _status(args: dict[str, Any]) -> str | None:
    status = args.get("status")
    return None if status in {None, "all"} else status


def _changes(args: dict[str, Any], id_key: str) -> dict[str, Any]:
    return {k: v for k, v in args.items() if k != id_key}


def _propose(
    ctx: ToolContext, action: ConfirmAction, target_id: int, description: str
) -> dict[str, str]:
    confirmation = PendingConfirmation(
        user_id=ctx.actor.id,
        action=action,
        target_id=target_id,
        description=description,
        expires_at=get_now_utc()
        + timedelta(minutes=config.CONFIRMATION_TTL_MINUTES),
    )
    ctx.proposed.append(
        PendingConfirmationRepository(ctx.session).create(confirmation)
    )
    return {
        "status": "awaiting_confirmation",
        "detail": "Buttons are shown to the user; nothing is deleted yet.",
    }


def _delete_wishlist_item(ctx: ToolContext, args: dict[str, Any]) -> Any:
    item = WishlistItemRepository(ctx.session).get(args["item_id"])
    if item is None:
        raise NotFound(WishlistErrorMessage.ITEM_NOT_FOUND)
    if item.owner_id != ctx.actor.id:
        raise Forbidden(WishlistErrorMessage.NOT_OWNER)
    return _propose(
        ctx,
        ConfirmAction.DELETE_WISHLIST_ITEM,
        item.id,
        f'Delete "{item.title}" from your wishlist?',
    )


def _delete_movie(ctx: ToolContext, args: dict[str, Any]) -> Any:
    movie = MovieRepository(ctx.session).get_or_404(
        args["movie_id"], "Movie not found"
    )
    return _propose(
        ctx,
        ConfirmAction.DELETE_MOVIE,
        movie.id,
        f'Delete the movie "{movie.title}" and its ratings?',
    )


def _delete_place(ctx: ToolContext, args: dict[str, Any]) -> Any:
    place = PlaceRepository(ctx.session).get_or_404(
        args["place_id"], "Place not found"
    )
    return _propose(
        ctx,
        ConfirmAction.DELETE_PLACE,
        place.id,
        f'Delete the place "{place.title}" and its reviews?',
    )


def _delete_action(ctx: ToolContext, args: dict[str, Any]) -> Any:
    action = ActionRepository(ctx.session).get_or_404(
        args["action_id"], "Date idea not found"
    )
    return _propose(
        ctx,
        ConfirmAction.DELETE_ACTION,
        action.id,
        f'Delete the date idea "{action.title}"?',
    )


HANDLERS: dict[str, Handler] = {
    "get_wishlist": lambda ctx, a: WishlistsService(ctx.session).get_wishlist(
        ctx.actor, Person(a["person"])
    ),
    "add_wishlist_item": lambda ctx, a: WishlistsService(ctx.session).add_item(
        ctx.actor, WishlistItemCreateRequest.model_validate(a)
    ),
    "update_wishlist_item": lambda ctx, a: WishlistsService(
        ctx.session
    ).update_item(
        ctx.actor,
        a["item_id"],
        WishlistItemUpdateRequest.model_validate(_changes(a, "item_id")),
    ),
    "delete_wishlist_item": _delete_wishlist_item,
    "list_movies": lambda ctx, a: MoviesService(ctx.session).list_movies(
        _status(a)
    ),
    "add_movie": lambda ctx, a: MoviesService(ctx.session).add_movie(
        ctx.actor, MovieCreateRequest.model_validate(a)
    ),
    "update_movie": lambda ctx, a: MoviesService(ctx.session).update_movie(
        a["movie_id"],
        MovieUpdateRequest.model_validate(_changes(a, "movie_id")),
    ),
    "delete_movie": _delete_movie,
    "rate_movie": lambda ctx, a: MoviesService(ctx.session).rate_movie(
        ctx.actor,
        a["movie_id"],
        MovieRatingRequest.model_validate(_changes(a, "movie_id")),
    ),
    "list_places": lambda ctx, a: PlacesService(ctx.session).list_places(
        _status(a)
    ),
    "add_place": lambda ctx, a: PlacesService(ctx.session).add_place(
        ctx.actor, PlaceCreateRequest.model_validate(a)
    ),
    "update_place": lambda ctx, a: PlacesService(ctx.session).update_place(
        a["place_id"],
        PlaceUpdateRequest.model_validate(_changes(a, "place_id")),
    ),
    "delete_place": _delete_place,
    "review_place": lambda ctx, a: PlacesService(ctx.session).review_place(
        ctx.actor,
        a["place_id"],
        PlaceReviewRequest.model_validate(_changes(a, "place_id")),
    ),
    "list_actions": lambda ctx, a: ActionsService(ctx.session).list_actions(
        _status(a), a.get("setting"), a.get("price")
    ),
    "add_action": lambda ctx, a: ActionsService(ctx.session).add_action(
        ctx.actor, ActionCreateRequest.model_validate(a)
    ),
    "update_action": lambda ctx, a: ActionsService(ctx.session).update_action(
        a["action_id"],
        ActionUpdateRequest.model_validate(_changes(a, "action_id")),
    ),
    "delete_action": _delete_action,
}

assert set(HANDLERS) == {spec["name"] for spec in _SPECS}


def run_tool(
    ctx: ToolContext, name: str, args: dict[str, Any]
) -> tuple[str, bool]:
    """Run one tool call; returns (JSON result, is_error).

    Errors go back to the model as text, so it can fix the call or tell the
    user, instead of ending the turn.
    """
    handler = HANDLERS.get(name)
    if handler is None:
        return f"Unknown tool {name}", True
    # Models often send "" for a field they have no value for; that means
    # "none", not an invalid link or price
    args = {
        k: None if isinstance(v, str) and not v.strip() else v
        for k, v in args.items()
    }
    try:
        result = handler(ctx, args)
    except HTTPException as e:
        ctx.session.rollback()
        return str(e.detail), True
    except ValidationError as e:
        ctx.session.rollback()
        errors = "; ".join(
            f"{'.'.join(map(str, err['loc']))}: {err['msg']}"
            for err in e.errors()
        )
        return f"Invalid input: {errors}", True
    except (KeyError, ValueError) as e:
        ctx.session.rollback()
        return f"Invalid input: {e}", True

    if isinstance(result, BaseModel):
        result = result.model_dump(mode="json")
    return json.dumps(result, ensure_ascii=False, separators=(",", ":")), False
