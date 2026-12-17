"""Secret Santa Agent, a group agent for hire inside ASI:One.

One organiser brings the whole group. Participants join with a short
code, share a wishlist, and the agent secretly assigns Santas, suggests
gifts matched to wishlist and budget, nudges the late ones, and reveals
everyone after the exchange. Speaks the Agent Chat Protocol
(AgentChatProtocol 0.3.0) through uAgents, with a mailbox so the agent
stays reachable through Agentverse.

Run steps and registration steps live in README.md.
"""

import os
from datetime import datetime, timezone
from uuid import uuid4

from uagents import Agent, Context, Protocol
from uagents_core.contrib.protocols.chat import (
    ChatAcknowledgement,
    ChatMessage,
    TextContent,
    chat_protocol_spec,
)

from secretsanta.handling import handle_message
from secretsanta.store import Store

AGENT_NAME = os.getenv("AGENT_NAME", "secret-santa-agent")
AGENT_PORT = int(os.getenv("AGENT_PORT", "8002"))
AGENT_SEED = os.getenv("AGENT_SEED", "")

if not AGENT_SEED:
    raise SystemExit(
        "AGENT_SEED is not set. Copy .env.example to .env, set a long random "
        "seed phrase of your own, and load it before running. The seed is the "
        "agent identity, so keep it private and never commit it."
    )

agent = Agent(
    name=AGENT_NAME,
    port=AGENT_PORT,
    seed=AGENT_SEED,
    mailbox=True,
    publish_agent_details=True,
)

protocol = Protocol(spec=chat_protocol_spec)
store = Store()


def create_text_chat(text: str) -> ChatMessage:
    return ChatMessage(
        timestamp=datetime.now(timezone.utc),
        msg_id=uuid4(),
        content=[TextContent(type="text", text=text)],
    )


@protocol.on_message(ChatMessage)
async def handle_message(ctx: Context, sender: str, msg: ChatMessage):
    await ctx.send(
        sender,
        ChatAcknowledgement(
            timestamp=datetime.now(timezone.utc),
            acknowledged_msg_id=msg.msg_id,
        ),
    )
    text = ""
    for item in msg.content:
        if isinstance(item, TextContent):
            text += item.text + "\n"
    result = handle_message(text.strip(), sender_id=sender, store=store)
    await ctx.send(sender, create_text_chat(result["reply"]))
    for recipient, delivery in result["deliveries"]:
        await ctx.send(recipient, create_text_chat(delivery))


@protocol.on_message(ChatAcknowledgement)
async def handle_ack(ctx: Context, sender: str, msg: ChatAcknowledgement):
    ctx.logger.info("Acknowledgement received for message %s", msg.acknowledged_msg_id)


agent.include(protocol, publish_manifest=True)

if __name__ == "__main__":
    agent.run()
