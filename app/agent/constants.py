from enum import StrEnum


class ChatRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class ConfirmAction(StrEnum):
    """Deletes the agent may only propose; a button press carries them out"""
    DELETE_WISHLIST_ITEM = "delete_wishlist_item"
    DELETE_MOVIE = "delete_movie"
    DELETE_PLACE = "delete_place"
    DELETE_ACTION = "delete_action"


class AgentMessage(StrEnum):
    TOO_MANY_STEPS = "Sorry, that took too many steps. Try asking in parts."
    NO_ANSWER = "Sorry, I couldn't answer that."
    CONFIRMATION_GONE = "This button has expired or isn't yours."
    CANCELLED = "Cancelled."
