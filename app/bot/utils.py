from collections.abc import Callable, Iterable
from decimal import Decimal

from app.actions.constants import ActionStatus
from app.actions.schemas import ActionRetrieve, MultipleActionsRetrieve
from app.movies.constants import MovieStatus
from app.movies.schemas import MovieRetrieve, MultipleMoviesRetrieve
from app.places.constants import PlaceStatus
from app.places.schemas import MultiplePlacesRetrieve, PlaceRetrieve
from app.wishlists.schemas import (
    MultipleWishlistItemsRetrieve,
    WishlistItemRetrieve,
)

# Replies are plain text (no parse mode), so titles need no escaping, and
# Telegram still makes bare URLs clickable.


def _sections[T](
    items: Iterable[T],
    status_of: Callable[[T], str],
    headings: dict[str, str],
    line: Callable[[T], str],
) -> str:
    """Items grouped under a heading per status, empty groups left out"""
    items = list(items)
    sections = []
    for status, heading in headings.items():
        lines = [line(item) for item in items if status_of(item) == status]
        if lines:
            sections.append(f"{heading} ({len(lines)}):\n" + "\n".join(lines))
    return "\n\n".join(sections)


def _scores(scores: Iterable[tuple[str, int]]) -> str:
    return ", ".join(f"{name} {score}" for name, score in scores)


def _format_price(price: Decimal) -> str:
    """12500.00 -> '12 500'; keeps the cents only when there are some"""
    text = f"{price:,.2f}".replace(",", " ")
    return text.removesuffix(".00")


def _movie_line(movie: MovieRetrieve) -> str:
    line = movie.title
    if movie.year:
        line += f" ({movie.year})"
    if movie.ratings:
        line += ": " + _scores((r.user_name, r.score) for r in movie.ratings)
    return f"• {line}"


def format_movies(result: MultipleMoviesRetrieve) -> str:
    if not result.movies:
        return "No movies yet."
    return _sections(
        result.movies,
        lambda m: m.status,
        {MovieStatus.TO_WATCH: "To watch", MovieStatus.WATCHED: "Watched"},
        _movie_line,
    )


def _place_line(place: PlaceRetrieve) -> str:
    line = place.title
    if place.location:
        line += f" ({place.location})"
    if place.reviews:
        line += ": " + _scores((r.user_name, r.score) for r in place.reviews)
    if place.link:
        line += f"\n  {place.link}"
    return f"• {line}"


def format_places(result: MultiplePlacesRetrieve) -> str:
    if not result.places:
        return "No places yet."
    return _sections(
        result.places,
        lambda p: p.status,
        {
            PlaceStatus.WANT_TO_VISIT: "Want to visit",
            PlaceStatus.VISITED: "Visited",
        },
        _place_line,
    )


def _action_line(action: ActionRetrieve) -> str:
    tags = [tag for tag in (action.setting, action.price) if tag]
    line = action.title
    if tags:
        line += f" [{', '.join(tags)}]"
    return f"• {line}"


def format_actions(result: MultipleActionsRetrieve) -> str:
    if not result.actions:
        return "No date ideas yet."
    return _sections(
        result.actions,
        lambda a: a.status,
        {ActionStatus.TODO: "Ideas", ActionStatus.DONE: "Done"},
        _action_line,
    )


def _wishlist_line(item: WishlistItemRetrieve) -> str:
    line = item.title
    if item.price is not None:
        line += f", {_format_price(item.price)}"
    if item.note:
        line += f" ({item.note})"
    if item.link:
        line += f"\n  {item.link}"
    return f"• {line}"


def format_wishlist(result: MultipleWishlistItemsRetrieve) -> str:
    heading = f"{result.owner.name}'s wishlist"
    if not result.items:
        return f"{heading} is empty."
    lines = "\n".join(_wishlist_line(item) for item in result.items)
    return f"{heading} ({result.count}):\n{lines}"
