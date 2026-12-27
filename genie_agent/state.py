from typing import Annotated, Any, Dict, List, Optional, TypedDict
from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages


class GenieState(TypedDict):
    messages: Annotated[List[BaseMessage], add_messages]
    user_token: str
    user_profile: Dict[str, Any]
    active_budget: int
    tool_traces: List[Dict[str, Any]]
    input_tokens: int
    output_tokens: int
    total_tokens: int
    iteration_count: int
