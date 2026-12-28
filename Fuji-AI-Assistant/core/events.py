"""Event names used across Ayesha (see core/event_bus.py)."""
USER_MESSAGE = "user_message"
ASSISTANT_REPLY = "assistant_reply"
EMOTION_CHANGED = "emotion_changed"
REMINDER_DUE = "reminder_due"
LISTENER_STATE = "listener_state"
ACTION_EXECUTED = "action_executed"
ALL_EVENTS = [USER_MESSAGE, ASSISTANT_REPLY, EMOTION_CHANGED,
              REMINDER_DUE, LISTENER_STATE, ACTION_EXECUTED]
