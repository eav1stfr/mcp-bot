from enum import StrEnum


class ChatRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class AgentMessage(StrEnum):
    TOO_MANY_STEPS = "Sorry, that took too many steps. Try asking in parts."
    NO_ANSWER = "Sorry, I couldn't answer that."
